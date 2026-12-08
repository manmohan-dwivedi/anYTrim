"""A video frame with a crop window you can drag, resize and zoom.

Used three times on the Clips page: the big preview, where the crop is
edited, and the IN/OUT thumbnails, which only show it. With no crop set it
is a plain frame viewer.

How it behaves, editor style:
  * drag inside the window to move it
  * drag a corner or an edge handle to resize it; with an aspect locked,
    every handle keeps that shape
  * mouse wheel zooms the window in or out around its centre
  * double-click resets it to the largest window of the current shape

The crop is a rectangle in fractions of the frame (see core/clips.py), so
the low-res preview and the full-size source agree on it. Preview frames
are letterboxed to 16:9, so ``content_aspect`` (the source's real shape)
says where the picture sits inside them.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.clips import MIN_SIDE, Rect, clamp_rect

RED, ORANGE = QColor("#ff4559"), QColor("#ff9a4d")
HANDLE = 9                       # handle size in pixels
GRAB = 12                        # how near a handle counts as on it

# Handle names: which edges each one moves.
_HANDLES = {
    "tl": (1, 1, 0, 0), "t": (0, 1, 0, 0), "tr": (0, 1, 1, 0),
    "r": (0, 0, 1, 0), "br": (0, 0, 1, 1), "b": (0, 0, 0, 1),
    "bl": (1, 0, 0, 1), "l": (1, 0, 0, 0),
}
_CURSORS = {
    "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
    "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
    "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
}


class CropView(QWidget):
    crop_changed = Signal(object)        # Rect, while dragging too
    reset_requested = Signal()

    def __init__(self, text: str = "", interactive: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.interactive = interactive
        self.image: QImage | None = None
        self.text = text
        self.rect_f: Rect | None = None      # None: no crop shown
        self.aspect: float | None = None     # pixel width/height when locked
        self.content_aspect: float | None = None   # source shape, if known
        self.result = False                  # show only what the clip keeps
        self._drag: tuple[str, QPointF, Rect] | None = None
        self._bg, self._line, self._ink = (
            QColor("#1b1f2a"), QColor("#242836"), QColor("#8d94a6"))
        self.setMouseTracking(interactive)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # ------------------------------------------------------------ setters
    def set_palette_colors(self, pal) -> None:
        self._bg, self._line, self._ink = (
            QColor(pal.surface_alt), QColor(pal.border), QColor(pal.faint))
        self.update()

    def set_image(self, img: QImage | None) -> None:
        self.image = img if img is not None and not img.isNull() else None
        self.update()

    def setText(self, text: str) -> None:            # noqa: N802 (QLabel-like)
        self.image, self.text = None, text
        self.update()

    def set_crop(self, r: Rect | None, aspect: float | None = None) -> None:
        self.rect_f, self.aspect = r, aspect
        self.update()

    def set_result(self, on: bool) -> None:
        """Result view: just the cropped picture, shaped like the clip."""
        self.result = on
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def set_content_aspect(self, aspect: float | None) -> None:
        self.content_aspect = aspect
        self.update()

    # ------------------------------------------------------------ geometry
    @staticmethod
    def _fit(box: QRectF, aspect: float) -> QRectF:
        w = min(box.width(), box.height() * aspect)
        h = w / aspect
        return QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h)

    def image_rect(self) -> QRectF:
        """Where the image is drawn: fitted and centred, 16:9 until known."""
        aspect = (self.image.width() / max(1, self.image.height())
                  if self.image else 16 / 9)
        pad = HANDLE if self.interactive else 1     # room for the handles
        return self._fit(QRectF(self.rect()).adjusted(pad, pad, -pad, -pad),
                         aspect)

    def frame_rect(self) -> QRectF:
        """The picture itself, inside any letterbox bars."""
        box = self.image_rect()
        return self._fit(box, self.content_aspect) if self.content_aspect             else box

    def _crop_px(self) -> QRectF:
        f, (x, y, w, h) = self.frame_rect(), self.rect_f
        return QRectF(f.x() + x * f.width(), f.y() + y * f.height(),
                      w * f.width(), h * f.height())

    def _handle_points(self) -> dict[str, QPointF]:
        c = self._crop_px()
        mx, my = c.center().x(), c.center().y()
        return {"tl": c.topLeft(), "t": QPointF(mx, c.top()),
                "tr": c.topRight(), "r": QPointF(c.right(), my),
                "br": c.bottomRight(), "b": QPointF(mx, c.bottom()),
                "bl": c.bottomLeft(), "l": QPointF(c.left(), my)}

    def _hit(self, pos: QPointF) -> str | None:
        if self.rect_f is None:
            return None
        for name, pt in self._handle_points().items():
            if abs(pos.x() - pt.x()) <= GRAB and abs(pos.y() - pt.y()) <= GRAB:
                return name
        return "move" if self._crop_px().contains(pos) else None

    # ------------------------------------------------------------- paint
    def paintEvent(self, _event) -> None:                 # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QPainterPath()
        outer.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                             8, 8)
        p.fillPath(outer, self._bg)
        p.setPen(QPen(self._line, 1))
        p.drawPath(outer)

        if self.image is None:
            p.setPen(self._ink)
            p.drawText(self.rect(), Qt.AlignCenter, self.text)
            return

        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setClipPath(outer)
        if self.result and self.rect_f is not None:
            self._paint_result(p)
            return
        p.drawImage(self.image_rect(), self.image)
        f = self.frame_rect()
        if self.rect_f is None:
            return

        c = self._crop_px()
        shade = QColor(0, 0, 0, 160)
        p.fillRect(QRectF(f.left(), f.top(), f.width(), c.top() - f.top()), shade)
        p.fillRect(QRectF(f.left(), c.bottom(), f.width(), f.bottom() - c.bottom()), shade)
        p.fillRect(QRectF(f.left(), c.top(), c.left() - f.left(), c.height()), shade)
        p.fillRect(QRectF(c.right(), c.top(), f.right() - c.right(), c.height()), shade)

        if self.interactive:
            # Rule of thirds, the framing guide every editor shows.
            p.setPen(QPen(QColor(255, 255, 255, 70), 1))
            for i in (1, 2):
                x = c.left() + c.width() * i / 3
                y = c.top() + c.height() * i / 3
                p.drawLine(QPointF(x, c.top()), QPointF(x, c.bottom()))
                p.drawLine(QPointF(c.left(), y), QPointF(c.right(), y))

        grad = QLinearGradient(c.topLeft(), c.bottomRight())
        grad.setColorAt(0, RED)
        grad.setColorAt(1, ORANGE)
        p.setPen(QPen(grad, 2 if self.interactive else 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(c)

        if self.interactive:
            p.setPen(QPen(RED, 1.5))
            p.setBrush(QColor("#ffffff"))
            for pt in self._handle_points().values():
                p.drawRoundedRect(QRectF(pt.x() - HANDLE / 2, pt.y() - HANDLE / 2,
                                         HANDLE, HANDLE), 2, 2)

    def _paint_result(self, p: QPainter) -> None:
        ir, c = self.image_rect(), self._crop_px()
        sx = self.image.width() / ir.width()
        sy = self.image.height() / ir.height()
        src = QRectF((c.x() - ir.x()) * sx, (c.y() - ir.y()) * sy,
                     c.width() * sx, c.height() * sy)
        pixel_aspect = c.width() / max(1e-6, c.height())
        p.drawImage(self._fit(QRectF(self.rect()).adjusted(6, 6, -6, -6),
                              pixel_aspect), self.image, src)

    # ------------------------------------------------------------- mouse
    def mousePressEvent(self, e) -> None:                 # noqa: N802
        if (not self.interactive or self.result
                or e.button() != Qt.LeftButton):
            return
        hit = self._hit(e.position())
        if hit:
            self._drag = (hit, e.position(), self.rect_f)

    def mouseMoveEvent(self, e) -> None:                  # noqa: N802
        if not self.interactive or self.result or self.rect_f is None:
            return
        if self._drag is None:
            hit = self._hit(e.position())
            self.setCursor(_CURSORS.get(hit, Qt.SizeAllCursor if hit
                                        else Qt.ArrowCursor))
            return
        what, start, r0 = self._drag
        f = self.frame_rect()
        dx = (e.position().x() - start.x()) / f.width()
        dy = (e.position().y() - start.y()) / f.height()
        self._emit(self._moved(r0, dx, dy) if what == "move"
                   else self._resized(r0, what, dx, dy))

    def mouseReleaseEvent(self, _e) -> None:              # noqa: N802
        self._drag = None

    def mouseDoubleClickEvent(self, _e) -> None:          # noqa: N802
        if self.interactive and not self.result and self.rect_f is not None:
            self.reset_requested.emit()

    def wheelEvent(self, e) -> None:                      # noqa: N802
        if not self.interactive or self.result or self.rect_f is None:
            return e.ignore()
        self._emit(self.scaled(self.rect_f,
                               0.92 if e.angleDelta().y() > 0 else 1 / 0.92))

    # ------------------------------------------------------------ math
    def _ratio(self) -> float | None:
        """The locked aspect in fraction units, or None when free."""
        if self.aspect is None:
            return None
        f = self.frame_rect()
        return self.aspect * f.height() / f.width()

    @staticmethod
    def _moved(r: Rect, dx: float, dy: float) -> Rect:
        x, y, w, h = r
        return clamp_rect((x + dx, y + dy, w, h))

    def _resized(self, r: Rect, handle: str, dx: float, dy: float) -> Rect:
        x, y, w, h = r
        left, top, right, bottom = _HANDLES[handle]
        x0, y0, x1, y1 = x, y, x + w, y + h
        if left:
            x0 = min(max(0.0, x0 + dx), x1 - MIN_SIDE)
        if right:
            x1 = max(min(1.0, x1 + dx), x0 + MIN_SIDE)
        if top:
            y0 = min(max(0.0, y0 + dy), y1 - MIN_SIDE)
        if bottom:
            y1 = max(min(1.0, y1 + dy), y0 + MIN_SIDE)
        ratio = self._ratio()
        if ratio is None:
            return (x0, y0, x1 - x0, y1 - y0)
        # Locked: the dragged size wins, the other side follows, anchored on
        # the opposite edge (or the centre, for an edge handle).
        nw, nh = x1 - x0, y1 - y0
        if handle in ("t", "b"):
            nw = nh * ratio
        elif handle in ("l", "r"):
            nh = nw / ratio
        elif nw / ratio > nh:
            nh = nw / ratio
        else:
            nw = nh * ratio
        # Shrink to fit the room left on the anchored side.
        room_w = x1 if left else (1.0 - x0 if right else 1.0)
        room_h = y1 if top else (1.0 - y0 if bottom else 1.0)
        scale = min(1.0, room_w / nw, room_h / nh)
        nw, nh = nw * scale, nh * scale
        if handle in ("t", "b"):
            nx = x + w / 2 - nw / 2
        else:
            nx = x1 - nw if left else x0
        if handle in ("l", "r"):
            ny = y + h / 2 - nh / 2
        else:
            ny = y1 - nh if top else y0
        return clamp_rect((nx, ny, nw, nh))

    def scaled(self, r: Rect, factor: float) -> Rect:
        """*r* grown or shrunk by *factor* around its centre, shape kept."""
        x, y, w, h = r
        factor = min(factor, 1.0 / w, 1.0 / h)
        nw, nh = w * factor, h * factor
        if min(nw, nh) < MIN_SIDE:
            return r
        return clamp_rect((x + w / 2 - nw / 2, y + h / 2 - nh / 2, nw, nh))

    def _emit(self, r: Rect) -> None:
        self.rect_f = r
        self.update()
        self.crop_changed.emit(r)
