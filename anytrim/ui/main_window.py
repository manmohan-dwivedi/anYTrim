"""The anYTrim main window: header, page switching, and app-level wiring."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPushButton,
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
from .pages.vertical import VerticalPage
from .preview import warm_audio
from .resources import asset
from .theme import palette_for, stylesheet
from .widgets import install_wheel_guard

(PAGE_DOWNLOAD, PAGE_CLIPS, PAGE_QUEUE,
 PAGE_HISTORY, PAGE_SETTINGS) = range(5)


class MainWindow(QMainWindow):
    """One window. There may be more than one; see :attr:`windows`."""

    #: Every window currently open, oldest first.
    #:
    #: One copy of anYTrim keeps **one** download queue, one history and one
    #: settings object; an extra window is an extra view of those, not a
    #: second app. This list is what makes that true: a theme change has to
    #: reach every window, and the queue may only be shut down when the last
    #: one closes. See :mod:`anytrim.ui.instance` for how a second window
    #: comes to be asked for in the first place.
    windows: list["MainWindow"] = []

    #: True while the "open another window?" question is on screen, so that
    #: a flurry of double-clicks asks once instead of once per click.
    _asking = False

    #: True once setup for a new version has been started. The windows then
    #: close without asking about downloads: that question was already put,
    #: and answered, before the update began.
    updating = False

    def __init__(self, shared: "MainWindow | None" = None) -> None:
        super().__init__()
        install_wheel_guard(QApplication.instance())
        if shared is None:
            self.st = Settings.load()
            self.tools = detect()
            self.history = History()
            self.manager = JobManager(self.tools, self.st, self.history)
        else:
            # Deliberately the same objects, not copies. Two windows each
            # holding their own History would both write the whole file on
            # save, and whichever closed last would silently erase the
            # other's downloads.
            self.st, self.tools = shared.st, shared.tools
            self.history, self.manager = shared.history, shared.manager
        MainWindow.windows.append(self)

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
        self.vertical_page = VerticalPage(self.tools, self.st, self.history)
        self.queue_page = QueuePage(self.manager)
        self.history_page = HistoryPage(self.history, self.manager)
        self.settings_page = SettingsPage(self.st, self.tools,
                                          live_jobs=self._live_jobs)

        # The Clips tab holds two pages behind its Lossless/Custom switch.
        self.clips_stack = QStackedWidget()
        self.clips_stack.addWidget(self.clips_page)
        self.clips_stack.addWidget(self.vertical_page)

        self.pages = QStackedWidget()
        for p in (self.download_page, self.clips_stack, self.queue_page,
                  self.history_page, self.settings_page):
            self.pages.addWidget(p)
        outer.addWidget(self.pages, 1)

        self._wire()
        self.apply_theme()
        if shared is None:
            # Resuming interrupted downloads is a once-per-launch job. A
            # second window must not do it again: those entries are already
            # under management, and re-adopting them would double the rows.
            self._restore_interrupted()
            warm_audio()                 # so the first Play starts at once
            # Once per launch, and late enough not to slow the first paint.
            if self.st.check_updates:
                QTimer.singleShot(
                    2500, lambda: self.settings_page.check_for_update(quiet=True))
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
                   (("yt-dlp", self.tools.ytdlp), ("FFmpeg", self.tools.ffmpeg),
                    ("Deno", self.tools.jsruntime))
                   if not found]
        if not missing:
            self.download_page._say("")
            self.download_page.fetch_btn.setEnabled(True)
            return

        if self.tools.ytdlp:
            # yt-dlp is here, so fetching still works for most of the web.
            # Each missing tool takes one part of the job with it, and the
            # user cares about which part, not about the tool's name --
            # hence a clause per tool rather than one list of names.
            lost = []
            if not self.tools.ffmpeg:
                lost.append("FFmpeg is missing, so merging and clipping "
                            "will fail")
            if not self.tools.jsruntime:
                lost.append("Deno is missing, so YouTube will fail — it "
                            "hands out a JavaScript puzzle that needs a real "
                            "engine to solve")
            self.download_page._say(
                "; ".join(lost) + ". Settings → Toolchain → Install "
                "missing tools fixes it.", "warn")
            self.download_page.fetch_btn.setEnabled(True)
        else:
            # "a and b and c" reads like a child wrote it; three or more
            # names want commas.
            what = (" and ".join(missing) if len(missing) < 3
                    else ", ".join(missing[:-1]) + " and " + missing[-1])
            verb = "were" if len(missing) > 1 else "was"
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
        self.vertical_page.tools = self.tools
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
        # Hidden until a start-up check finds a newer release.
        self.update_pill = QPushButton()
        self.update_pill.setObjectName("Primary")
        self.update_pill.setCursor(Qt.PointingHandCursor)
        self.update_pill.hide()
        self.update_pill.clicked.connect(self._update_from_header)
        lay.addWidget(self.update_pill)
        self.theme_btn = QPushButton("Light" if self.st.theme == "dark" else "Dark")
        self.theme_btn.setObjectName("IconBtn")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("Switch theme")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)
        return head

    def go(self, index: int) -> None:
        if index != self.pages.currentIndex():
            self.pages.setCurrentIndex(index)
            self._fade_in(self.pages.currentWidget())
        for i, b in enumerate(self.nav):
            b.setChecked(i == index)
        if index == PAGE_HISTORY:
            self.history_page.reload()
        elif index == PAGE_CLIPS:
            self.clips_stack.currentWidget().refresh_recent()

    @staticmethod
    def _fade_in(page: QWidget) -> None:
        """A short fade as a page appears; the effect is removed after, so
        it costs nothing once the page is on screen."""
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.3)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", page)
        anim.setDuration(150)
        anim.setStartValue(0.3)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    # ----------------------------------------------------------------- wiring
    def _wire(self) -> None:
        self.settings_page.tools_changed.connect(self._on_tools_changed)
        self.download_page.queue_requested.connect(self._enqueue_many)
        self.download_page.go_to_queue.connect(lambda: self.go(PAGE_QUEUE))
        self.download_page.clip_requested.connect(self._clip_remote)
        self.download_page.vertical_requested.connect(self._vertical_remote)

        for page in (self.clips_page, self.vertical_page):
            page.queue_requested.connect(self._enqueue_many)
            page.go_to_queue.connect(lambda: self.go(PAGE_QUEUE))
            self.history_page.changed.connect(page.refresh_recent)
            page.mode_requested.connect(self._set_clip_mode)
        self.vertical_page.power_changed.connect(self.manager.pump)

        # One link, wherever it was pasted: Download and both clip modes
        # show the same one, so changing your mind about what to do with a
        # video never means pasting it again.
        self._link_fields = [self.download_page.url_input,
                             self.clips_page.link_edit,
                             self.vertical_page.link_edit]
        for field in self._link_fields:
            field.textChanged.connect(
                lambda text, src=field: self._sync_link(src, text))

        self.history_page.clip_asked.connect(self._clip_local)
        # Deleting history changes the nav counts and the Clips source list.
        self.history_page.changed.connect(self._refresh_nav)

        self.queue_page.reveal_asked.connect(self._reveal)

        self.history_page.redownload_asked.connect(self._redownload)
        self.history_page.edit_asked.connect(self._edit_again)
        self.history_page.reveal_asked.connect(self._reveal)
        self.history_page.open_file_asked.connect(self._open_file)

        for page in (self.download_page, self.clips_page, self.vertical_page,
                     self.settings_page):
            page.dest_changed.connect(self._set_destination)
        self.settings_page.theme_changed.connect(self._set_theme)
        self.settings_page.parallel_changed.connect(self._set_parallel)
        self.settings_page.update_found.connect(self._show_update_pill)
        self.settings_page.update_launched.connect(self._quit_for_update)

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
        # Copy everything that describes the job and reset only the outcome.
        # Listing fields by hand dropped a clip's range and crop, so "again"
        # on a failed clip downloaded the whole video, uncropped.
        fresh = [replace(old, id=Entry().id, state="queued", filepath="",
                         filesize=0, downloaded=0, error="",
                         added_at=time.time(), finished_at=0.0,
                         out_dir=old.out_dir or self.st.download_dir)
                 for old in entries]
        self._enqueue_many(fresh)
        self.go(PAGE_QUEUE)

    def _sync_link(self, src, text: str) -> None:
        if not text.strip():        # loading a file clears its box only
            return
        for field in self._link_fields:
            if field is not src and field.text() != text:
                field.blockSignals(True)
                field.setText(text)
                field.blockSignals(False)

    def _set_clip_mode(self, mode: str) -> None:
        """Flip the Clips tab between lossless and vertical, keeping the
        loaded video and its clips."""
        new, old = ((self.vertical_page, self.clips_page) if mode == "vertical"
                    else (self.clips_page, self.vertical_page))
        if self.clips_stack.currentWidget() is not new:
            new.adopt(old)
            self._show_clip_page(new)

    def _show_clip_page(self, page) -> None:
        other = (self.vertical_page if page is self.clips_page
                 else self.clips_page)
        other._stop_player()
        if self.clips_stack.currentWidget() is not page:
            self.clips_stack.setCurrentWidget(page)
            self._fade_in(page)
        page.refresh_recent()
        self.go(PAGE_CLIPS)

    def _clip_remote(self, info) -> None:
        """Download page -> Clips, fetching only the ranges chosen there."""
        self._show_clip_page(self.clips_page)
        self.clips_page.load_remote(info)
        # Keep the audio language picked on the Download page.
        i = self.clips_page.lang.findData(self.download_page.lang_combo.currentData())
        if i >= 0:
            self.clips_page.lang.setCurrentIndex(i)
        self.go(PAGE_CLIPS)

    def _vertical_remote(self, info) -> None:
        """Download page -> Clips in vertical mode, same plus a crop."""
        self._show_clip_page(self.vertical_page)
        self.vertical_page.load_remote(info)

    def _clip_local(self, path: str, title: str) -> None:
        """History -> Clips, cutting a file already on disk."""
        self._show_clip_page(self.clips_page)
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
        # The limit belongs to the shared queue, so every window has to be
        # told -- otherwise one window's Settings page goes on showing a
        # number that is no longer in force.
        for w in MainWindow.windows:
            w.queue_page.refresh_header()
            w.settings_page.sync_parallel(n)

    def _set_destination(self, path: str) -> None:
        """One destination for the whole app, remembered across launches.

        An empty box puts the saved folder back rather than saving "".
        """
        if path:
            self.st.download_dir = path
            self.st.save()
        for w in MainWindow.windows:
            w.download_page.show_dest(self.st.download_dir)
            w.clips_page.show_dest(self.st.download_dir)
            w.vertical_page.show_dest(self.st.download_dir)
            w.settings_page.dir_input.setText(self.st.download_dir)

    def _set_theme(self, value: str) -> None:
        self.st.theme = value
        self.st.save()
        # The stylesheet is set on the application, so a second window would
        # restyle itself anyway -- but its header button and its own
        # hand-painted widgets would not. Go through all of them.
        for w in MainWindow.windows:
            w.theme_btn.setText("Light" if value == "dark" else "Dark")
            w.settings_page.sync_theme(value)
            w.apply_theme()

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
            for page in (self.clips_page, self.vertical_page):
                page.timeline.set_palette_colors(pal)
                for view in (page.screen, page.in_thumb, page.out_thumb):
                    view.set_palette_colors(pal)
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

    # -------------------------------------------------------- more windows
    def front(self) -> None:
        """Bring this window up, from wherever it currently is.

        Three steps rather than one: Windows will not simply hand focus to
        a process that did not ask for it, and a minimised window has to be
        restored before raising it does anything visible.
        """
        self.setWindowState(
            (self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_window(self) -> "MainWindow":
        """Open another view onto the same queue, history and settings."""
        window = MainWindow(shared=self)
        window.show()
        window.front()
        return window

    def on_second_launch(self) -> None:
        """Someone started anYTrim again while this copy was running.

        Answering here rather than in the newly started process is what
        makes repeated double-clicking harmless: by now those processes
        have exited, and all that reaches us is one signal per launch.
        While the question is on screen the rest are dropped.
        """
        target = MainWindow.windows[-1] if MainWindow.windows else self
        target.front()
        if MainWindow._asking:
            return

        MainWindow._asking = True
        try:
            box = QMessageBox(target)
            box.setIcon(QMessageBox.Question)
            box.setWindowTitle("anYTrim is already open")
            box.setText("anYTrim is already running.")
            box.setInformativeText(
                "Open a second window as well?\n\nBoth windows share one "
                "download queue, one history and one set of settings, so "
                "nothing is duplicated either way.")
            another = box.addButton("Open another window",
                                    QMessageBox.AcceptRole)
            stay = box.addButton("Use this window", QMessageBox.RejectRole)
            box.setDefaultButton(stay)           # Enter does the safe thing
            box.exec()
            if box.clickedButton() is another:
                target.open_window()
        finally:
            MainWindow._asking = False

    # --------------------------------------------------------------- update
    def _show_update_pill(self, release) -> None:
        self.update_pill.setText(f"Update to {release.version}")
        self.update_pill.setToolTip(f"anYTrim {release.version} is available")
        self.update_pill.show()

    def _update_from_header(self) -> None:
        self.update_pill.hide()
        self.go(PAGE_SETTINGS)          # where progress and any error show
        self.settings_page.start_update()

    def _quit_for_update(self) -> None:
        """Get out of setup's way: close every window, normally.

        Closing rather than QApplication.quit() so the last window still
        pauses running downloads resumably and saves settings and history.
        """
        MainWindow.updating = True
        for window in list(MainWindow.windows):
            window.close()

    # ---------------------------------------------------------------- close
    def _live_jobs(self) -> int:
        """Downloads that closing would stop.

        Paused jobs are already stopped, so they are not counted; the
        queued ones are, because shutting down means they never start.
        """
        counts = self.manager.counts()
        return counts.get("running", 0) + counts.get("queued", 0)

    def closeEvent(self, event) -> None:                 # noqa: N802
        # Only the last window out stops the queue, so only it has
        # anything to warn about -- and minimising it keeps the downloads
        # going, which is what someone reaching for the X usually wants.
        others = [w for w in MainWindow.windows if w is not self]
        live = 0 if others or MainWindow.updating else self._live_jobs()
        if live:
            many = live > 1
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Question)
            box.setWindowTitle("Downloads in progress")
            box.setText(f"{live} download{'s' if many else ''} "
                        f"{'are' if many else 'is'} still going.")
            box.setInformativeText(
                f"Closing anYTrim stops {'them' if many else 'it'} now. "
                "Whatever has already arrived is kept and carries on from "
                "there next time you open the app, but nothing downloads "
                "while anYTrim is shut."
                "\n\nMinimise instead and it keeps "
                "running in the background.")
            minimise = box.addButton("Minimise instead",
                                     QMessageBox.RejectRole)
            box.addButton("Close anyway", QMessageBox.AcceptRole)
            box.setDefaultButton(minimise)   # Enter does the safe thing
            box.exec()
            if box.clickedButton() is minimise:
                event.ignore()
                self.showMinimized()
                return

        if self in MainWindow.windows:
            MainWindow.windows.remove(self)
        # The queue is shared between windows, so only the last one out may
        # stop it. Closing a second window must not cancel the downloads
        # still listed in the first.
        if not MainWindow.windows:
            self.manager.shutdown()
        self.st.save()
        super().closeEvent(event)
