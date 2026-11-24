"""The anYTrim main window: header, page switching, and app-level wiring."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from ..core.history import Entry, History
from ..core.settings import Settings
from ..core.tools import detect
from .jobs import JobManager
from .pages.clips import ClipsPage
from .pages.download import DownloadPage
from .pages.history import HistoryPage
from .pages.queue import QueuePage
from .pages.settings import SettingsPage
from .resources import asset
from .theme import palette_for, stylesheet

(PAGE_DOWNLOAD, PAGE_CLIPS, PAGE_QUEUE,
 PAGE_HISTORY, PAGE_SETTINGS) = range(5)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.st = Settings.load()
        self.tools = detect()
        self.history = History()
        self.manager = JobManager(self.tools, self.st, self.history)

        self.setWindowTitle("anYTrim")
        self.setMinimumSize(1060, 720)
        self.resize(1200, 840)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())

        self.download_page = DownloadPage(self.tools, self.st)
        self.clips_page = ClipsPage(self.tools, self.st, self.history)
        self.queue_page = QueuePage(self.manager)
        self.history_page = HistoryPage(self.history, self.manager)
        self.settings_page = SettingsPage(self.st, self.tools)

        self.pages = QStackedWidget()
        for p in (self.download_page, self.clips_page, self.queue_page,
                  self.history_page, self.settings_page):
            self.pages.addWidget(p)
        outer.addWidget(self.pages, 1)

        self._wire()
        self.apply_theme()
        self._restore_interrupted()
        self._refresh_nav()

        self._check_tools()

    # ------------------------------------------------------------- toolchain
    def _check_tools(self) -> None:
        """Show or clear the missing-tools banner on the Download page.

        Points at the in-app repair rather than a winget command: the app
        ships the same script the installer runs, so there is a one-click
        fix and no reason to send someone to a terminal.
        """
        missing = [name for name, found in
                   (("yt-dlp", self.tools.ytdlp), ("FFmpeg", self.tools.ffmpeg))
                   if not found]
        if not missing:
            self.download_page._say("")
            self.download_page.fetch_btn.setEnabled(True)
            return

        what = " and ".join(missing)
        verb = "were" if len(missing) > 1 else "was"
        if self.tools.ytdlp:
            # ffmpeg alone is missing: fetching still works, but merging a
            # separate video and audio stream will not, and nor will clips.
            self.download_page._say(
                f"{what} {verb} not found — downloads that need merging, and all "
                f"clipping, will fail. Settings → Toolchain → Install missing "
                f"tools fixes it.", "warn")
            self.download_page.fetch_btn.setEnabled(True)
        else:
            self.download_page._say(
                f"{what} {verb} not found, so nothing can be downloaded yet. "
                f"Open Settings → Toolchain and press 'Install missing tools'.",
                "err")
            self.download_page.fetch_btn.setEnabled(False)

    def _on_tools_changed(self) -> None:
        """Re-detect after a repair and hand the result to everything."""
        self.tools = detect()
        self.download_page.tools = self.tools
        self.clips_page.tools = self.tools
        self.settings_page.tools = self.tools
        self.manager.tools = self.tools
        self._check_tools()

    # ---------------------------------------------------------------- header
    def _build_header(self) -> QWidget:
        head = QWidget()
        head.setObjectName("Header")
        head.setFixedHeight(56)
        lay = QHBoxLayout(head)
        lay.setContentsMargins(20, 0, 16, 0)
        lay.setSpacing(14)

        # The mark, then the wordmark with YT in the brand red. The label is
        # rebuilt on theme change because that red differs per palette.
        mark = QLabel()
        mark.setObjectName("BrandMark")
        pix = QPixmap(asset("mark-256.png"))
        if not pix.isNull():
            mark.setPixmap(pix.scaled(24, 24, Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))
            lay.addWidget(mark)

        self.brand = QLabel()
        self.brand.setObjectName("Brand")
        self.brand.setTextFormat(Qt.RichText)
        lay.addWidget(self.brand)
        lay.addSpacing(10)

        self.nav: list[QPushButton] = []
        for idx, label in enumerate(
                ["Download", "Clips", "Queue", "History", "Settings"]):
            b = QPushButton(label)
            b.setObjectName("NavTab")
            b.setCheckable(True)
            b.setChecked(idx == 0)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self.go(i))
            lay.addWidget(b)
            self.nav.append(b)

        lay.addStretch(1)
        self.theme_btn = QPushButton("Light" if self.st.theme == "dark" else "Dark")
        self.theme_btn.setObjectName("IconBtn")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("Switch theme")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)
        return head

    def go(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, b in enumerate(self.nav):
            b.setChecked(i == index)
        if index == PAGE_HISTORY:
            self.history_page.reload()
        elif index == PAGE_CLIPS:
            self.clips_page.refresh_recent()

    # ----------------------------------------------------------------- wiring
    def _wire(self) -> None:
        self.settings_page.tools_changed.connect(self._on_tools_changed)
        self.download_page.queue_requested.connect(self._enqueue_many)
        self.download_page.go_to_queue.connect(lambda: self.go(PAGE_QUEUE))
        self.download_page.clip_requested.connect(self._clip_remote)

        self.clips_page.queue_requested.connect(self._enqueue_many)
        self.clips_page.go_to_queue.connect(lambda: self.go(PAGE_QUEUE))

        self.history_page.clip_asked.connect(self._clip_local)
        # Deleting history changes the nav counts and the Clips source list.
        self.history_page.changed.connect(self._refresh_nav)
        self.history_page.changed.connect(self.clips_page.refresh_recent)

        self.queue_page.reveal_asked.connect(self._reveal)

        self.history_page.redownload_asked.connect(self._redownload)
        self.history_page.edit_asked.connect(self._edit_again)
        self.history_page.reveal_asked.connect(self._reveal)
        self.history_page.open_file_asked.connect(self._open_file)

        self.settings_page.theme_changed.connect(self._set_theme)
        self.settings_page.parallel_changed.connect(self._set_parallel)

        self.manager.counts_changed.connect(self._refresh_nav)
        self.manager.changed.connect(lambda _: self._refresh_history_soon())

    # ------------------------------------------------------------- queueing
    def _enqueue_many(self, entries: list[Entry]) -> None:
        for e in entries:
            self.manager.enqueue(e)
        self.history_page.reload()
        self._refresh_nav()

    def _redownload(self, entries: list[Entry]) -> None:
        """Queue fresh copies with the same settings as before."""
        fresh = []
        for old in entries:
            e = Entry(
                url=old.url, title=old.title, uploader=old.uploader,
                duration=old.duration, thumbnail=old.thumbnail,
                mode=old.mode, choice_kind=old.choice_kind, quality=old.quality,
                codec=old.codec, video_id=old.video_id, audio_id=old.audio_id,
                selector=old.selector, sort=old.sort, spec_label=old.spec_label,
                container=old.container, audio_format=old.audio_format,
                speed_mbps=old.speed_mbps, out_dir=old.out_dir or self.st.download_dir,
            )
            fresh.append(e)
        self._enqueue_many(fresh)
        self.go(PAGE_QUEUE)

    def _clip_remote(self, info) -> None:
        """Download page -> Clips, fetching only the ranges chosen there."""
        self.clips_page.refresh_recent()
        self.clips_page.load_remote(info)
        self.go(PAGE_CLIPS)

    def _clip_local(self, path: str, title: str) -> None:
        """History -> Clips, cutting a file already on disk."""
        self.clips_page.refresh_recent()
        self.clips_page.load_local(path, title)
        self.go(PAGE_CLIPS)

    def _edit_again(self, url: str) -> None:
        """Send a history item back to the Download page to change settings."""
        self.go(PAGE_DOWNLOAD)
        self.download_page.url_input.setText(url)
        self.download_page.fetch()

    def _restore_interrupted(self) -> None:
        """Anything that was mid-flight when the app last closed comes back
        as a paused job, so its .part file can be resumed."""
        for entry in self.history.mark_interrupted():
            self.manager.adopt(entry)

    # ------------------------------------------------------------- app bits
    def _set_parallel(self, n: int) -> None:
        self.manager.set_parallel_limit(n)
        self.queue_page.refresh_header()
        self.settings_page.sync_parallel(n)

    def _set_theme(self, value: str) -> None:
        self.st.theme = value
        self.st.save()
        self.theme_btn.setText("Light" if value == "dark" else "Dark")
        self.apply_theme()

    def _toggle_theme(self) -> None:
        self.settings_page.theme_combo.setCurrentText(
            "light" if self.st.theme == "dark" else "dark"
        )

    def apply_theme(self) -> None:
        pal = palette_for(self.st.theme)
        app = QApplication.instance()
        if app:
            app.setStyleSheet(stylesheet(pal))
        # Item-view text colours are set per cell, not via the stylesheet,
        # so the history table needs the palette handed to it directly.
        if hasattr(self, "history_page"):
            self.history_page.set_palette(pal)
        # The clip timeline paints itself, so it needs the palette too.
        if hasattr(self, "clips_page"):
            self.clips_page.timeline.set_palette_colors(pal)
        if hasattr(self, "brand"):
            self.brand.setText(
                f'an<span style="color:{pal.brand}">YT</span>rim')

    def _refresh_nav(self) -> None:
        counts = self.manager.counts()
        live = counts.get("running", 0) + counts.get("queued", 0) + counts.get("paused", 0)
        self.nav[PAGE_QUEUE].setText(f"Queue ({live})" if live else "Queue")
        missing = self.history.counts().get("missing", 0)
        total = len(self.history.entries)
        self.nav[PAGE_HISTORY].setText(f"History ({total})" if total else "History")

    def _refresh_history_soon(self) -> None:
        if self.pages.currentIndex() == PAGE_HISTORY:
            self.history_page.reload()
        self._refresh_nav()

    # ----------------------------------------------------------- file ops
    def _open_file(self, path: str) -> None:
        try:
            if path and Path(path).is_file():
                os.startfile(path)                       # noqa: S606
        except Exception:                                # noqa: BLE001
            pass

    def _reveal(self, path: str, select: bool = False) -> None:
        try:
            p = Path(path)
            if select and p.is_file():
                subprocess.Popen(["explorer", f"/select,{p}"])
            else:
                target = p if p.is_dir() else p.parent
                target.mkdir(parents=True, exist_ok=True)
                os.startfile(str(target))                # noqa: S606
        except Exception:                                # noqa: BLE001
            pass

    # ---------------------------------------------------------------- close
    def closeEvent(self, event) -> None:                 # noqa: N802
        self.manager.shutdown()
        self.st.save()
        super().closeEvent(event)
