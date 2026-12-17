"""The Clips page: cut one video into any number of lossless pieces.

Two sources:
  * a file already on disk  -> ffmpeg stream copy, instant
  * a URL                   -> yt-dlp --download-sections, fetches only
                               the ranges asked for

Neither path re-encodes. See core/clips.py for why the IN point snaps.
The preview is a separate, throwaway low-res render (see ui/preview.py) and
never touches the clip that is actually produced.
"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ...core import clips as C
from ...core.clips import MAX_CLIPS, ClipPlan, ClipRange
from ...core.downloader import folder_error
from ...core.formats import (CODEC_PREFS, QUALITY_PRESETS, FormatChoice,
                             audio_languages)
from ...core.history import Entry, History
from ...core.probe import MediaInfo
from ...core.settings import Settings
from ...core.tools import Toolchain
from ..preview import (
    AUDIO_AVAILABLE, PREVIEW_H, PREVIEW_W, ClipPreview, FrameWorker,
    StreamUrlWorker,
)
from ..cropview import CropView
from ..timeline import ClipTimeline
from ..widgets import Card, SegmentedControl, faint, section_label
from ..workers import ProbeWorker, retire

COL_NUM, COL_ON, COL_IN, COL_OUT, COL_LEN, COL_REAL = range(6)
MAX_CLIPS = 20


class KeyframeWorker(QThread):
    done = Signal(object)
    progress = Signal(int, int)

    def __init__(self, tools: Toolchain, path: str, times: list[float]):
        super().__init__()
        self.tools, self.path, self.times = tools, path, times

    def run(self) -> None:
        out: list[float | None] = []
        for i, t in enumerate(self.times):
            out.append(C.keyframe_at_or_before(self.tools, self.path, t))
            self.progress.emit(i + 1, len(self.times))
        self.done.emit(out)


class ProbeDurationWorker(QThread):
    done = Signal(float)

    def __init__(self, tools: Toolchain, path: str):
        super().__init__()
        self.tools, self.path = tools, path

    def run(self) -> None:
        self.done.emit(C.probe_duration(self.tools, self.path) or 0.0)


class ClipsPage(QWidget):
    queue_requested = Signal(object)
    go_to_queue = Signal()
    mode_requested = Signal(str)          # "lossless" | "vertical"
    dest_changed = Signal(str)            # folder -> saved, every page

    #: The Vertical page is this page plus a crop; see pages/vertical.py.
    vertical = False
    max_clips = MAX_CLIPS

    def __init__(self, tools: Toolchain, st: Settings, history: History,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.tools, self.st, self.history = tools, st, history
        self.plan = ClipPlan(out_dir=st.download_dir)
        self.preview_source = ""
        self._kf: KeyframeWorker | None = None
        self._dur: ProbeDurationWorker | None = None
        self._url_worker: StreamUrlWorker | None = None
        self._link_probe: ProbeWorker | None = None
        self._old_workers: list[QThread] = []    # replaced, still running
        self._frames: dict[int, FrameWorker] = {}
        self._pending_create = False
        self._relinked = False           # see _link_refused
        self._scrubbing = False
        self._playhead = 0.0                # seconds into the playing clip
        self._bound_start = 0.0             # where that playback began
        # (row, start, end) the preview is currently loaded with, so we can
        # tell when the user has moved on to a different clip.
        self._bound: tuple[int, float, float] | None = None

        # Built before the UI, because the transport reads its volume.
        self.preview = ClipPreview(tools, self)
        self.preview.frame.connect(self._on_play_frame)
        self.preview.position.connect(self._on_position)
        self.preview.state_changed.connect(self._on_play_state)
        self.preview.failed.connect(self._on_play_failed)
        self.hzoom = 1.0
        self.vzoom = 28

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Everything except the action bar scrolls, so the page works in a
        # short window without the Create button sliding off.
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("ScrollBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(20, 18, 20, 8)
        lay.setSpacing(13)
        lay.addWidget(self._build_source_card())
        lay.addWidget(self._build_controls())
        lay.addWidget(self._build_preview_card())
        lay.addWidget(self._build_timeline_card())
        lay.addWidget(self._build_table())
        lay.addStretch(0)
        lay.insertWidget(0, self._build_mode_bar())
        self.body_lay = lay
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        foot = QWidget()
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(20, 8, 20, 16)
        fl.addWidget(self._build_footer())
        outer.addWidget(foot, 0)

        # Thumbnails are expensive-ish; coalesce bursts of drag events.
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(350)
        self._thumb_timer.timeout.connect(self._refresh_thumbs)

        self._sync_all()

    # -------------------------------------------------------- mode switch
    def _build_mode_bar(self) -> QWidget:
        """Lossless or Custom: two pages behind one switch.

        Flipping it shows the other page, which takes over the loaded video
        and clips (see adopt), so the switch feels like one page changing.
        """
        card = Card()
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(12)
        row.addWidget(section_label("Mode"))
        self.mode_seg = SegmentedControl([("lossless", "Lossless clips"),
                                          ("vertical", "Custom clips")])
        self.mode_seg._group.button(1).setObjectName("SegOn")
        self.mode_seg.set_value("vertical" if self.vertical else "lossless")
        self.mode_seg.setToolTip(
            "Lossless: an exact copy, instant, nothing changed. Custom: each "
            "clip's shape, crop and resolution set by you, re-rendered on "
            "this PC.")
        self.mode_seg.changed.connect(self._on_mode)
        row.addWidget(self.mode_seg, 0)
        desc = faint(
            "Shape, crop and resolution per clip — re-rendered on this PC."
            if self.vertical else
            "An exact copy of the source — nothing is re-encoded.")
        desc.setWordWrap(True)
        row.addWidget(desc, 1)
        return card

    def _on_mode(self, key: str) -> None:
        if (key == "vertical") != self.vertical:
            # This page keeps its own mode; the window shows the other one.
            self.mode_seg.set_value("vertical" if self.vertical else "lossless")
            self.mode_requested.emit(key)

    def adopt(self, other: "ClipsPage") -> None:
        """Take over *other*'s video and clips when the mode switch flips."""
        other._stop_player()
        self._stop_player()
        self.dest_edit.setText(other.dest_edit.text())
        if not other.plan.title:
            return
        self.plan = copy.deepcopy(other.plan)
        dropped = len(self.plan.ranges) - self.max_clips
        del self.plan.ranges[self.max_clips:]
        for r in self.plan.ranges:
            r.actual_start = None            # keyframe results are per mode
        self.preview_source = other.preview_source
        self.src_lab.setText(other.src_lab.text())
        self.mode_lab.setText(other.mode_lab.text())
        self.link_edit.setText(other.link_edit.text())
        self.remote_row.setVisible(not self.plan.is_local)
        self.qual.setCurrentIndex(other.qual.currentIndex())
        self.codec.setCurrentIndex(other.codec.currentIndex())
        self.count.blockSignals(True)
        self.count.setValue(len(self.plan.ranges))
        self.count.blockSignals(False)
        self.timeline.set_current(
            max(0, min(other.timeline.current, len(self.plan.ranges) - 1)))
        for mine, theirs in ((self.screen, other.screen),
                             (self.in_thumb, other.in_thumb),
                             (self.out_thumb, other.out_thumb)):
            mine.set_image(theirs.image)
        self._sync_all()
        if self.preview_source:
            self._queue_thumbs()
        elif not self.plan.is_local:
            self._resolve_stream(self.plan.url)
        self._note(f"Kept the first {self.max_clips} clips." if dropped > 0
                   else "")

    # ------------------------------------------------------- source card
    def _build_source_card(self) -> QWidget:
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 13, 16, 14)
        v.setSpacing(9)

        row = QHBoxLayout()
        row.setSpacing(9)
        row.addWidget(section_label("Source"))
        self.recent = QComboBox()
        self.recent.setMinimumWidth(240)
        self.recent.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.recent.currentIndexChanged.connect(self._pick_recent)
        row.addWidget(self.recent, 1)
        browse = QPushButton("Open video file…")
        browse.setObjectName("Ghost")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        v.addLayout(row)

        # Or straight from a link: only the chosen ranges are fetched.
        link = QHBoxLayout()
        link.setSpacing(9)
        link.addWidget(section_label("Link"))
        self.link_edit = QLineEdit()
        self.link_edit.setPlaceholderText(
            "Paste a video link and press Enter — YouTube, Vimeo, X, …")
        self.link_edit.setClearButtonEnabled(True)
        self.link_edit.returnPressed.connect(self._load_link)
        link.addWidget(self.link_edit, 1)
        self.link_btn = QPushButton("Load link")
        self.link_btn.setObjectName("Ghost")
        self.link_btn.setCursor(Qt.PointingHandCursor)
        self.link_btn.clicked.connect(self._load_link)
        link.addWidget(self.link_btn)
        v.addLayout(link)

        self.src_lab = QLabel("Nothing loaded")
        self.src_lab.setObjectName("Title")
        self.src_lab.setWordWrap(True)
        v.addWidget(self.src_lab)
        self.mode_lab = faint("")
        self.mode_lab.setWordWrap(True)
        v.addWidget(self.mode_lab)

        self.remote_row = QWidget()
        rr = QHBoxLayout(self.remote_row)
        rr.setContentsMargins(0, 2, 0, 0)
        rr.setSpacing(9)
        rr.addWidget(faint("Download the clips at"))
        self.qual = QComboBox()
        for key, label, _ in QUALITY_PRESETS:
            self.qual.addItem(label, key)
        rr.addWidget(self.qual)
        self.codec = QComboBox()
        for key, label in CODEC_PREFS:
            self.codec.addItem(label, key)
        rr.addWidget(self.codec)
        # Only shown for a link with more than one audio language (dubs).
        self.lang = QComboBox()
        self.lang.setToolTip("Which audio track the clips get")
        self.lang.setAccessibleName("Audio language")
        rr.addWidget(self.lang)
        rr.addStretch(1)
        v.addWidget(self.remote_row)
        self.remote_row.hide()

        dest = QHBoxLayout()
        dest.setSpacing(9)
        dest.addWidget(section_label("Save to"))
        self.dest_edit = QLineEdit(self.st.download_dir)
        self.dest_edit.setToolTip(
            "Clips go into a '<video name> clips' folder inside this one."
        )
        self.dest_edit.editingFinished.connect(self._dest_typed)
        dest.addWidget(self.dest_edit, 1)
        pick = QPushButton("Change…")
        pick.setObjectName("Ghost")
        pick.setCursor(Qt.PointingHandCursor)
        pick.clicked.connect(self._pick_dest)
        dest.addWidget(pick)
        v.addLayout(dest)
        return card

    # --------------------------------------------------------- controls
    def _build_controls(self) -> QWidget:
        card = Card()
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 11, 14, 11)
        row.setSpacing(10)

        row.addWidget(section_label("Clips"))
        self.count = QSpinBox()
        self.count.setRange(1, self.max_clips)
        self.count.setValue(1)
        self.count.setFixedWidth(68)
        self.count.setToolTip(
            f"Number of IN/OUT pairs, up to {self.max_clips}. Ranges may "
            "overlap."
        )
        self.count.valueChanged.connect(self._set_count)
        row.addWidget(self.count)

        add = QPushButton("Add")
        add.setObjectName("Ghost")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(lambda: self.count.setValue(self.count.value() + 1))
        row.addWidget(add)

        reset = QPushButton("Reset")
        reset.setObjectName("Ghost")
        reset.setCursor(Qt.PointingHandCursor)
        reset.setToolTip(
            "Back to a single clip, zoom fitted, keyframe results cleared. "
            "The loaded video stays."
        )
        reset.clicked.connect(self._reset)
        row.addWidget(reset)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setObjectName("Divider")
        row.addSpacing(6)

        # Sequential generator: "45 s x 10" lays ten back-to-back clips.
        row.addWidget(faint("Every"))
        self.gen_len = QDoubleSpinBox()
        self.gen_len.setRange(1.0, 7200.0)
        self.gen_len.setDecimals(0)
        self.gen_len.setValue(45)
        self.gen_len.setSuffix(" s")
        self.gen_len.setFixedWidth(92)
        row.addWidget(self.gen_len)
        row.addWidget(faint("×"))
        self.gen_count = QSpinBox()
        self.gen_count.setRange(1, self.max_clips)
        self.gen_count.setValue(min(10, self.max_clips))
        self.gen_count.setFixedWidth(62)
        row.addWidget(self.gen_count)
        self.gen_btn = QPushButton("Lay out")
        self.gen_btn.setObjectName("Ghost")
        self.gen_btn.setCursor(Qt.PointingHandCursor)
        self.gen_btn.setToolTip(
            "Replace the clip list with back-to-back clips of that length, "
            "starting from the first clip's IN point."
        )
        self.gen_btn.clicked.connect(self._generate_sequential)
        row.addWidget(self.gen_btn)

        row.addSpacing(6)
        self.snap_btn = QPushButton("Check keyframes")
        self.snap_btn.setObjectName("Ghost")
        self.snap_btn.setCursor(Qt.PointingHandCursor)
        self.snap_btn.setToolTip(
            "Work out where each cut will really start. A lossless cut can "
            "only begin on a keyframe."
        )
        self.snap_btn.clicked.connect(lambda: self._snap(create_after=False))
        row.addWidget(self.snap_btn)

        row.addStretch(1)
        self.note_lab = faint("")
        row.addWidget(self.note_lab)
        return card

    # ---------------------------------------------------------- preview
    def _build_preview_card(self) -> QWidget:
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 13)
        v.setSpacing(9)

        top = QHBoxLayout()
        top.addWidget(section_label("Preview"))
        top.addStretch(1)
        self.state_lab = faint("")
        top.addWidget(self.state_lab)
        v.addLayout(top)
        self.preview_lay = v

        strip = QHBoxLayout()
        strip.setSpacing(12)

        # Painted frame views: cheaper per frame than rescaling a pixmap,
        # and the Custom page draws its crop on the same widgets.
        self.in_thumb = CropView("IN")
        self.out_thumb = CropView("OUT")
        for view in (self.in_thumb, self.out_thumb):
            view.setFixedSize(int(150 * 16 / 9) // 2 * 2, 150)

        incol = QVBoxLayout()
        incol.setSpacing(4)
        incol.addStretch(1)
        incol.addWidget(faint("At the IN point"))
        incol.addWidget(self.in_thumb)
        incol.addStretch(1)
        strip.addLayout(incol)

        self.screen = CropView("Select a clip and press Play",
                               interactive=self.vertical)
        self.screen.setMinimumSize(PREVIEW_W // 2, PREVIEW_H // 2)
        self.screen.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.screen.setFixedHeight(PREVIEW_H)
        strip.addWidget(self.screen, 1)

        outcol = QVBoxLayout()
        outcol.setSpacing(4)
        outcol.addStretch(1)
        outcol.addWidget(faint("At the OUT point"))
        outcol.addWidget(self.out_thumb)
        outcol.addStretch(1)
        strip.addLayout(outcol)

        v.addLayout(strip)
        v.addLayout(self._build_transport())
        self.prev_note = faint(
            "Preview is a throwaway low-res render — the clip itself is a "
            "lossless copy."
        )
        self.prev_note.setWordWrap(True)
        v.addWidget(self.prev_note)
        return card

    @staticmethod
    def _fit_widest(btn: QPushButton, labels: tuple[str, ...]) -> None:
        """Reserve room for the longest caption the button will ever show.

        sizeHint() accounts for the stylesheet's padding and the current
        font, so this beats hard-coding pixels: a fixed 84px button clipped
        "Resume" to "Resum", and 64px clipped "Unmute".
        """
        original = btn.text()
        widest = 0
        for text in labels:
            btn.setText(text)
            widest = max(widest, btn.sizeHint().width())
        btn.setText(original)
        btn.setMinimumWidth(widest)

    def _build_transport(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(9)

        self.play_btn = QPushButton("Play")
        self.play_btn.setObjectName("Primary")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.setEnabled(False)
        self.play_btn.clicked.connect(self._on_play_clicked)
        row.addWidget(self.play_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("Ghost")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        row.addWidget(self.stop_btn)

        # Scrubbing restarts the decode at the new offset: ffmpeg has no
        # seek-in-place, so we only act on release, not on every pixel.
        self.scrub = QSlider(Qt.Horizontal)
        self.scrub.setRange(0, 1000)
        self.scrub.setValue(0)
        self.scrub.setEnabled(False)
        self.scrub.setToolTip("Scrub within the clip")
        self.scrub.sliderPressed.connect(lambda: setattr(self, "_scrubbing", True))
        self.scrub.sliderReleased.connect(self._on_scrub_released)
        row.addWidget(self.scrub, 1)

        self.time_lab = QLabel("0:00 / 0:00")
        self.time_lab.setObjectName("Mono")
        self.time_lab.setMinimumWidth(104)
        self.time_lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.time_lab)

        self.loop_btn = QPushButton("Loop")
        self.loop_btn.setObjectName("Ghost")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setCursor(Qt.PointingHandCursor)
        self.loop_btn.setToolTip("Replay the clip when it reaches the end")
        row.addWidget(self.loop_btn)

        self.mute_btn = QPushButton("Mute")
        self.mute_btn.setObjectName("Ghost")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.toggled.connect(self._on_mute)
        row.addWidget(self.mute_btn)

        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(self.preview.volume * 100))
        self.vol.setFixedWidth(110)
        self.vol.setToolTip("Preview volume")
        self.vol.valueChanged.connect(self._on_volume)
        row.addWidget(self.vol)

        self.vol_lab = faint(f"{self.vol.value()}%")
        self.vol_lab.setMinimumWidth(38)
        row.addWidget(self.vol_lab)

        for btn, labels in (
            (self.play_btn, ("Play", "Pause", "Resume")),
            (self.stop_btn, ("Stop",)),
            (self.loop_btn, ("Loop",)),
            (self.mute_btn, ("Mute", "Unmute")),
        ):
            self._fit_widest(btn, labels)

        if not AUDIO_AVAILABLE:
            for w in (self.mute_btn, self.vol, self.vol_lab):
                w.setEnabled(False)
            self.vol_lab.setText("—")
            self.mute_btn.setToolTip(
                "Audio needs PySide6-Addons:  pip install PySide6-Addons")
        return row

    # --------------------------------------------------------- timeline
    def _build_timeline_card(self) -> QWidget:
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(section_label("Timeline"))
        bar.addStretch(1)
        bar.addWidget(faint("Zoom"))
        for text, slot, tip in (
            ("−", lambda: self._zoom_h(1 / 1.6), "Zoom out"),
            ("+", lambda: self._zoom_h(1.6), "Zoom in — scroll sideways for precision"),
            ("Fit", lambda: self._zoom_h(0), "Fit the whole video"),
        ):
            b = QPushButton(text)
            b.setObjectName("Ghost")
            b.setFixedWidth(46)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addSpacing(8)
        bar.addWidget(faint("Rows"))
        for text, delta in (("−", -8), ("+", 8)):
            b = QPushButton(text)
            b.setObjectName("Ghost")
            b.setFixedWidth(46)
            b.setToolTip("Taller or shorter clip rows")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, d=delta: self._zoom_v(d))
            bar.addWidget(b)
        self.zoom_lab = faint("1.0×")
        bar.addWidget(self.zoom_lab)
        v.addLayout(bar)

        self.tl_scroll = QScrollArea()
        self.tl_scroll.setWidgetResizable(True)
        self.tl_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tl_scroll.setMinimumHeight(150)
        self.timeline = ClipTimeline()
        self.timeline.set_lane_height(self.vzoom)
        self.timeline.ranges_changed.connect(self._on_timeline_drag)
        self.timeline.committed.connect(self._on_timeline_commit)
        self.timeline.selected.connect(self._select_row)
        self.tl_scroll.setWidget(self.timeline)
        v.addWidget(self.tl_scroll)
        return card

    def _zoom_h(self, factor: float) -> None:
        self.hzoom = 1.0 if factor == 0 else max(1.0, min(80.0, self.hzoom * factor))
        self._apply_zoom()

    def _zoom_v(self, delta: int) -> None:
        self.vzoom = max(16, min(80, self.vzoom + delta))
        self.timeline.set_lane_height(self.vzoom)
        self._fit_timeline_height()

    def _apply_zoom(self) -> None:
        vw = max(200, self.tl_scroll.viewport().width())
        self.timeline.setMinimumWidth(int(vw * self.hzoom))
        self.zoom_lab.setText(f"{self.hzoom:.1f}×")
        self._fit_timeline_height()

    def _fit_timeline_height(self) -> None:
        want = self.timeline.minimumHeight() + 12
        self.tl_scroll.setMaximumHeight(max(150, min(430, want)))

    def resizeEvent(self, event) -> None:                # noqa: N802
        super().resizeEvent(event)
        self._apply_zoom()

    # ------------------------------------------------------------ table
    def _build_table(self) -> QWidget:
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["#", "On", "In", "Out", "Length", "Really starts at"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setMinimumHeight(170)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(6):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(COL_REAL, QHeaderView.Stretch)
        hh.setHighlightSections(False)
        self.table.itemChanged.connect(self._on_cell_edited)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.setToolTip(
            "Double-click a time to type it · right-click to duplicate or "
            "remove a clip · Del removes the selected clip")
        # Editor keys, only where the clips are: page-wide, Space would
        # stop pressing a focused button. A cell being typed into keeps its
        # own keys (Qt gives the text box first refusal).
        self.timeline.setFocusPolicy(Qt.ClickFocus)
        for owner in (self.table, self.timeline):
            for key, slot in (("Space", self._toggle_play),
                              ("I", lambda: self._mark("in")),
                              ("O", lambda: self._mark("out")),
                              ("Del", self._remove_clip)):
                QShortcut(QKeySequence(key), owner, activated=slot,
                          context=Qt.WidgetWithChildrenShortcut)
        return self.table

    def _build_footer(self) -> QWidget:
        card = Card()
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(3)
        self.out_lab = QLabel("—")
        self.out_lab.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.out_lab.setWordWrap(True)
        col.addWidget(self.out_lab)
        self.copy_note = faint("Lossless stream copy — nothing is re-encoded.")
        col.addWidget(self.copy_note)
        row.addLayout(col, 1)
        self.create_btn = QPushButton("Create clips")
        self.create_btn.setObjectName("Primary")
        self.create_btn.setCursor(Qt.PointingHandCursor)
        self.create_btn.clicked.connect(self._create)
        row.addWidget(self.create_btn)
        return card

    # ------------------------------------------------------ destination
    def _dest_typed(self) -> None:
        self.dest_changed.emit(self.dest_edit.text().strip())

    def _pick_dest(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Where should the clips go?",
            self.plan.out_dir or self.st.download_dir)
        if chosen:
            self.dest_changed.emit(chosen)

    def show_dest(self, path: str) -> None:
        self.dest_edit.setText(path)
        self.plan.out_dir = path
        self._sync_footer()

    # ------------------------------------------------------ source input
    def refresh_recent(self) -> None:
        self.recent.blockSignals(True)
        self.recent.clear()
        self.recent.addItem("Choose a finished download…", None)
        seen = set()
        for e in self.history.entries:
            if e.is_clip or not e.file_exists or e.filepath in seen:
                continue
            seen.add(e.filepath)
            self.recent.addItem(f"{e.title[:70]}", e.id)
        self.recent.blockSignals(False)

    def _pick_recent(self, index: int) -> None:
        eid = self.recent.currentData()
        if not eid:
            return
        entry = self.history.get(eid)
        if entry and entry.file_exists:
            self.load_local(entry.filepath, entry.title or Path(entry.filepath).stem)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a video to clip", self.st.download_dir,
            "Video files (*.mkv *.mp4 *.webm *.mov *.m4v *.avi *.ts);;All files (*)",
        )
        if path:
            self.load_local(path, Path(path).stem)

    def _load_link(self) -> None:
        url = self.link_edit.text().strip()
        if not url:
            self.link_edit.setFocus()
            return
        if "://" not in url and "." not in url:
            self.mode_lab.setText("That does not look like a link.")
            return
        if self._link_probe is not None and self._link_probe.isRunning():
            return
        self.link_btn.setEnabled(False)
        self.link_btn.setText("Reading…")
        self.mode_lab.setText("Reading the link…")
        self._link_probe = ProbeWorker(self.tools, url,
                                       self.st.cookies_from_browser)
        self._link_probe.done.connect(self._on_link_probed)
        self._link_probe.failed.connect(self._on_link_failed)
        self._link_probe.start()

    def _on_link_probed(self, info: MediaInfo) -> None:
        self.link_btn.setEnabled(True)
        self.link_btn.setText("Load link")
        if info.is_live:
            self.mode_lab.setText("Live streams cannot be clipped until they "
                                  "end.")
            return
        self.load_remote(info)

    def _on_link_failed(self, msg: str) -> None:
        self.link_btn.setEnabled(True)
        self.link_btn.setText("Load link")
        self.mode_lab.setText(f"Could not read that link: {msg}")

    def _drop_workers(self) -> None:
        """A new source: nothing still running for the old one may land."""
        for w in (self._dur, self._url_worker, self._kf, *self._frames.values()):
            retire(w)
        self._frames.clear()
        self._pending_create = False

    def load_local(self, path: str, title: str) -> None:
        self._stop_player()
        self._drop_workers()
        self.plan = ClipPlan(title=title, source_path=path,
                             out_dir=self.dest_edit.text().strip()
                             or self.st.download_dir)
        self.preview_source = path
        self.link_edit.clear()
        self.src_lab.setText(title)
        self.mode_lab.setText(f"Cutting straight from the file on disk — {path}")
        self.remote_row.hide()
        self._reset_ranges(1)
        self.note_lab.setText("Reading duration…")
        self.timeline.placeholder = "Reading the file's duration…"
        self.timeline.set_source(0.0, self.plan.ranges)
        self._dur = ProbeDurationWorker(self.tools, path)
        self._dur.done.connect(self._on_duration)
        self._dur.start()

    def load_remote(self, info: MediaInfo) -> None:
        self._stop_player()
        self._relinked = False
        self._drop_workers()
        self.plan = ClipPlan(title=info.title, url=info.url,
                             duration=info.duration or 0.0,
                             out_dir=self.dest_edit.text().strip()
                             or self.st.download_dir)
        self.preview_source = ""
        self.link_edit.setText(info.url)
        self.src_lab.setText(info.title)
        self.mode_lab.setText(
            "Downloading only the selected ranges — the rest is never fetched."
        )
        self.remote_row.show()
        self.lang.clear()
        for code, name in audio_languages(info.formats):
            self.lang.addItem(name if name == code else f"{name} ({code})", code)
        self.lang.setVisible(self.lang.count() > 0)
        self.recent.blockSignals(True)
        self.recent.setCurrentIndex(0)
        self.recent.blockSignals(False)
        self._reset_ranges(1)
        self._sync_all()

        self._resolve_stream(info.url)

    def _resolve_stream(self, url: str) -> None:
        """Find a small progressive stream so the preview can seek it."""
        self.prev_note.setText("Preparing preview stream…")
        # A running QThread must not be dropped: keep it until it ends.
        self._old_workers = [w for w in self._old_workers if w.isRunning()]
        if self._url_worker is not None and self._url_worker.isRunning():
            self._url_worker.done.disconnect()
            self._url_worker.failed.disconnect()
            self._old_workers.append(self._url_worker)
        self._url_worker = StreamUrlWorker(self.tools, url,
                                           self.st.cookies_from_browser)
        self._url_worker.done.connect(self._on_stream_url)
        self._url_worker.failed.connect(
            lambda m: self.prev_note.setText(f"Preview unavailable: {m}")
        )
        self._url_worker.start()

    def _on_stream_url(self, url: str) -> None:
        self.preview_source = url
        self.prev_note.setText(
            "Preview is a throwaway low-res render — the clip itself is a "
            "lossless copy."
        )
        self._sync_all()                    # Play needs the source: enable it
        self._queue_thumbs()

    def _link_refused(self, msg: str) -> bool:
        """YouTube sometimes refuses a stream link (403), and every link
        expires after a few hours: fetch a fresh one, once per success."""
        if self.plan.is_local or "403" not in msg or self._relinked:
            return False
        self._relinked = True
        self._resolve_stream(self.plan.url)
        return True

    def _on_duration(self, secs: float) -> None:
        self.plan.duration = secs or None
        if not secs:
            self.note_lab.setText("Could not read this file's duration")
            self.timeline.placeholder = (
                "ffprobe could not read a duration from this file")
        else:
            self.note_lab.setText("")
            self.timeline.placeholder = "Load a video to see its timeline"

        # Ranges may already exist: they were created before the length was
        # known, and the user can edit them while the probe runs. Clamp them
        # into the real duration rather than recreating them, which used to
        # throw away whatever had been set.
        if secs:
            for r in self.plan.ranges:
                r.start = max(0.0, min(r.start, secs))
                r.end = max(r.start + 0.05, min(r.end, secs))
        if not self.plan.ranges:
            self._reset_ranges(1)
        self._sync_all()
        self._queue_thumbs()

    # ----------------------------------------------------------- ranges
    def _default_range(self, index: int) -> ClipRange:
        dur = self.plan.duration or 0.0
        span = max(5.0, min(30.0, dur / 10.0) if dur else 30.0)
        if self.plan.ranges:
            start = min(self.plan.ranges[-1].end, max(0.0, dur - span)) if dur \
                else self.plan.ranges[-1].end
        else:
            start = 0.0
        return self._inherit(
            ClipRange(start, min(start + span, dur) if dur else start + span))

    def _inherit(self, r: ClipRange) -> ClipRange:
        """A new clip takes the selected clip's shape, crop and resolution,
        so a batch is set up once (custom clips; lossless ignores them)."""
        model = self._current_range()
        if model is not None:
            r.aspect, r.crop, r.res = model.aspect, model.crop, model.res
        return r

    def _reset_ranges(self, n: int) -> None:
        self.plan.ranges = []
        for i in range(n):
            self.plan.ranges.append(self._default_range(i))
        self.count.blockSignals(True)
        self.count.setValue(n)
        self.count.blockSignals(False)

    def _set_count(self, n: int) -> None:
        cur = len(self.plan.ranges)
        if n > cur:
            for i in range(cur, n):
                self.plan.ranges.append(self._default_range(i))
        elif n < cur:
            del self.plan.ranges[n:]
        self._sync_all()
        self._queue_thumbs()

    def _reset(self) -> None:
        """Clear the clip list back to one default range, keeping the source."""
        self._stop_player()
        self._reset_ranges(1)
        self.hzoom = 1.0
        self.vzoom = 28
        self.timeline.set_lane_height(self.vzoom)
        self.timeline.set_current(0)
        self.note_lab.setText("")
        self.screen.setText("Select a clip and press Play")
        for view, cap in ((self.in_thumb, "IN"), (self.out_thumb, "OUT")):
            view.setText(cap)
        self._sync_all()
        self._queue_thumbs()

    def _note(self, text: str) -> None:
        """Set the status line AND make sure the user can actually see it.

        This row sits above the timeline, so on a short window it is often
        scrolled out of view. A refusal printed where nobody is looking is
        indistinguishable from a button that did nothing.
        """
        self.note_lab.setText(text)
        if text:
            self.scroll.ensureWidgetVisible(self.note_lab, 0, 40)

    def _generate_sequential(self) -> None:
        """'45 s x 10' -> ten back-to-back 45-second clips."""
        # Guard, not decoration. The duration arrives from a background
        # ffprobe, and laying clips out before it lands used to "work" and
        # then be silently wrecked: _on_duration clamps every range into the
        # real length, collapsing the whole set. That race is exactly why
        # this button felt like it worked only sometimes.
        if not self.plan.title:
            self._note("Load a video first.")
            return
        if not self.plan.duration:
            self._note("Still reading the video's length — try again in a "
                       "moment.")
            return

        ranges, note = C.sequential_ranges(
            begin=self.plan.ranges[0].start if self.plan.ranges else 0.0,
            span=self.gen_len.value(),
            count=self.gen_count.value(),
            duration=self.plan.duration,
            limit=self.max_clips,
        )
        if not ranges:
            self._note(f"Cannot lay these out — {note}.")
            return

        n = len(ranges)
        self._note(f"Laid out {n} clip{'s' if n != 1 else ''}"
                   + (f" — {note}." if note else "."))
        self.plan.ranges = [self._inherit(r) for r in ranges]
        self.count.blockSignals(True)
        self.count.setValue(len(ranges))
        self.count.blockSignals(False)
        self.timeline.set_current(0)
        self._sync_all()
        self._queue_thumbs()

    # -------------------------------------------------------------- sync
    def _on_timeline_drag(self) -> None:
        # Only the dragged clip changes: rebuilding all 20 rows on every
        # mouse move is what made long lists stutter.
        i = self.timeline.current
        if 0 <= i < min(self.table.rowCount(), len(self.plan.ranges)):
            self.table.blockSignals(True)
            self._fill_row(i, self.plan.ranges[i])
            self.table.blockSignals(False)
        else:
            self._fill_table()
        self._sync_footer()

    def _on_timeline_commit(self) -> None:
        self._sync_all()
        self._release_if_stale()
        self._queue_thumbs()

    def _sync_all(self) -> None:
        self.timeline.set_source(self.plan.duration or 0.0, self.plan.ranges)
        self._apply_zoom()
        self._fill_table()
        self._sync_footer()

    def _fill_table(self) -> None:
        t = self.table
        t.blockSignals(True)
        t.setRowCount(len(self.plan.ranges))
        for i, r in enumerate(self.plan.ranges):
            self._fill_row(i, r)
        t.blockSignals(False)
        if 0 <= self.timeline.current < t.rowCount():
            t.selectRow(self.timeline.current)

    def _fill_row(self, i: int, r: ClipRange) -> None:
        t = self.table
        num = QTableWidgetItem(str(i + 1))
        num.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        num.setForeground(QColor(C.clip_color(i)))
        t.setItem(i, COL_NUM, num)

        on = QTableWidgetItem()
        on.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled
                    | Qt.ItemIsSelectable)
        on.setCheckState(Qt.Checked if r.enabled else Qt.Unchecked)
        t.setItem(i, COL_ON, on)

        for col, value in ((COL_IN, r.start), (COL_OUT, r.end)):
            item = QTableWidgetItem(C.format_timestamp(value, with_ms=True))
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable
                          | Qt.ItemIsEditable)
            t.setItem(i, col, item)

        length = QTableWidgetItem(C.format_timestamp(r.length, with_ms=True))
        length.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        t.setItem(i, COL_LEN, length)

        cell = QTableWidgetItem(self._real_text(r))
        cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        t.setItem(i, COL_REAL, cell)

    def _real_text(self, r: ClipRange) -> str:
        """The last column: where a lossless cut really starts."""
        if r.actual_start is None:
            return ("— press Check keyframes" if self.plan.is_local
                    else "snaps to a keyframe when fetched")
        if r.lead_in < 0.001:
            return f"{C.format_timestamp(r.actual_start, True)}  (exact)"
        return (f"{C.format_timestamp(r.actual_start, True)}  "
                f"(+{r.lead_in:.2f}s earlier)")

    def _sync_footer(self) -> None:
        active = [r for r in self.plan.ranges if r.enabled]
        n = len(active)
        total = sum(r.length for r in active)
        if not self.plan.title:
            self.out_lab.setText("Load a video to start clipping")
            self.create_btn.setEnabled(False)
            self.play_btn.setEnabled(False)
            self.gen_btn.setEnabled(False)
            return
        self.out_lab.setText(
            f"{n} clip{'s' if n != 1 else ''}  ·  {C.format_timestamp(total)} "
            f"total  →  {self.plan.folder()}"
        )
        self.create_btn.setEnabled(n > 0)
        self.create_btn.setText(
            f"Create {n} clip{'s' if n != 1 else ''}" if n else "Create clips")
        self.snap_btn.setEnabled(self.plan.is_local and n > 0
                                 and not self.vertical)
        # Only offer "Lay out" once the length is known: without it the
        # generator has nothing to fit the clips into.
        ready = bool(self.plan.duration)
        self.gen_btn.setEnabled(ready)
        self.gen_btn.setToolTip(
            "Replace the clip list with back-to-back clips of that length, "
            "starting from the first clip's IN point."
            if ready else "Waiting for the video's length…")
        self.play_btn.setEnabled(bool(self.preview_source) and n > 0)

    def _select_row(self, index: int) -> None:
        if 0 <= index < self.table.rowCount():
            self.table.selectRow(index)
        self._release_if_stale()
        self._queue_thumbs()
        self._current_changed()

    def _on_row_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.timeline.set_current(rows[0].row())
            self._release_if_stale()
            self._queue_thumbs()
            self._current_changed()

    def _current_changed(self) -> None:
        """Another clip was selected; the Custom page loads its settings."""

    # ------------------------------------------------- clip list editing
    def _remove_clip(self) -> None:
        i = self.timeline.current
        if len(self.plan.ranges) <= 1 or not (0 <= i < len(self.plan.ranges)):
            return
        del self.plan.ranges[i]
        self._after_list_edit(min(i, len(self.plan.ranges) - 1))

    def _duplicate_clip(self) -> None:
        i = self.timeline.current
        if not (0 <= i < len(self.plan.ranges)):
            return
        if len(self.plan.ranges) >= self.max_clips:
            self._note(f"Up to {self.max_clips} clips here.")
            return
        self.plan.ranges.insert(i + 1, copy.deepcopy(self.plan.ranges[i]))
        self._after_list_edit(i + 1)

    def _after_list_edit(self, current: int) -> None:
        self._stop_player()
        self.count.blockSignals(True)
        self.count.setValue(len(self.plan.ranges))
        self.count.blockSignals(False)
        self.timeline.set_current(current)
        self._sync_all()
        self._queue_thumbs()
        self._current_changed()

    def _table_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        self._select_row(row)
        menu = QMenu(self)
        menu.addAction("Duplicate clip", self._duplicate_clip)
        gone = menu.addAction("Remove clip", self._remove_clip)
        gone.setEnabled(len(self.plan.ranges) > 1)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _mark(self, which: str) -> None:
        """I / O: move the playing clip's IN or OUT to the playhead."""
        r = self._current_range()
        if (r is None or self._bound != self._signature()
                or self.preview.state == "stopped"):
            self._note("Play a clip, then press I or O to set its IN or OUT "
                       "at that moment.")
            return
        # The playhead counts from where playback began, not from the IN
        # just moved, so I then O in one pass marks both moments.
        at = self._bound_start + self._playhead
        if which == "in" and at < r.end - 0.05:
            r.start = at
        elif which == "out" and at > r.start + 0.05:
            r.end = at
        else:
            return
        r.actual_start = None
        self._bound = self._signature()     # same clip: keep it playing
        self._sync_all()
        self._queue_thumbs()

    def _toggle_play(self) -> None:
        if self.play_btn.isEnabled():
            self._on_play_clicked()

    def _on_cell_edited(self, item: QTableWidgetItem) -> None:
        row, col = item.row(), item.column()
        if not (0 <= row < len(self.plan.ranges)):
            return
        r = self.plan.ranges[row]
        if col == COL_ON:
            r.enabled = item.checkState() == Qt.Checked
            self._sync_all()
            return
        if col not in (COL_IN, COL_OUT):
            return
        secs = C.parse_timestamp(item.text())
        if secs is None:
            self.note_lab.setText("Use 90, 1:30 or 1:02:03.5")
            self._fill_table()
            return
        self.note_lab.setText("")
        if self.plan.duration:
            secs = min(secs, self.plan.duration)
        if col == COL_IN:
            r.start = max(0.0, secs)
            if r.end <= r.start:
                r.end = min(r.start + 1.0, self.plan.duration or r.start + 1.0)
        else:
            r.end = max(0.0, secs)
            if r.start >= r.end:
                r.start = max(0.0, r.end - 1.0)
        r.actual_start = None
        self._sync_all()
        self._release_if_stale()
        self._queue_thumbs()

    # --------------------------------------------------------- preview
    def _current_range(self) -> ClipRange | None:
        i = self.timeline.current
        if i < 0 or i >= len(self.plan.ranges):
            i = 0
        return self.plan.ranges[i] if self.plan.ranges else None

    def _queue_thumbs(self) -> None:
        if self.preview_source:
            self._thumb_timer.start()

    def _refresh_thumbs(self) -> None:
        r = self._current_range()
        if not r or not self.preview_source:
            return
        for slot, when in ((0, r.start), (1, max(0.0, r.end - 0.1))):
            old = self._frames.get(slot)
            if old is not None and old.isRunning():
                continue
            w = FrameWorker(self.tools, self.preview_source, when, slot)
            w.done.connect(self._on_frame)
            w.failed.connect(self._on_frame_failed)
            self._frames[slot] = w
            w.start()

    def _on_frame(self, slot: int, when: float, img) -> None:
        self._relinked = False
        (self.in_thumb if slot == 0 else self.out_thumb).set_image(img)
        # Nothing playing: show the IN frame on the big screen too, so the
        # clip is visible (and, on the Custom page, framable) at once.
        if slot == 0 and self.preview.state == "stopped":
            self.screen.set_image(img)

    def _on_frame_failed(self, slot: int, msg: str) -> None:
        if self._link_refused(msg):
            return                          # thumbnails re-queue on the new link
        target = self.in_thumb if slot == 0 else self.out_thumb
        target.setText("no frame")

    def _signature(self) -> tuple[int, float, float] | None:
        r = self._current_range()
        if r is None:
            return None
        return (self.timeline.current, round(r.start, 3), round(r.end, 3))

    def _release_if_stale(self) -> None:
        """Drop a loaded clip once the selection moves to a different one.

        Without this, pausing clip 1 and then clicking clip 2 left the
        button saying "Resume" — and pressing it resumed clip 1, not the
        clip you were looking at.
        """
        if self._bound is None:
            return
        if self._signature() == self._bound:
            return
        self._bound = None
        if self.preview.state != "stopped":
            self.preview.stop()
        self.scrub.blockSignals(True)
        self.scrub.setValue(0)
        self.scrub.blockSignals(False)
        self.play_btn.setText("Play")
        self.stop_btn.setEnabled(False)
        self.state_lab.setText("")
        self._update_time(0.0)

    def _start_playback(self, offset: float = 0.0) -> None:
        r = self._current_range()
        if not r or not self.preview_source:
            return
        self._bound = self._signature()
        self._bound_start = r.start
        if self.screen.image is None:     # keep the last frame up, no flash
            self.screen.setText("Decoding…")
        self.preview.play(self.preview_source, r.start, r.length, offset)

    def _on_play_clicked(self) -> None:
        """Play, or pause/resume when the loaded clip is still the one shown."""
        self._release_if_stale()
        if self._bound is not None and self.preview.state in (
                "playing", "paused", "buffering"):
            self.preview.toggle()
            return
        self._start_playback()

    def _on_stop_clicked(self) -> None:
        self.preview.stop()
        self._bound = None
        self.scrub.setValue(0)
        self._update_time(0.0)

    def _on_scrub_released(self) -> None:
        self._scrubbing = False
        r = self._current_range()
        if not r or not self.preview_source:
            return
        where = self.scrub.value() / 1000.0 * r.length
        if self._bound is None or self.preview.state == "stopped":
            self._start_playback(where)
        else:
            self.preview.seek(where)

    def _on_volume(self, value: int) -> None:
        self.preview.set_volume(value / 100.0)
        self.vol_lab.setText(f"{value}%")
        if value and self.mute_btn.isChecked():
            self.mute_btn.setChecked(False)

    def _on_mute(self, on: bool) -> None:
        self.preview.set_muted(on)
        self.mute_btn.setText("Unmute" if on else "Mute")

    def _on_play_state(self, state: str) -> None:
        self.play_btn.setText({"playing": "Pause", "paused": "Resume",
                               "buffering": "Pause"}.get(state, "Play"))
        self.stop_btn.setEnabled(state != "stopped")
        self.scrub.setEnabled(bool(self.preview_source))
        labels = {"buffering": "decoding…", "playing": "", "paused": "paused",
                  "stopped": ""}
        note = labels.get(state, "")
        if state == "playing" and not self.preview.has_sound:
            note = "no audio track"
        self.state_lab.setText(note)
        if state == "stopped" and self.loop_btn.isChecked():
            # Reached the end with Loop on: start the same range again.
            r = self._current_range()
            if r and self.preview_source and self.scrub.value() >= 995:
                QTimer.singleShot(120, self._start_playback)

    def _on_play_frame(self, img, at: float) -> None:
        self.screen.set_image(img)

    def _on_position(self, at: float) -> None:
        self._playhead = at
        if self._scrubbing:
            return
        total = max(0.05, self.preview.length)
        self.scrub.blockSignals(True)
        self.scrub.setValue(int(min(1.0, at / total) * 1000))
        self.scrub.blockSignals(False)
        self._update_time(at)

    def _update_time(self, at: float) -> None:
        total = self.preview.length or (
            self._current_range().length if self._current_range() else 0.0)
        self.time_lab.setText(
            f"{C.format_timestamp(at)} / {C.format_timestamp(total)}")

    def _on_play_failed(self, msg: str) -> None:
        self.play_btn.setText("Play")
        self.stop_btn.setEnabled(False)
        self.state_lab.setText("")
        if self._link_refused(msg):
            self.screen.setText("Refreshing the preview link — press Play again")
            return
        self.screen.setText("Preview failed")
        self.prev_note.setText(f"Preview failed: {msg}")

    def _stop_player(self) -> None:
        self._bound = None
        self.preview.stop()

    def hideEvent(self, event) -> None:                  # noqa: N802
        # Leaving the page pauses the preview: nobody is watching, and on a
        # slow PC the decode would compete with whatever page is shown.
        if self.preview.state in ("playing", "buffering"):
            self.preview.pause()
        super().hideEvent(event)

    # ------------------------------------------------------- keyframes
    def _snap(self, create_after: bool = False) -> None:
        if not self.plan.is_local:
            if create_after:
                self._enqueue()
            return
        targets = [r for r in self.plan.ranges if r.enabled]
        if not targets:
            return
        self._pending_create = create_after
        self.snap_btn.setEnabled(False)
        self.create_btn.setEnabled(False)
        self.note_lab.setText("Looking for keyframes…")
        retire(self._kf)          # editing a range re-enables Snap mid-scan
        self._kf = KeyframeWorker(self.tools, self.plan.source_path,
                                  [r.start for r in targets])
        self._kf.progress.connect(
            lambda i, n: self.note_lab.setText(f"Looking for keyframes… {i}/{n}"))
        self._kf.done.connect(self._on_keyframes)
        self._kf.start()

    def _on_keyframes(self, results: list) -> None:
        for r, kf in zip([r for r in self.plan.ranges if r.enabled], results):
            r.actual_start = kf
        self.note_lab.setText("")
        self.snap_btn.setEnabled(True)
        self._sync_all()
        if self._pending_create:
            self._pending_create = False
            self._enqueue()

    # ---------------------------------------------------------- create
    def _create(self) -> None:
        if self.plan.is_local and not self.vertical:
            self._snap(create_after=True)
        else:
            self._enqueue()

    def _enqueue(self) -> None:
        active = self.plan.active
        if not active:
            return
        out_dir = self.plan.out_dir or self.st.download_dir
        try:
            C.clip_folder(out_dir, self.plan.title).mkdir(parents=True,
                                                          exist_ok=True)
        except OSError as exc:
            # Said out loud: a failure here used to vanish, and Create
            # looked like a button that did nothing.
            QMessageBox.warning(self, "Cannot save clips there",
                                folder_error(exc))
            return

        choice = FormatChoice(mode="both", kind="preset",
                              quality=self.qual.currentData() or "best",
                              codec=self.codec.currentData() or "any",
                              audio_lang=self.lang.currentData() or "")
        entries: list[Entry] = []
        for i, r in enumerate(active, start=1):
            fields = dict(
                title=f"{self.plan.title} — clip {i}",
                clip_of=self.plan.title, clip_index=i,
                clip_start=r.start, clip_end=r.end,
                clip_actual_start=(r.actual_start if r.actual_start is not None
                                   else -1.0),
                out_dir=out_dir, duration=r.length,
                spec_label=(f"Clip {r.label}  ·  "
                            f"{C.format_timestamp(r.length)}  ·  lossless"),
                url=self.plan.url,
            )
            if self.plan.is_local:
                fields.update(kind="clip_local",
                              source_path=self.plan.source_path)
            else:
                fields.update(kind="clip_remote", mode="both",
                              choice_kind="preset", quality=choice.quality,
                              codec=choice.codec, selector=choice.selector(),
                              sort=choice.sort(), container=self.st.container,
                              speed_mbps=self.st.speed_limit_mbps,
                              audio_lang=(self.lang.currentData() or ""
                                          if self.lang.currentIndex() > 0
                                          else ""))
            fields.update(self._entry_extras(r))
            entries.append(Entry(**fields))
        self.queue_requested.emit(entries)
        self.go_to_queue.emit()

    def _entry_extras(self, r: ClipRange) -> dict:
        """Extra Entry fields for clip *r*; the Custom page adds its own."""
        return {}
