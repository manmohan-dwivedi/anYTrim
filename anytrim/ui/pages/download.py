"""The Download page: fetch a link, choose what to grab, then start it.

Fetching never starts a download. It only asks yt-dlp what exists. Nothing
is written to disk until "Start download" is pressed.

Two sub-views share the page:
  * single video -- inline format tables, exact stream picking
  * playlist     -- one row per video, each with its own settings, plus
                    "apply to all / selected"
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView,
    QLabel, QLineEdit, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from ...core import formats as fm
from ...core.formats import CODEC_PREFS, MODES, QUALITY_PRESETS, FormatChoice
from ...core.history import Entry
from ...core.probe import MediaInfo, looks_like_playlist
from ...core.settings import Settings
from ...core.tools import Toolchain
from ..dialogs import FormatPickerDialog
from ..widgets import (
    Card, SegmentedControl, SpeedSpin, faint, muted, section_label,
)
from ..workers import (PlaylistWorker, ProbeWorker, RowProbeWorker, ThumbWorker,
                       retire)

COL_PICK, COL_NUM, COL_TITLE, COL_DUR, COL_MODE, COL_QUAL, COL_CODEC, COL_SPEED = range(8)


class PlaylistItem:
    """One row of the playlist editor."""

    def __init__(self, url: str, title: str, duration: float | None):
        self.url = url
        self.title = title
        self.duration = duration
        self.include = True
        self.choice = FormatChoice()
        self.speed = 0.0
        self.info: MediaInfo | None = None


class DownloadPage(QWidget):
    queue_requested = Signal(object)      # list[Entry]
    go_to_queue = Signal()
    clip_requested = Signal(object)       # MediaInfo -> Clips page
    vertical_requested = Signal(object)   # MediaInfo -> Custom clips page
    dest_changed = Signal(str)            # folder -> saved, every page

    def __init__(self, tools: Toolchain, st: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.tools, self.st = tools, st
        self.info: MediaInfo | None = None
        self.items: list[PlaylistItem] = []
        self._probe: ProbeWorker | None = None
        self._plist: PlaylistWorker | None = None
        self._thumb: ThumbWorker | None = None
        self._rowprobe: RowProbeWorker | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(13)

        root.addLayout(self._build_url_row())
        root.addLayout(self._build_dest_row())

        self.status = QLabel("")
        self.status.setObjectName("Faint")
        self.status.setWordWrap(True)
        self.status.hide()
        root.addWidget(self.status)

        self.views = QStackedWidget()
        self.views.addWidget(self._build_empty())
        self.views.addWidget(self._build_single())
        self.views.addWidget(self._build_playlist())
        root.addWidget(self.views, 1)

    # ------------------------------------------------------------ url row
    def _build_url_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(9)
        self.url_input = QLineEdit()
        self.url_input.setObjectName("UrlInput")
        self.url_input.setPlaceholderText(
            "Paste a video or playlist link — fetching only reads the details"
        )
        self.url_input.returnPressed.connect(self.fetch)

        paste = QPushButton("Paste")
        paste.setObjectName("Ghost")
        paste.setCursor(Qt.PointingHandCursor)
        paste.clicked.connect(self._paste)

        self.fetch_btn = QPushButton("Fetch details")
        self.fetch_btn.setObjectName("Primary")
        self.fetch_btn.setCursor(Qt.PointingHandCursor)
        self.fetch_btn.clicked.connect(self.fetch)

        row.addWidget(self.url_input, 1)
        row.addWidget(paste)
        row.addWidget(self.fetch_btn)
        return row

    def _build_dest_row(self) -> QHBoxLayout:
        """Where downloads land: the remembered folder, shared with the
        Clips and Settings pages."""
        row = QHBoxLayout()
        row.setSpacing(9)
        row.addWidget(section_label("Save to"))
        self.dest_edit = QLineEdit(self.st.download_dir)
        self.dest_edit.editingFinished.connect(self._dest_typed)
        row.addWidget(self.dest_edit, 1)
        pick = QPushButton("Change…")
        pick.setObjectName("Ghost")
        pick.setCursor(Qt.PointingHandCursor)
        pick.clicked.connect(self._pick_dest)
        row.addWidget(pick)
        return row

    def dest_dir(self) -> str:
        return self.dest_edit.text().strip() or self.st.download_dir

    def _dest_typed(self) -> None:
        self.dest_changed.emit(self.dest_edit.text().strip())

    def _pick_dest(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Where should downloads go?", self.dest_dir())
        if chosen:
            self.dest_changed.emit(chosen)

    def show_dest(self, path: str) -> None:
        self.dest_edit.setText(path)
        self._refresh_summary()

    def _build_empty(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(1)
        msg = QLabel("Paste a link above to see what's available.")
        msg.setObjectName("Faint")
        msg.setAlignment(Qt.AlignCenter)
        lay.addWidget(msg)
        hint = QLabel("Nothing downloads until you press Start download.")
        hint.setObjectName("Faint")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)
        lay.addStretch(1)
        return w

    # ------------------------------------------------------- single video
    def _build_single(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(13)

        self.meta_card = Card()
        meta = QHBoxLayout(self.meta_card)
        meta.setContentsMargins(14, 14, 16, 14)
        meta.setSpacing(16)
        self.thumb = QLabel()
        self.thumb.setObjectName("Thumb")
        self.thumb.setFixedSize(168, 94)
        self.thumb.setAlignment(Qt.AlignCenter)
        meta.addWidget(self.thumb, 0)
        col = QVBoxLayout()
        col.setSpacing(5)
        self.title_lab = QLabel()
        self.title_lab.setObjectName("Title")
        self.title_lab.setWordWrap(True)
        self.sub_lab = muted()
        self.counts_lab = faint()
        col.addWidget(self.title_lab)
        col.addWidget(self.sub_lab)
        col.addWidget(self.counts_lab)
        col.addStretch(1)
        meta.addLayout(col, 1)
        lay.addWidget(self.meta_card)

        bar = QHBoxLayout()
        bar.setSpacing(12)
        self.mode_seg = SegmentedControl(MODES)
        self.mode_seg.changed.connect(self._on_mode)
        bar.addWidget(self.mode_seg, 0)
        bar.addStretch(1)
        self.quick_wrap = QWidget()
        q = QHBoxLayout(self.quick_wrap)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(8)
        q.addWidget(section_label("Quick pick"))
        for label, key in (("Best", "best"), ("1080p H.264", "h264_1080"),
                           ("Smallest", "smallest")):
            b = QPushButton(label)
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._preset(k))
            q.addWidget(b)
        bar.addWidget(self.quick_wrap)
        lay.addLayout(bar)

        from ..widgets import FormatTable
        self.video_wrap = QWidget()
        vw = QVBoxLayout(self.video_wrap)
        vw.setContentsMargins(0, 0, 0, 0)
        vw.setSpacing(7)
        vh = QHBoxLayout()
        vh.addWidget(section_label("Video"))
        vh.addStretch(1)
        self.vmux_chk = QCheckBox("Include pre-merged (low-res) formats")
        self.vmux_chk.stateChanged.connect(lambda _: self._fill_tables())
        vh.addWidget(self.vmux_chk)
        vw.addLayout(vh)
        self.video_table = FormatTable("video")
        self.video_table.setMinimumHeight(180)
        self.video_table.picked.connect(lambda _: self._refresh_summary())
        vw.addWidget(self.video_table, 1)
        lay.addWidget(self.video_wrap, 3)

        self.audio_wrap = QWidget()
        aw = QVBoxLayout(self.audio_wrap)
        aw.setContentsMargins(0, 0, 0, 0)
        aw.setSpacing(7)
        ah = QHBoxLayout()
        ah.addWidget(section_label("Audio"))
        ah.addStretch(1)
        # Only shown for a video with more than one audio language (dubs).
        self.lang_combo = QComboBox()
        self.lang_combo.setToolTip("Which audio track to download")
        self.lang_combo.setAccessibleName("Audio language")
        self.lang_combo.currentIndexChanged.connect(lambda _: self._fill_tables())
        ah.addWidget(self.lang_combo)
        self.adrc_chk = QCheckBox("Show DRC tracks")
        self.adrc_chk.setToolTip("Dynamic range compressed — quieter, extra processing.")
        self.adrc_chk.stateChanged.connect(lambda _: self._fill_tables())
        ah.addWidget(self.adrc_chk)
        aw.addLayout(ah)
        self.audio_table = FormatTable("audio")
        self.audio_table.setMinimumHeight(140)
        self.audio_table.picked.connect(lambda _: self._refresh_summary())
        aw.addWidget(self.audio_table, 1)
        lay.addWidget(self.audio_wrap, 2)

        summary = Card()
        sl = QHBoxLayout(summary)
        sl.setContentsMargins(16, 12, 16, 12)
        sl.setSpacing(16)
        scol = QVBoxLayout()
        scol.setSpacing(3)
        self.size_lab = QLabel("—")
        self.size_lab.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.sel_lab = QLabel("")
        self.sel_lab.setObjectName("Mono")
        scol.addWidget(self.size_lab)
        scol.addWidget(self.sel_lab)
        sl.addLayout(scol, 1)

        sl.addWidget(faint("Speed cap"))
        self.single_speed = SpeedSpin(self.st.speed_limit_mbps)
        self.single_speed.setFixedWidth(140)
        sl.addWidget(self.single_speed)

        self.clip_btn = QPushButton("Clip instead…")
        self.clip_btn.setObjectName("Ghost")
        self.clip_btn.setCursor(Qt.PointingHandCursor)
        self.clip_btn.setToolTip(
            "Pick in and out points and download only those parts, "
            "instead of the whole video."
        )
        self.clip_btn.clicked.connect(self._clip_single)
        sl.addWidget(self.clip_btn, 0, Qt.AlignVCenter)

        self.vertical_btn = QPushButton("Custom clip…")
        self.vertical_btn.setObjectName("Ghost")
        self.vertical_btn.setCursor(Qt.PointingHandCursor)
        self.vertical_btn.setToolTip(
            "Clip parts of this video with your own shape, crop and "
            "resolution per clip — 9:16 for Shorts, Reels and TikTok, or any "
            "other.")
        self.vertical_btn.clicked.connect(
            lambda: self.info and self.vertical_requested.emit(self.info))
        sl.addWidget(self.vertical_btn, 0, Qt.AlignVCenter)

        self.start_btn = QPushButton("Start download")
        self.start_btn.setObjectName("Primary")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._queue_single)
        sl.addWidget(self.start_btn, 0, Qt.AlignVCenter)
        lay.addWidget(summary)
        return page

    # ----------------------------------------------------------- playlist
    def _build_playlist(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        head = QHBoxLayout()
        self.pl_title = QLabel("Playlist")
        self.pl_title.setObjectName("Title")
        head.addWidget(self.pl_title, 1)
        for text, slot in (("Select all", lambda: self._set_all_checked(True)),
                           ("Select none", lambda: self._set_all_checked(False))):
            b = QPushButton(text)
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            head.addWidget(b)
        lay.addLayout(head)

        # --- apply bar ----------------------------------------------------
        applycard = Card()
        ab = QHBoxLayout(applycard)
        ab.setContentsMargins(14, 11, 14, 11)
        ab.setSpacing(10)
        ab.addWidget(section_label("Set"))

        self.pl_mode = QComboBox()
        for key, label in MODES:
            self.pl_mode.addItem(label, key)
        ab.addWidget(self.pl_mode)

        self.pl_qual = QComboBox()
        for key, label, _ in QUALITY_PRESETS:
            self.pl_qual.addItem(label, key)
        ab.addWidget(self.pl_qual)

        self.pl_codec = QComboBox()
        for key, label in CODEC_PREFS:
            self.pl_codec.addItem(label, key)
        ab.addWidget(self.pl_codec)

        self.pl_speed = SpeedSpin(0.0)
        self.pl_speed.setFixedWidth(136)
        ab.addWidget(self.pl_speed)

        ab.addStretch(1)
        self.apply_sel_btn = QPushButton("Apply to selected")
        self.apply_sel_btn.setObjectName("Ghost")
        self.apply_sel_btn.clicked.connect(lambda: self._apply(False))
        self.apply_all_btn = QPushButton("Apply to all")
        self.apply_all_btn.setObjectName("Ghost")
        self.apply_all_btn.clicked.connect(lambda: self._apply(True))
        self.exact_btn = QPushButton("Exact formats…")
        self.exact_btn.setObjectName("Ghost")
        self.exact_btn.setEnabled(False)
        self.exact_btn.setToolTip("Select exactly one row to choose its streams")
        self.exact_btn.clicked.connect(self._pick_exact_for_row)
        self.clip_row_btn = QPushButton("Clip this video…")
        self.clip_row_btn.setObjectName("Ghost")
        self.clip_row_btn.setEnabled(False)
        self.clip_row_btn.setToolTip(
            "Select exactly one row to pick in/out points for that video"
        )
        self.clip_row_btn.clicked.connect(self._clip_selected_row)
        for b in (self.apply_sel_btn, self.apply_all_btn, self.exact_btn,
                  self.clip_row_btn):
            b.setCursor(Qt.PointingHandCursor)
            ab.addWidget(b)
        lay.addWidget(applycard)

        # --- table --------------------------------------------------------
        self.pl_table = QTableWidget()
        self.pl_table.setColumnCount(8)
        self.pl_table.setHorizontalHeaderLabels(
            ["", "#", "Title", "Length", "Download", "Quality", "Codec", "Speed cap"]
        )
        self.pl_table.verticalHeader().setVisible(False)
        self.pl_table.verticalHeader().setDefaultSectionSize(34)
        self.pl_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.pl_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.pl_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.pl_table.setShowGrid(False)
        hh = self.pl_table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(8):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(COL_TITLE, QHeaderView.Stretch)
        hh.setHighlightSections(False)
        self.pl_table.itemSelectionChanged.connect(self._on_pl_selection)
        self.pl_table.itemChanged.connect(self._on_pl_item_changed)
        self.pl_table.doubleClicked.connect(lambda _: self._pick_exact_for_row())
        lay.addWidget(self.pl_table, 1)

        foot = Card()
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.setSpacing(14)
        self.pl_summary = QLabel("—")
        self.pl_summary.setStyleSheet("font-size: 14px; font-weight: 600;")
        fl.addWidget(self.pl_summary, 1)

        fl.addWidget(faint("Download at once"))
        self.pl_parallel = QComboBox()
        for n in (1, 2, 3, 5, 10):
            self.pl_parallel.addItem(str(n), n)
        self.pl_parallel.setCurrentText(str(self.st.max_parallel_jobs))
        fl.addWidget(self.pl_parallel)

        self.pl_start = QPushButton("Start downloads")
        self.pl_start.setObjectName("Primary")
        self.pl_start.setCursor(Qt.PointingHandCursor)
        self.pl_start.clicked.connect(self._queue_playlist)
        fl.addWidget(self.pl_start)
        lay.addWidget(foot)
        return page

    # ------------------------------------------------------------- fetch
    def _paste(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb and cb.text().strip():
            self.url_input.setText(cb.text().strip())

    def _say(self, text: str, kind: str = "info") -> None:
        self.status.setText(text)
        self.status.setObjectName(
            {"err": "StatErr", "ok": "StatOk", "warn": "StatWarn"}.get(kind, "Faint")
        )
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setVisible(bool(text))

    def fetch(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            self._say("Paste a link first.", "warn")
            return
        if not self.tools.ok:
            self._say("yt-dlp was not found on this system.", "err")
            return

        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText("Fetching…")

        if looks_like_playlist(url):
            self._say("Reading the playlist…")
            self._plist = PlaylistWorker(self.tools, url, self.st.cookies_from_browser)
            self._plist.done.connect(self._on_playlist)
            self._plist.failed.connect(lambda m: self._say(m, "err"))
            self._plist.finished.connect(self._reset_fetch)
            self._plist.start()
        else:
            self._say("Reading the available formats…")
            self._probe = ProbeWorker(self.tools, url, self.st.cookies_from_browser)
            self._probe.done.connect(self._on_single)
            self._probe.failed.connect(lambda m: self._say(m, "err"))
            self._probe.finished.connect(self._reset_fetch)
            self._probe.start()

    def _reset_fetch(self) -> None:
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText("Fetch details")

    # ------------------------------------------------- single video view
    def _on_single(self, info: MediaInfo) -> None:
        self.info = info
        self._say("")
        self.views.setCurrentIndex(1)

        self.title_lab.setText(info.title)
        bits = [b for b in (info.uploader, info.duration_label) if b]
        if info.is_live:
            bits.append("LIVE now")
        elif info.was_live:
            bits.append("was live")
        self.sub_lab.setText("  ·  ".join(bits))
        v = len(fm.video_formats(info.formats, include_muxed=False))
        a = len(fm.audio_formats(info.formats))
        self.counts_lab.setText(f"{v} video streams · {a} audio streams")

        self.thumb.clear()
        retire(self._thumb)
        if info.thumbnail:
            self._thumb = ThumbWorker(info.thumbnail)
            self._thumb.loaded.connect(self._on_thumb)
            self._thumb.start()

        self.single_speed.setValue(self.st.speed_limit_mbps)
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        for code, name in fm.audio_languages(info.formats):
            self.lang_combo.addItem(name if name == code else f"{name} ({code})", code)
        self.lang_combo.setVisible(self.lang_combo.count() > 0)
        self.lang_combo.blockSignals(False)
        self._fill_tables()
        self._preset("best")
        if info.is_live:
            self._say("This is a live stream. Recording runs until it ends.", "warn")

    def _on_thumb(self, data: bytes) -> None:
        pix = QPixmap()
        if pix.loadFromData(data):
            self.thumb.setPixmap(
                pix.scaled(166, 92, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

    def _on_mode(self, mode: str) -> None:
        self.video_wrap.setVisible(mode in ("both", "video"))
        self.audio_wrap.setVisible(mode in ("both", "audio"))
        self.quick_wrap.setVisible(mode != "audio")
        self._refresh_summary()

    def _fill_tables(self) -> None:
        if not self.info:
            return
        vrows = fm.video_formats(self.info.formats,
                                 include_muxed=self.vmux_chk.isChecked())
        arows = fm.audio_formats(self.info.formats)
        lang = self.lang_combo.currentData()
        if lang:
            arows = [f for f in arows if f.language == lang] or arows
        if not self.adrc_chk.isChecked():
            arows = [f for f in arows if not f.is_drc] or arows
        self.video_table.load(vrows)
        self.audio_table.load(arows)
        self._on_mode(self.mode_seg.value())

    def _preset(self, key: str) -> None:
        if not self.info:
            return
        vids = fm.video_formats(self.info.formats,
                                include_muxed=self.vmux_chk.isChecked())
        if not vids:
            self._refresh_summary()
            return
        if key == "best":
            target = vids[0]
        elif key == "h264_1080":
            h = [f for f in vids if f.vcodec_label == "H.264" and (f.height or 0) <= 1080]
            target = h[0] if h else vids[0]
        else:
            sized = [f for f in vids if f.filesize]
            target = min(sized, key=lambda f: f.filesize or 0) if sized else vids[-1]
        self.video_table.select_format_id(target.format_id)
        self._refresh_summary()

    def _picks(self):
        mode = self.mode_seg.value()
        v = self.video_table.selected_format() if mode in ("both", "video") else None
        a = self.audio_table.selected_format() if mode in ("both", "audio") else None
        return mode, v, a

    def _dub_lang(self, a) -> str:
        """The audio's language when it is not the original (item 0)."""
        if not a or self.lang_combo.count() == 0 or a.language == self.lang_combo.itemData(0):
            return ""
        return a.language

    def _refresh_summary(self) -> None:
        if not self.info:
            return
        mode, v, a = self._picks()
        sel = fm.build_selector(mode, v, a)
        est = fm.estimate_size(mode, v, a)
        bits = []
        if v and mode in ("both", "video"):
            bits.append(f"{v.resolution}{v.fps_label if v.fps else ''} {v.vcodec_label}")
        if a and mode in ("both", "audio"):
            bits.append(f"{a.acodec_label} {a.audio_bitrate_label}"
                        + (f" {a.language_name}" if self.lang_combo.count() else ""))
        spec = "  +  ".join(bits) or "nothing selected"
        self.size_lab.setText(
            f"{spec}   ·   {fm.human_size(est) if est else 'size unknown'}"
        )
        self.sel_lab.setText(f"-f  {sel}")
        self.start_btn.setEnabled(bool(v or a))

    def _queue_single(self) -> None:
        if not self.info:
            return
        mode, v, a = self._picks()
        if not (v or a):
            self._say("Pick a format first.", "warn")
            return
        bits = []
        if v and mode in ("both", "video"):
            bits.append(f"{v.resolution}{v.fps_label if v.fps else ''} {v.vcodec_label}")
        if a and mode in ("both", "audio"):
            bits.append(a.acodec_label
                        + (f" {a.language_name}" if self.lang_combo.count() else ""))
        entry = Entry(
            url=self.info.url, title=self.info.title, uploader=self.info.uploader,
            duration=self.info.duration, thumbnail=self.info.thumbnail,
            mode=mode, choice_kind="exact",
            video_id=v.format_id if v else "", audio_id=a.format_id if a else "",
            selector=fm.build_selector(mode, v, a), sort="",
            spec_label=" · ".join(bits),
            audio_lang=self._dub_lang(a if mode in ("both", "audio") else None),
            container=self.st.container, audio_format=self.st.audio_format,
            speed_mbps=float(self.single_speed.value()),
            out_dir=self.dest_dir(),
        )
        self.queue_requested.emit([entry])
        self.go_to_queue.emit()

    # ---------------------------------------------------- playlist view
    def _on_playlist(self, entries: list) -> None:
        self._say("")
        if not entries:
            self._say("No videos found in that playlist.", "warn")
            return
        self.items = [PlaylistItem(e.url, e.title, e.duration) for e in entries]
        for it in self.items:
            it.speed = self.st.speed_limit_mbps
        self.pl_title.setText(f"Playlist  ·  {len(self.items)} videos")
        self.pl_parallel.setCurrentText(str(self.st.max_parallel_jobs))
        self._rebuild_pl_table()
        self.views.setCurrentIndex(2)
        self._say(
            "Set options per video, or select rows and use Apply. "
            "Nothing downloads until you press Start downloads.",
        )

    def _rebuild_pl_table(self) -> None:
        t = self.pl_table
        t.blockSignals(True)
        t.setRowCount(0)
        for i, it in enumerate(self.items):
            t.insertRow(i)
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if it.include else Qt.Unchecked)
            t.setItem(i, COL_PICK, chk)
            t.setItem(i, COL_NUM, QTableWidgetItem(str(i + 1)))
            t.setItem(i, COL_TITLE, QTableWidgetItem(it.title))
            t.setItem(i, COL_DUR, QTableWidgetItem(fm.human_duration(it.duration)))
            self._write_row(i)
        t.blockSignals(False)
        self._update_pl_summary()

    def _write_row(self, i: int) -> None:
        it = self.items[i]
        t = self.pl_table
        mode_label = next((l for k, l in MODES if k == it.choice.mode), it.choice.mode)
        if it.choice.kind == "exact":
            qual = it.choice.label or "exact"
            codec = "—"
        else:
            qual = next((l for k, l, _ in QUALITY_PRESETS if k == it.choice.quality), "")
            codec = next((l for k, l in CODEC_PREFS if k == it.choice.codec), "")
        speed = "Unlimited" if not it.speed else f"{it.speed:g} Mbps"
        for col, text in ((COL_MODE, mode_label), (COL_QUAL, qual),
                          (COL_CODEC, codec), (COL_SPEED, speed)):
            item = t.item(i, col)
            if item is None:
                item = QTableWidgetItem()
                t.setItem(i, col, item)
            item.setText(text)

    def _on_pl_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != COL_PICK:
            return
        row = item.row()
        if 0 <= row < len(self.items):
            self.items[row].include = item.checkState() == Qt.Checked
            self._update_pl_summary()

    def _selected_rows(self) -> list[int]:
        return sorted({ix.row() for ix in self.pl_table.selectionModel().selectedRows()})

    def _on_pl_selection(self) -> None:
        one = len(self._selected_rows()) == 1
        self.exact_btn.setEnabled(one)
        self.clip_row_btn.setEnabled(one)

    def _set_all_checked(self, on: bool) -> None:
        self.pl_table.blockSignals(True)
        for i, it in enumerate(self.items):
            it.include = on
            cell = self.pl_table.item(i, COL_PICK)
            if cell:
                cell.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.pl_table.blockSignals(False)
        self._update_pl_summary()

    def _apply(self, to_all: bool) -> None:
        rows = range(len(self.items)) if to_all else self._selected_rows()
        if not rows:
            self._say("Select some rows first, or use Apply to all.", "warn")
            return
        mode = self.pl_mode.currentData()
        qual = self.pl_qual.currentData()
        codec = self.pl_codec.currentData()
        speed = float(self.pl_speed.value())
        for i in rows:
            it = self.items[i]
            it.choice = FormatChoice(mode=mode, kind="preset",
                                     quality=qual, codec=codec)
            it.speed = speed
            self._write_row(i)
        self._say(f"Applied to {len(list(rows))} video(s).", "ok")
        self._update_pl_summary()

    def _clip_single(self) -> None:
        if self.info:
            self.clip_requested.emit(self.info)

    def _pick_exact_for_row(self) -> None:
        self._row_action("exact")

    def _clip_selected_row(self) -> None:
        self._row_action("clip")

    def _row_action(self, what: str) -> None:
        """Both 'exact formats' and 'clip' need that one video probed first."""
        rows = self._selected_rows()
        if len(rows) != 1:
            return
        row = rows[0]
        it = self.items[row]
        self._pending_action = what
        if it.info is not None:
            self._use_row_info(row, it.info)
            return
        self._say(f"Reading “{it.title[:60]}”…")
        self.exact_btn.setEnabled(False)
        self.clip_row_btn.setEnabled(False)
        retire(self._rowprobe)
        self._rowprobe = RowProbeWorker(self.tools, row, it.url,
                                        self.st.cookies_from_browser)
        self._rowprobe.done.connect(self._on_row_probed)
        self._rowprobe.failed.connect(self._on_row_probe_failed)
        self._rowprobe.start()

    def _on_row_probe_failed(self, row: int, msg: str) -> None:
        self._say(msg, "err")
        self._on_pl_selection()

    def _on_row_probed(self, row: int, info: MediaInfo) -> None:
        self._on_pl_selection()
        self._say("")
        if 0 <= row < len(self.items):
            self.items[row].info = info
            self._use_row_info(row, info)

    def _use_row_info(self, row: int, info: MediaInfo) -> None:
        if getattr(self, "_pending_action", "exact") == "clip":
            self.clip_requested.emit(info)
        else:
            self._open_picker(row, info)

    def _open_picker(self, row: int, info: MediaInfo) -> None:
        it = self.items[row]
        dlg = FormatPickerDialog(info, it.choice, self)
        if dlg.exec() == FormatPickerDialog.Accepted:
            it.choice = dlg.result_choice()
            self._write_row(row)
            self._update_pl_summary()

    def _update_pl_summary(self) -> None:
        n = sum(1 for it in self.items if it.include)
        self.pl_summary.setText(
            f"{n} of {len(self.items)} selected" if self.items else "—"
        )
        self.pl_start.setEnabled(n > 0)
        self.pl_start.setText(
            "Start downloads" if n != 1 else "Start download"
        )

    def _queue_playlist(self) -> None:
        chosen = [it for it in self.items if it.include]
        if not chosen:
            return
        self.st.max_parallel_jobs = int(self.pl_parallel.currentData())
        self.st.save()

        entries = []
        for it in chosen:
            c = it.choice
            entries.append(Entry(
                url=it.url, title=it.title, duration=it.duration,
                mode=c.mode, choice_kind=c.kind, quality=c.quality, codec=c.codec,
                video_id=c.video_id, audio_id=c.audio_id,
                selector=c.selector(), sort=c.sort(),
                spec_label=c.describe(),
                container=self.st.container, audio_format=self.st.audio_format,
                speed_mbps=it.speed, out_dir=self.dest_dir(),
            ))
        self.queue_requested.emit(entries)
        self.go_to_queue.emit()
