"""The Vertical page: the Clips page plus a crop, for Shorts, Reels, TikTok.

Everything about picking clips — sources, links, the timeline, the table,
the preview transport — is the Clips page, inherited unchanged. This page
adds the crop editor drawn on the preview, and turns every clip into a
cropped, re-rendered H.264 .mp4 (see run_vertical in core/jobs.py) instead
of a lossless copy.

Re-rendering is real work for the processor, so the page is sized for a
slow PC by default: a few clips per batch, rendered one at a time. A
"Powerful PC" switch raises both limits.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from ...core import clips as C
from ...core.history import History
from ...core.settings import Settings
from ...core.tools import Toolchain
from ..widgets import Card, SegmentedControl, faint, section_label
from .clips import ClipsPage

STANDARD_CLIPS, POWERFUL_CLIPS = 3, 8


class SizeWorker(QThread):
    """The source's real frame size, for placing the crop on the preview."""

    done = Signal(str, object)              # source, (w, h) or None

    def __init__(self, tools: Toolchain, source: str):
        super().__init__()
        self.tools, self.source = tools, source

    def run(self) -> None:
        self.done.emit(self.source, C.probe_size(self.tools, self.source))


class VerticalPage(ClipsPage):
    vertical = True
    power_changed = Signal()

    def __init__(self, tools: Toolchain, st: Settings, history: History,
                 parent: QWidget | None = None):
        self.max_clips = POWERFUL_CLIPS if st.vertical_powerful \
            else STANDARD_CLIPS
        # One crop for every clip, in fractions of the frame. 16:9 is
        # assumed until the source has been measured.
        self.src_aspect = 16 / 9
        self.crop_rect = C.fit_rect(self.src_aspect, 9 / 16)
        self._size_workers: list[SizeWorker] = []
        super().__init__(tools, st, history, parent)

        self.body_lay.insertWidget(1, self._build_hero())   # under the mode bar
        self.body_lay.insertWidget(self.body_lay.count() - 1,
                                   self._build_requirements_card())
        self.preview_lay.insertWidget(1, self._build_crop_bar())
        self.snap_btn.hide()                # re-rendering cuts exactly
        self.copy_note.setText(
            "Cropped and re-rendered on this computer (H.264 .mp4).")
        self.prev_note.setText(self._preview_hint())
        self.screen.setToolTip(
            "Drag the crop to move it · drag a corner or edge to resize · "
            "wheel to zoom · double-click to reset")
        self.screen.crop_changed.connect(self._on_crop_dragged)
        self.screen.reset_requested.connect(self._reset_crop)
        self._apply_power()
        self._sync_crop()

    # ------------------------------------------------------------- build
    def _build_hero(self) -> QWidget:
        card = Card()
        card.setObjectName("Hero")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 14, 18, 15)
        v.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel("Vertical clips")
        title.setObjectName("HeroTitle")
        top.addWidget(title)
        badge = QLabel("SHORTS · REELS · TIKTOK")
        badge.setObjectName("Badge")
        top.addWidget(badge, 0, Qt.AlignVCenter)
        top.addStretch(1)
        self.power_seg = SegmentedControl([("standard", "Standard PC"),
                                           ("powerful", "Powerful PC")])
        self.power_seg.set_value("powerful" if self.st.vertical_powerful
                                 else "standard")
        self.power_seg.setToolTip(
            "How much this PC is asked to do at once")
        self.power_seg.changed.connect(self._on_power)
        top.addWidget(self.power_seg)
        v.addLayout(top)

        intro = faint(
            "9:16 is set up already: load a video or paste a link, pick your "
            "clips, press Create. To reframe, drag the crop on the preview.")
        intro.setWordWrap(True)
        v.addWidget(intro)

        warn = QLabel(
            "⚠  Vertical clips are re-rendered on this device. That makes "
            "the processor work much harder than a normal clip and takes "
            "longer — a lot longer on an older or low-end PC.")
        warn.setObjectName("HeroWarn")
        warn.setWordWrap(True)
        v.addWidget(warn)

        row = QHBoxLayout()
        req = QPushButton("Check minimum requirements")
        req.setObjectName("Ghost")
        req.setCursor(Qt.PointingHandCursor)
        req.clicked.connect(self._show_requirements)
        row.addWidget(req)
        row.addSpacing(6)
        self.power_lab = faint("")
        row.addWidget(self.power_lab, 1)
        v.addLayout(row)
        return card

    def _build_crop_bar(self) -> QWidget:
        """Editor toolbar above the preview: shape, zoom, reset."""
        bar = QWidget()
        g = QHBoxLayout(bar)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        self.aspect_seg = SegmentedControl([(k, k) for k, _ in C.ASPECTS])
        self.aspect_seg.setToolTip(
            "Shape of the crop. Free lets you drag any size.")
        self.aspect_seg.changed.connect(self._on_aspect)
        g.addWidget(self.aspect_seg)
        g.addWidget(faint("Zoom"))
        self.crop_zoom = QSlider(Qt.Horizontal)
        self.crop_zoom.setRange(100, 400)
        self.crop_zoom.setMinimumWidth(120)
        self.crop_zoom.valueChanged.connect(self._on_zoom)
        g.addWidget(self.crop_zoom, 1)
        self.crop_zoom_lab = faint("100%")
        self.crop_zoom_lab.setMinimumWidth(38)
        g.addWidget(self.crop_zoom_lab)
        fit = QPushButton("Reset")
        fit.setObjectName("Ghost")
        fit.setCursor(Qt.PointingHandCursor)
        fit.setToolTip("Largest crop of this shape, centred")
        fit.clicked.connect(self._reset_crop)
        g.addWidget(fit)
        return bar

    def _build_requirements_card(self) -> QWidget:
        self.req_card = Card()
        v = QVBoxLayout(self.req_card)
        v.setContentsMargins(16, 13, 16, 14)
        v.setSpacing(6)
        v.addWidget(section_label("Vertical clips — minimum requirements"))
        text = QLabel(
            "Normal clips are a lossless copy and run on anything. Vertical "
            "clips are re-rendered on this computer, so they need more:"
            "<ul style='margin-left:-18px'>"
            "<li><b>Processor:</b> any 64-bit dual-core (Intel Core i3, AMD "
            "Ryzen 3 or better). Slower chips work, they just take longer."
            "</li>"
            "<li><b>Memory:</b> 4 GB RAM; 8 GB for 4K sources.</li>"
            "<li><b>Disk:</b> about 15–30 MB free per 30 seconds of vertical "
            "clip.</li>"
            "<li><b>Laptops:</b> plug in — rendering drains a battery fast."
            "</li></ul>"
            f"<b>Standard PC</b> (the default) allows {STANDARD_CLIPS} clips "
            "per batch and renders one at a time. <b>Powerful PC</b> — "
            "6 cores or more and 16 GB — allows "
            f"{POWERFUL_CLIPS} and renders two at once.<br><br>"
            "<b>On a slow PC:</b> keep Standard PC, use a 1080p or smaller "
            "source (4K VP9/AV1 is the heavy part to decode) and keep clips "
            "short. Rendering runs at low priority, so the app and your "
            "other programs stay responsive while it works.")
        text.setTextFormat(Qt.RichText)
        text.setWordWrap(True)
        v.addWidget(text)
        return self.req_card

    def _show_requirements(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    @staticmethod
    def _preview_hint() -> str:
        return ("Preview is a throwaway low-res render. Drag the crop to move "
                "it, drag a corner or edge to resize, wheel to zoom, "
                "double-click to reset.")

    # ------------------------------------------------------------- power
    def _on_power(self, key: str) -> None:
        self.st.vertical_powerful = key == "powerful"
        self.st.save()
        self._apply_power()
        self.power_changed.emit()

    def _apply_power(self) -> None:
        powerful = self.st.vertical_powerful
        self.max_clips = POWERFUL_CLIPS if powerful else STANDARD_CLIPS
        had = len(self.plan.ranges)
        # Lowering the maximum clamps the spin box, which trims the clips.
        self.count.setMaximum(self.max_clips)
        self.gen_count.setMaximum(self.max_clips)
        self.count.setToolTip(f"Number of clips, up to {self.max_clips}.")
        if had > self.max_clips:
            self._note(f"Standard PC keeps {self.max_clips} clips per batch.")
        self.power_lab.setText(
            f"Up to {POWERFUL_CLIPS} clips per batch, two rendering at once."
            if powerful else
            f"Up to {STANDARD_CLIPS} clips per batch, rendered one at a time.")

    # -------------------------------------------------------------- crop
    def _aspect(self) -> float | None:
        return dict(C.ASPECTS)[self.aspect_seg.value()]

    def _sync_crop(self) -> None:
        """Push the crop to the three frame views and the zoom slider."""
        for view in (self.screen, self.in_thumb, self.out_thumb):
            view.set_crop(self.crop_rect, self._aspect())
        _, _, w, h = self.crop_rect
        zoom = int(round(min(1 / w, 1 / h) * 100))
        self.crop_zoom.blockSignals(True)
        self.crop_zoom.setValue(zoom)
        self.crop_zoom.blockSignals(False)
        self.crop_zoom_lab.setText(f"{zoom}%")

    def _on_crop_dragged(self, r) -> None:
        self.crop_rect = r
        self._sync_crop()

    def _refit(self, zoom: float = 1.0) -> None:
        """Re-shape the crop around its centre, keeping the zoom."""
        x, y, w, h = self.crop_rect
        aspect = self._aspect()
        if aspect is not None:
            self.crop_rect = C.fit_rect(self.src_aspect, aspect, zoom,
                                        x + w / 2, y + h / 2)
        self._sync_crop()

    def _reset_crop(self) -> None:
        aspect = self._aspect()
        self.crop_rect = (C.fit_rect(self.src_aspect, aspect) if aspect
                          else (0.0, 0.0, 1.0, 1.0))
        self._sync_crop()

    def _on_aspect(self, _key: str) -> None:
        self._refit(self.crop_zoom.value() / 100)

    def _on_zoom(self, value: int) -> None:
        _, _, w, h = self.crop_rect
        self.crop_rect = self.screen.scaled(self.crop_rect,
                                            min(1 / w, 1 / h) * 100 / value)
        self._sync_crop()

    # ------------------------------------------------------ source shape
    def _measure(self, source: str) -> None:
        self._set_shape(16 / 9, None)
        self._size_workers = [w for w in self._size_workers if w.isRunning()]
        worker = SizeWorker(self.tools, source)
        worker.done.connect(self._on_size)
        self._size_workers.append(worker)      # a running QThread must live
        worker.start()

    def _on_size(self, source: str, size) -> None:
        if source == self.preview_source and size and size[1]:
            self._set_shape(size[0] / size[1], size[0] / size[1])

    def _set_shape(self, aspect: float, known: float | None) -> None:
        for view in (self.screen, self.in_thumb, self.out_thumb):
            view.set_content_aspect(known)
        if abs(aspect - self.src_aspect) > 0.001:
            self.src_aspect = aspect
            self._refit(self.crop_zoom.value() / 100)

    def adopt(self, other: ClipsPage) -> None:
        super().adopt(other)
        if self.preview_source:
            self._measure(self.preview_source)

    def load_local(self, path: str, title: str) -> None:
        super().load_local(path, title)
        self._measure(path)

    def load_remote(self, info) -> None:
        super().load_remote(info)
        self._set_shape(16 / 9, None)       # not the last video's shape

    def _on_stream_url(self, url: str) -> None:
        super()._on_stream_url(url)
        self.prev_note.setText(self._preview_hint())
        self._measure(url)

    # ------------------------------------------------------------ create
    def _entry_extras(self) -> dict:
        x, y, w, h = self.crop_rect
        return dict(vertical=True, crop_x=x, crop_y=y, crop_w=w, crop_h=h,
                    crop_aspect=self._aspect() or 0.0)
