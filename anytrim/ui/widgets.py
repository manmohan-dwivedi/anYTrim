"""Small reusable UI pieces."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractScrollArea, QAbstractSpinBox, QApplication, QButtonGroup,
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ..core.formats import Fmt, human_size


class WheelGuard(QObject):
    """Scrolling a page must not change the boxes it passes over.

    Qt lets the wheel change any combo or spin box under the pointer, so
    scrolling Settings quietly switched "Cookies from browser" to the last
    entry (chromium) and broke every download, and scrolling Clips changed
    the clip count. Until a box is clicked, its wheel scrolls the page.
    """

    def eventFilter(self, obj, event) -> bool:              # noqa: N802
        if not isinstance(obj, (QComboBox, QAbstractSpinBox)):
            return False
        if event.type() == QEvent.Polish:
            # Their default WheelFocus lets the wheel itself focus the box
            # before this filter sees it; click or Tab must do that instead.
            obj.setFocusPolicy(Qt.StrongFocus)
        elif event.type() == QEvent.Wheel and not obj.hasFocus():
            area = obj.parent()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parent()
            if area is not None:
                # Moved directly: a re-sent wheel event carries its scroll
                # phase, and Qt routes it straight back to this box.
                bar = area.verticalScrollBar()
                bar.setValue(bar.value() - round(
                    event.angleDelta().y() / 120 * bar.singleStep()
                    * QApplication.wheelScrollLines()))
            return True
        return False


def install_wheel_guard(app: QApplication) -> None:
    if not hasattr(app, "_wheel_guard"):
        app._wheel_guard = WheelGuard(app)
        app.installEventFilter(app._wheel_guard)


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")


class Divider(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


def section_label(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("SectionLabel")
    return lab


def muted(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("Muted")
    return lab


def faint(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("Faint")
    return lab


class SpeedSpin(QDoubleSpinBox):
    """Megabits-per-second cap. 0 shows as 'Unlimited'."""

    def __init__(self, value: float = 0.0, parent: QWidget | None = None):
        super().__init__(parent)
        self.setRange(0.0, 10_000.0)
        self.setDecimals(1)
        self.setSingleStep(5.0)
        self.setSuffix(" Mbps")
        self.setSpecialValueText("Unlimited")   # shown when value == minimum
        self.setValue(value)
        self.setAccelerated(True)
        self.setToolTip(
            "Maximum download speed for this link, in megabits per second "
            "(the unit a speed test reports). 0 = unlimited.\n"
            "Changing this while the download runs applies immediately."
        )


class SegmentedControl(QWidget):
    """A flat 2-3 option switch. Emits the chosen key."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent: QWidget | None = None):
        super().__init__(parent)
        self._keys: list[str] = []

        wrap = QFrame()
        wrap.setObjectName("SegWrap")
        inner = QHBoxLayout(wrap)
        inner.setContentsMargins(3, 3, 3, 3)
        inner.setSpacing(3)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        for idx, (key, label) in enumerate(options):
            btn = QPushButton(label)
            btn.setObjectName("Seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            self._group.addButton(btn, idx)
            inner.addWidget(btn)
            self._keys.append(key)

        self._group.idClicked.connect(lambda i: self.changed.emit(self._keys[i]))

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(wrap)
        outer.addStretch(1)

    def value(self) -> str:
        return self._keys[self._group.checkedId()]

    def set_value(self, key: str) -> None:
        if key in self._keys:
            self._group.button(self._keys.index(key)).setChecked(True)


class FormatTable(QTableWidget):
    """Single-selection table of yt-dlp formats."""

    picked = Signal(object)  # Fmt | None

    VIDEO_COLS = ["Resolution", "FPS", "Codec", "Bitrate", "Size", "Range", "Ext", "ID"]
    AUDIO_COLS = ["Codec", "Language", "Bitrate", "Sample rate", "Channels", "Size",
                  "Ext", "ID"]

    def __init__(self, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = kind
        cols = self.VIDEO_COLS if kind == "video" else self.AUDIO_COLS
        self.setColumnCount(len(cols))
        self.setHorizontalHeaderLabels(cols)

        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(34)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.setSelectionMode(QTableWidget.SingleSelection)
        self.setEditTriggers(QTableWidget.NoEditTriggers)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        hh = self.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setStretchLastSection(False)
        for i in range(len(cols)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setHighlightSections(False)

        self.itemSelectionChanged.connect(self._emit_pick)

    def load(self, rows: list[Fmt]) -> None:
        self.blockSignals(True)
        self.setRowCount(0)
        for f in rows:
            r = self.rowCount()
            self.insertRow(r)
            cells = (
                [f.resolution, f.fps_label, f.vcodec_label, f.video_bitrate_label,
                 f.size_label, (f.dynamic_range or "SDR"), f.ext, f.format_id]
                if self.kind == "video" else
                [f.acodec_label + (" · DRC" if f.is_drc else ""),
                 f.language_name or "—", f.audio_bitrate_label, f.samplerate_label, f.channels_label,
                 f.size_label, f.ext, f.format_id]
            )
            for c, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if c == 0:
                    item.setData(Qt.UserRole, f)
                self.setItem(r, c, item)
        self.blockSignals(False)
        if self.rowCount():
            self.selectRow(0)
        else:
            self.picked.emit(None)

    def selected_format(self) -> Fmt | None:
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        if not rows:
            return None
        item = self.item(rows[0].row(), 0)
        return item.data(Qt.UserRole) if item else None

    def select_format_id(self, fid: str) -> bool:
        for r in range(self.rowCount()):
            item = self.item(r, 0)
            f: Fmt | None = item.data(Qt.UserRole) if item else None
            if f and f.format_id == fid:
                self.selectRow(r)
                return True
        return False

    def _emit_pick(self) -> None:
        self.picked.emit(self.selected_format())


class QueueRow(Card):
    """One download in the queue, with its own controls and speed cap."""

    pause_toggled = Signal(str)
    cancel_asked = Signal(str)
    open_asked = Signal(str)
    speed_changed = Signal(str, float)
    restart_asked = Signal(str)

    def __init__(self, job_id: str, title: str, subtitle: str,
                 speed: float = 0.0, parent: QWidget | None = None):
        super().__init__(parent)
        self.job_id = job_id
        self._applied_speed = float(speed)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 13, 16, 13)
        root.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.title_lab = QLabel(title)
        self.title_lab.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.title_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.spec_lab = QLabel(subtitle)
        self.spec_lab.setObjectName("Mono")
        top.addWidget(self.title_lab, 1)
        top.addWidget(self.spec_lab, 0)
        root.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        root.addWidget(self.bar)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.stat_lab = QLabel("Queued")
        self.stat_lab.setObjectName("Faint")
        bottom.addWidget(self.stat_lab, 1)

        capbox = QFrame()
        capbox.setObjectName("CapBox")
        caprow = QHBoxLayout(capbox)
        caprow.setContentsMargins(9, 5, 5, 5)
        caprow.setSpacing(7)
        cap = QLabel("Max speed")
        cap.setObjectName("Faint")
        caprow.addWidget(cap)

        # Typing in the box does NOT act. Applying a cap restarts yt-dlp, so
        # auto-applying on valueChanged would fire a restart on every
        # keystroke and arrow press. The Apply button is the commit.
        self.speed_spin = SpeedSpin(speed)
        self.speed_spin.setFixedWidth(128)
        self.speed_spin.valueChanged.connect(self._on_speed_typed)
        self.speed_spin.lineEdit().returnPressed.connect(self._apply_speed)
        caprow.addWidget(self.speed_spin)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setObjectName("Primary")
        self.apply_btn.setEnabled(False)
        self.apply_btn.setCursor(Qt.PointingHandCursor)
        self.apply_btn.setToolTip(
            "Apply this speed cap. The download reconnects and continues "
            "from where it is — nothing is re-downloaded."
        )
        self.apply_btn.clicked.connect(self._apply_speed)
        caprow.addWidget(self.apply_btn)

        self.capbox = capbox
        bottom.addWidget(capbox)

        self.restart_btn = QPushButton("Restart")
        self.restart_btn.setObjectName("Ghost")
        self.restart_btn.setToolTip(
            "Reconnect and carry on from the .part file. Use this if the "
            "download has stalled."
        )
        self.restart_btn.clicked.connect(
            lambda: self.restart_asked.emit(self.job_id)
        )

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("Ghost")
        self.pause_btn.clicked.connect(lambda: self.pause_toggled.emit(self.job_id))

        self.folder_btn = QPushButton("Show")
        self.folder_btn.setObjectName("Ghost")
        self.folder_btn.clicked.connect(lambda: self.open_asked.emit(self.job_id))
        self.folder_btn.hide()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("Ghost")
        self.cancel_btn.clicked.connect(lambda: self.cancel_asked.emit(self.job_id))

        # The action buttons live in a fixed-width tray. Rows show different
        # numbers of buttons (Restart only while running, Show only when
        # done), and without a reserved width the speed box would slide left
        # and right from row to row.
        tray = QWidget()
        trow = QHBoxLayout(tray)
        trow.setContentsMargins(0, 0, 0, 0)
        trow.setSpacing(8)
        trow.addStretch(1)
        for b in (self.restart_btn, self.pause_btn, self.folder_btn,
                  self.cancel_btn):
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(84)
            trow.addWidget(b)
        tray.setMinimumWidth(268)
        bottom.addWidget(tray)
        root.addLayout(bottom)

    # -- speed cap ---------------------------------------------------------
    def _on_speed_typed(self, value: float) -> None:
        self.apply_btn.setEnabled(abs(float(value) - self._applied_speed) > 1e-9)

    def _apply_speed(self) -> None:
        value = float(self.speed_spin.value())
        if abs(value - self._applied_speed) < 1e-9:
            return
        self._applied_speed = value
        self.apply_btn.setEnabled(False)
        self.speed_changed.emit(self.job_id, value)

    def set_speed_silently(self, mbps: float) -> None:
        """Reflect the manager's value without triggering an apply."""
        self._applied_speed = float(mbps)
        self.speed_spin.blockSignals(True)
        self.speed_spin.setValue(mbps)
        self.speed_spin.blockSignals(False)
        self.apply_btn.setEnabled(False)

    # -- visual states -----------------------------------------------------
    def _controls(self, *, pause: str | None, restart: bool, cancel: bool,
                  folder: bool, speed: bool) -> None:
        if pause is None:
            self.pause_btn.hide()
        else:
            self.pause_btn.setText(pause)
            self.pause_btn.show()
        self.restart_btn.setVisible(restart)
        self.cancel_btn.setVisible(cancel)
        self.folder_btn.setVisible(folder)
        self.capbox.setVisible(speed)

    def set_progress(self, pct: float | None, detail: str,
                     stalled: bool = False) -> None:
        self._tint("Stalled" if stalled else "")
        if pct is None:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(pct * 10))
        self.stat_lab.setText(detail)
        self._controls(pause="Pause", restart=True, cancel=True,
                       folder=False, speed=True)

    def set_paused(self, detail: str, pct: float | None = None) -> None:
        self.bar.setRange(0, 1000)
        if pct is not None:
            self.bar.setValue(int(pct * 10))
        self._tint("Paused")
        self.stat_lab.setText(detail)
        self._controls(pause="Resume", restart=False, cancel=True,
                       folder=False, speed=True)

    def set_done(self, detail: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self._tint("Done")
        self.stat_lab.setText(detail)
        self._controls(pause=None, restart=False, cancel=False,
                       folder=True, speed=False)

    def set_error(self, detail: str, pct: float | None = None) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(int((pct if pct is not None else 100.0) * 10))
        self._tint("Error")
        self.stat_lab.setText(detail)
        self._controls(pause="Retry", restart=False, cancel=True,
                       folder=False, speed=True)

    def set_queued(self, detail: str = "Queued") -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self._tint("")
        self.stat_lab.setText(detail)
        self._controls(pause="Pause", restart=False, cancel=True,
                       folder=False, speed=True)

    def _tint(self, name: str) -> None:
        self.bar.setObjectName(name)
        self.bar.style().unpolish(self.bar)
        self.bar.style().polish(self.bar)


def progress_detail(downloaded: int, total: int | None,
                    speed: float | None, eta: int | None) -> str:
    bits = []
    if total:
        bits.append(f"{human_size(downloaded)} of {human_size(total)}")
    elif downloaded:
        bits.append(human_size(downloaded))
    if speed:
        bits.append(f"{human_size(speed)}/s")
    if eta:
        m, s = divmod(int(eta), 60)
        h, m = divmod(m, 60)
        bits.append(f"ETA {h}:{m:02d}:{s:02d}" if h else f"ETA {m}:{s:02d}")
    return "  ·  ".join(bits) or "Starting…"
