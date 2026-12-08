"""A multi-range clip timeline you can drag.

Each clip gets its own lane and its own colour, so overlapping ranges (clip 1
from 0:10 to 0:50 and clip 2 from 0:20 to 1:00) stay readable instead of
piling on top of each other. Drag an end to move that edge, drag the middle
to slide the whole range.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.clips import ClipRange, clip_color, format_timestamp

RULER_H = 26
LANE_H = 28
LANE_GAP = 6
PAD_X = 14
HANDLE_W = 9          # grab zone, in pixels, at each end of a bar


class ClipTimeline(QWidget):
    ranges_changed = Signal()            # live, during a drag
    committed = Signal()                 # on mouse release
    selected = Signal(int)               # lane index, -1 for none

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.duration: float = 0.0
        self.ranges: list[ClipRange] = []
        self.current: int = -1

        self._drag: tuple[int, str, float] | None = None   # lane, what, grab offset
        self._hover: tuple[int, str] | None = None
        self._pal = None
        self.placeholder = "Load a video to see its timeline"
        self.lane_h = LANE_H           # vertical zoom
        self.window: tuple[float, float] | None = None   # visible time range

        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(RULER_H + LANE_H + 16)
        self.setCursor(Qt.ArrowCursor)

    # ------------------------------------------------------------- data
    def set_palette_colors(self, pal) -> None:
        self._pal = pal
        self.update()

    def set_source(self, duration: float, ranges: list[ClipRange]) -> None:
        self.duration = max(0.0, float(duration or 0.0))
        self.ranges = ranges
        self._resize_for_lanes()
        self.update()

    def set_ranges(self, ranges: list[ClipRange]) -> None:
        self.ranges = ranges
        self._resize_for_lanes()
        self.update()

    def set_current(self, index: int) -> None:
        self.current = index
        self.update()

    def set_lane_height(self, px: int) -> None:
        self.lane_h = max(14, min(90, int(px)))
        self._resize_for_lanes()
        self.update()

    def _resize_for_lanes(self) -> None:
        lanes = max(1, len(self.ranges))
        self.setMinimumHeight(RULER_H + lanes * (self.lane_h + LANE_GAP) + 10)
        self.updateGeometry()

    # -------------------------------------------------------- geometry
    @property
    def _track_w(self) -> float:
        return max(1.0, self.width() - 2 * PAD_X)

    def _x_for(self, t: float) -> float:
        if self.duration <= 0:
            return PAD_X
        return PAD_X + (max(0.0, min(t, self.duration)) / self.duration) * self._track_w

    def _t_for(self, x: float) -> float:
        if self.duration <= 0:
            return 0.0
        frac = (x - PAD_X) / self._track_w
        return max(0.0, min(1.0, frac)) * self.duration

    def _lane_rect(self, i: int) -> QRectF:
        top = RULER_H + i * (self.lane_h + LANE_GAP)
        return QRectF(PAD_X, top, self._track_w, self.lane_h)

    def _bar_rect(self, i: int) -> QRectF:
        r = self.ranges[i]
        lane = self._lane_rect(i)
        x1, x2 = self._x_for(min(r.start, r.end)), self._x_for(max(r.start, r.end))
        return QRectF(x1, lane.top(), max(3.0, x2 - x1), lane.height())

    # ----------------------------------------------------------- paint
    def paintEvent(self, _event) -> None:                 # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        pal = self._pal
        bg = QColor(pal.surface_alt) if pal else QColor("#1b1f2a")
        line = QColor(pal.border) if pal else QColor("#242836")
        text = QColor(pal.muted) if pal else QColor("#8b90a0")
        faint = QColor(pal.faint) if pal else QColor("#5a5f70")
        # Paint our own backdrop: the scroll area behind us falls back to
        # the system's light window colour, a white strip on the dark theme.
        p.fillRect(self.rect(), QColor(pal.surface) if pal else QColor("#161922"))

        # --- ruler -------------------------------------------------------
        track = QRectF(PAD_X, RULER_H - 9, self._track_w, 5)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(track, 2.5, 2.5)

        if self.duration > 0:
            f = QFont(self.font())
            f.setPointSizeF(max(7.5, f.pointSizeF() - 1.5))
            p.setFont(f)
            steps = self._tick_step(self.duration)
            t = 0.0
            while t <= self.duration + 1e-6:
                x = self._x_for(t)
                p.setPen(QPen(line, 1))
                p.drawLine(QPointF(x, RULER_H - 14), QPointF(x, RULER_H - 10))
                p.setPen(QPen(faint, 1))
                p.drawText(QRectF(x - 34, 0, 68, 13),
                           Qt.AlignHCenter | Qt.AlignVCenter,
                           format_timestamp(t))
                t += steps
        else:
            p.setPen(QPen(faint, 1))
            p.drawText(self.rect(), Qt.AlignCenter, self.placeholder)
            return

        # --- lanes -------------------------------------------------------
        for i, r in enumerate(self.ranges):
            lane = self._lane_rect(i)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(lane, 6, 6)

            col = QColor(clip_color(i))
            if not r.enabled:
                col.setAlpha(70)
            bar = self._bar_rect(i)

            path = QPainterPath()
            path.addRoundedRect(bar, 6, 6)
            p.fillPath(path, col)

            # selected lane gets a ring
            if i == self.current:
                ring = QColor(pal.text) if pal else QColor("#e6e8ee")
                ring.setAlpha(190)
                p.setPen(QPen(ring, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(bar.adjusted(1, 1, -1, -1), 6, 6)

            # grab handles
            edge = QColor(255, 255, 255, 200)
            inset = max(3.0, bar.height() * 0.25)   # scales with vertical zoom
            for hx in (bar.left() + 4.5, bar.right() - 4.5):
                if bar.width() > 16:
                    p.setPen(QPen(edge, 2))
                    p.drawLine(QPointF(hx, bar.top() + inset),
                               QPointF(hx, bar.bottom() - inset))

            # label
            label = f"{i + 1}   {r.label}   ({format_timestamp(r.length)})"
            p.setFont(self.font())
            if bar.width() > 190:
                p.setPen(QPen(QColor(20, 22, 28, 230), 1))
                p.drawText(bar.adjusted(14, 0, -14, 0),
                           Qt.AlignVCenter | Qt.AlignLeft, label)
            else:
                p.setPen(QPen(text, 1))
                p.drawText(QRectF(bar.right() + 8, bar.top(), 320, bar.height()),
                           Qt.AlignVCenter | Qt.AlignLeft, label)

    @staticmethod
    def _tick_step(duration: float) -> float:
        for step in (1, 5, 10, 15, 30, 60, 120, 300, 600, 900,
                     1800, 3600, 7200, 14400):
            if duration / step <= 8:
                return float(step)
        return duration / 8.0

    # ----------------------------------------------------------- mouse
    def _hit(self, pos) -> tuple[int, str] | None:
        for i in range(len(self.ranges)):
            lane = self._lane_rect(i)
            if not (lane.top() - 3 <= pos.y() <= lane.bottom() + 3):
                continue
            bar = self._bar_rect(i)
            if abs(pos.x() - bar.left()) <= HANDLE_W:
                return i, "start"
            if abs(pos.x() - bar.right()) <= HANDLE_W:
                return i, "end"
            if bar.left() < pos.x() < bar.right():
                return i, "body"
            return i, "lane"
        return None

    def mouseMoveEvent(self, event) -> None:              # noqa: N802
        pos = event.position()
        if self._drag is not None:
            self._apply_drag(pos)
            return
        hit = self._hit(pos)
        self._hover = hit
        if hit and hit[1] in ("start", "end"):
            self.setCursor(Qt.SizeHorCursor)
        elif hit and hit[1] == "body":
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:             # noqa: N802
        if event.button() != Qt.LeftButton or self.duration <= 0:
            return
        pos = event.position()
        hit = self._hit(pos)
        if not hit:
            return
        i, what = hit
        self.current = i
        self.selected.emit(i)
        if what in ("start", "end", "body"):
            grab = self._t_for(pos.x()) - self.ranges[i].start
            self._drag = (i, what, grab)
            if what == "body":
                self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def mouseReleaseEvent(self, event) -> None:           # noqa: N802
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.ArrowCursor)
            self.committed.emit()
        self.update()

    def _apply_drag(self, pos) -> None:
        i, what, grab = self._drag
        r = self.ranges[i]
        t = self._t_for(pos.x())
        tiny = max(0.05, self.duration / 10000.0)

        if what == "start":
            r.start = min(t, r.end - tiny)
        elif what == "end":
            r.end = max(t, r.start + tiny)
        else:
            span = r.end - r.start
            new_start = max(0.0, min(t - grab, self.duration - span))
            r.start = new_start
            r.end = new_start + span

        r.start = max(0.0, min(r.start, self.duration))
        r.end = max(0.0, min(r.end, self.duration))
        r.actual_start = None          # the keyframe snap is now stale
        self.ranges_changed.emit()
        self.update()
