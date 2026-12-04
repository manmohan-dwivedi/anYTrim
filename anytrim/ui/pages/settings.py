"""The Settings page — defaults for new downloads, plus app-wide options.

Everything here is a *default*. Each link carries its own copy of the speed
cap, quality and mode once it is queued, so changing a value here never
rewrites downloads already in the queue.
"""

from __future__ import annotations

from PySide6.QtCore import QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from ... import about
from ...core.history import HISTORY_PATH
from ...core.settings import CONFIG_PATH, Settings
from ...core.tools import Toolchain, app_dir, installer_script
from ..widgets import Card, SpeedSpin, faint, section_label


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    parallel_changed = Signal(int)
    # Emitted after the repair script runs, so the window can re-detect and
    # clear its "yt-dlp was not found" banner without a restart.
    tools_changed = Signal()

    def __init__(self, st: Settings, tools: Toolchain, parent: QWidget | None = None):
        super().__init__(parent)
        self.st, self.tools = st, tools

        wrap = QVBoxLayout(self)
        wrap.setContentsMargins(20, 18, 20, 18)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("ScrollBody")
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(0, 0, 8, 0)
        self.lay.setSpacing(16)

        self._destination()
        self._bandwidth()
        self._output()
        self._embedding()
        self._access()
        self._toolchain()
        self._support()

        self.lay.addStretch(1)
        scroll.setWidget(inner)
        wrap.addWidget(scroll)

    # ------------------------------------------------------------ helpers
    def _card(self, title: str) -> QGridLayout:
        c = Card()
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 15, 18, 17)
        v.setSpacing(12)
        v.addWidget(section_label(title))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(11)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.lay.addWidget(c)
        return g

    def _set(self, key: str, value) -> None:
        setattr(self.st, key, value)
        self.st.save()

    # ------------------------------------------------------------ sections
    def _destination(self) -> None:
        g = self._card("Destination")
        self.dir_input = QLineEdit(self.st.download_dir)
        self.dir_input.editingFinished.connect(
            lambda: self._set("download_dir", self.dir_input.text().strip())
        )
        browse = QPushButton("Browse…")
        browse.setObjectName("Ghost")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self._pick_dir)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.dir_input, 1)
        row.addWidget(browse)
        g.addWidget(QLabel("Folder"), 0, 0)
        g.addLayout(row, 0, 1)

        self.tmpl_input = QLineEdit(self.st.filename_template)
        self.tmpl_input.editingFinished.connect(
            lambda: self._set("filename_template", self.tmpl_input.text().strip())
        )
        g.addWidget(QLabel("Filename"), 1, 0)
        g.addWidget(self.tmpl_input, 1, 1)
        g.addWidget(faint("yt-dlp output template. %(title)s, %(id)s, %(height)s, %(ext)s …"),
                    2, 1)

    def _bandwidth(self) -> None:
        g = self._card("Bandwidth defaults")
        self.speed_spin = SpeedSpin(self.st.speed_limit_mbps)
        self.speed_spin.valueChanged.connect(
            lambda v: self._set("speed_limit_mbps", float(v))
        )
        g.addWidget(QLabel("Default speed cap"), 0, 0)
        g.addWidget(self.speed_spin, 0, 1)
        g.addWidget(faint("Applied to new links. Each queued item keeps its own cap, "
                          "adjustable at any time from the Queue page."), 1, 1)

        self.frag_spin = QSpinBox()
        self.frag_spin.setRange(1, 32)
        self.frag_spin.setValue(self.st.concurrent_fragments)
        self.frag_spin.valueChanged.connect(
            lambda v: self._set("concurrent_fragments", int(v))
        )
        g.addWidget(QLabel("Fragment threads"), 2, 0)
        g.addWidget(self.frag_spin, 2, 1)

        self.par_combo = QComboBox()
        for n in (1, 2, 3, 5, 10):
            self.par_combo.addItem(str(n), n)
        self.par_combo.setCurrentText(str(self.st.max_parallel_jobs))
        self.par_combo.currentIndexChanged.connect(
            lambda _: self.parallel_changed.emit(self.par_combo.currentData())
        )
        g.addWidget(QLabel("Downloads at once"), 3, 0)
        g.addWidget(self.par_combo, 3, 1)
        g.addWidget(faint("Useful cap for long playlists."), 4, 1)

    def _output(self) -> None:
        g = self._card("Output format")
        self.cont_combo = QComboBox()
        self.cont_combo.addItems(["mkv", "mp4", "auto"])
        self.cont_combo.setCurrentText(self.st.container)
        self.cont_combo.currentTextChanged.connect(lambda v: self._set("container", v))
        g.addWidget(QLabel("Video container"), 0, 0)
        g.addWidget(self.cont_combo, 0, 1)
        g.addWidget(faint("mkv accepts any codec combination. mp4 is more portable "
                          "but rejects Opus audio."), 1, 1)

        self.aud_combo = QComboBox()
        self.aud_combo.addItems(["original", "opus", "m4a", "mp3", "flac", "wav"])
        self.aud_combo.setCurrentText(self.st.audio_format)
        self.aud_combo.currentTextChanged.connect(
            lambda v: self._set("audio_format", v)
        )
        g.addWidget(QLabel("Audio-only format"), 2, 0)
        g.addWidget(self.aud_combo, 2, 1)
        lab = faint("'original' keeps the stream untouched — no re-encode. "
                    "mp3/flac/wav re-encode from an already-lossy source.")
        lab.setWordWrap(True)
        g.addWidget(lab, 3, 1)

    def _embedding(self) -> None:
        g = self._card("Embedding")
        pairs = (
            ("Embed metadata", "embed_metadata"),
            ("Embed thumbnail / cover art", "embed_thumbnail"),
            ("Embed chapters", "embed_chapters"),
            ("Embed subtitles", "embed_subs"),
            ("Also save thumbnail as a separate image", "write_thumbnail"),
        )
        for i, (text, key) in enumerate(pairs):
            chk = QCheckBox(text)
            chk.setChecked(bool(getattr(self.st, key)))
            chk.toggled.connect(lambda v, k=key: self._set(k, bool(v)))
            g.addWidget(chk, i, 0, 1, 2)

        self.sub_input = QLineEdit(self.st.sub_langs)
        self.sub_input.editingFinished.connect(
            lambda: self._set("sub_langs", self.sub_input.text().strip())
        )
        g.addWidget(QLabel("Subtitle languages"), len(pairs), 0)
        g.addWidget(self.sub_input, len(pairs), 1)

    def _access(self) -> None:
        g = self._card("Access & appearance")
        self.cookie_combo = QComboBox()
        self.cookie_combo.addItems(
            ["", "chrome", "edge", "firefox", "brave", "opera", "vivaldi", "chromium"]
        )
        self.cookie_combo.setCurrentText(self.st.cookies_from_browser)
        self.cookie_combo.currentTextChanged.connect(
            lambda v: self._set("cookies_from_browser", v)
        )
        g.addWidget(QLabel("Cookies from browser"), 0, 0)
        g.addWidget(self.cookie_combo, 0, 1)
        lab = faint("For age-gated or members-only videos. Close that browser first, "
                    "or it may hold its cookie database locked.")
        lab.setWordWrap(True)
        g.addWidget(lab, 1, 1)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["dark", "light"])
        self.theme_combo.setCurrentText(self.st.theme)
        self.theme_combo.currentTextChanged.connect(self.theme_changed.emit)
        g.addWidget(QLabel("Theme"), 2, 0)
        g.addWidget(self.theme_combo, 2, 1)

    def _toolchain(self) -> None:
        c = Card()
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 15, 18, 17)
        v.setSpacing(8)
        v.addWidget(section_label("Toolchain"))
        # Held so a repair can rewrite them in place; a stale "not found"
        # after a successful install is worse than no panel at all.
        self.tool_labels: list[QLabel] = []
        for _ in range(5):
            lab = QLabel()
            lab.setObjectName("Mono")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(lab)
            self.tool_labels.append(lab)
        self._refresh_tool_labels()
        v.addWidget(faint("Update yt-dlp with:  winget upgrade yt-dlp.yt-dlp"))

        # Self-repair. The installer runs this same script; having it here
        # too means a failed or offline install is recoverable without
        # reinstalling, and a source checkout gets the tools the same way.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.tools_btn = QPushButton(
            "Install missing tools" if not self.tools.complete
            else "Re-check / repair tools")
        self.tools_btn.setObjectName(
            "Primary" if not self.tools.ok else "Ghost")
        self.tools_btn.setCursor(Qt.PointingHandCursor)
        self.tools_btn.clicked.connect(self._install_tools)
        row.addWidget(self.tools_btn)
        self.tools_status = faint("")
        self.tools_status.setWordWrap(True)
        row.addWidget(self.tools_status, 1)
        v.addLayout(row)
        self.lay.addWidget(c)

    def _refresh_tool_labels(self) -> None:
        for lab, text in zip(self.tool_labels, (
            f"yt-dlp   {self.tools.ytdlp or 'not found'}",
            f"ffmpeg   {self.tools.ffmpeg or 'not found'}",
            f"deno     {self.tools.jsruntime or 'not found'}",
            f"settings {CONFIG_PATH}",
            f"history  {HISTORY_PATH}",
        )):
            lab.setText(text)

    def _install_tools(self) -> None:
        """Run installer/install-tools.ps1 and report what it found."""
        script = installer_script()
        if not script:
            self.tools_status.setText(
                "install-tools.ps1 not found beside the app.")
            return

        self.tools_btn.setEnabled(False)
        self.tools_status.setText(
            "Downloading yt-dlp, FFmpeg and Deno… this can take a minute.")

        # QProcess rather than subprocess: no extra thread, and the UI keeps
        # repainting while ~80 MB of ffmpeg comes down.
        self._tools_proc = QProcess(self)
        self._tools_proc.finished.connect(self._tools_done)
        self._tools_proc.start("powershell.exe", [
            "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", script, "-Dest", str(app_dir()), "-Quiet",
        ])

    def _tools_done(self) -> None:
        from ...core.tools import detect
        self.tools = detect()
        self.tools_btn.setEnabled(True)
        self._refresh_tool_labels()
        self.tools_changed.emit()
        if self.tools.complete:
            self.tools_status.setText(
                "Done — yt-dlp, FFmpeg and Deno are ready. No restart needed.")
        else:
            missing = ", ".join(
                n for n, v in (("yt-dlp", self.tools.ytdlp),
                               ("ffmpeg", self.tools.ffmpeg),
                               ("deno", self.tools.jsruntime)) if not v)
            self.tools_status.setText(
                f"Still missing: {missing}. See the log in %TEMP%"
                "\\anYTrim-tools-install.log")

    def _support(self) -> None:
        """Links out: donate, source, issues, and what anYTrim is built on."""
        c = Card()
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 15, 18, 17)
        v.setSpacing(10)
        v.addWidget(section_label("About & support"))

        title = QLabel(f"{about.APP_NAME} {about.VERSION}")
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        v.addWidget(title)
        blurb = faint(about.DONATE_BLURB)
        blurb.setWordWrap(True)
        v.addWidget(blurb)

        row = QHBoxLayout()
        row.setSpacing(8)
        coffee = QPushButton(about.DONATE_LABEL)
        coffee.setObjectName("Primary")
        coffee.setCursor(Qt.PointingHandCursor)
        coffee.clicked.connect(lambda: self._open(about.DONATE_URL))
        row.addWidget(coffee)
        for label, url in (("Source code", about.REPO_URL),
                           ("Report a problem", about.ISSUES_URL),
                           ("User guide", about.DOCS_URL)):
            b = QPushButton(label)
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, u=url: self._open(u))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)

        if about.is_placeholder():
            # Honest rather than silently opening a dead link.
            warn = QLabel("Links are placeholders — set GITHUB_USER and "
                          "DONATE_URL in anytrim/about.py.")
            warn.setObjectName("StatWarn")
            warn.setWordWrap(True)
            v.addWidget(warn)

        v.addWidget(faint("Built on " + ", ".join(
            f"{name} ({licence})" for name, _, licence in about.CREDITS) + "."))
        self.lay.addWidget(c)

    # ------------------------------------------------------------- actions
    @staticmethod
    def _open(url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def _pick_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose download folder", self.st.download_dir
        )
        if chosen:
            self.dir_input.setText(chosen)
            self._set("download_dir", chosen)

    def sync_parallel(self, n: int) -> None:
        self.par_combo.blockSignals(True)
        self.par_combo.setCurrentText(str(n))
        self.par_combo.blockSignals(False)

    def sync_theme(self, value: str) -> None:
        """Show a theme chosen somewhere else -- the header button, or the
        Settings page of another window onto the same settings."""
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentText(value)
        self.theme_combo.blockSignals(False)
