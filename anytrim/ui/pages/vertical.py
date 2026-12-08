"""The Custom clips page: the Clips page plus a per-clip editor.

(It was "Vertical" in the 1.1.0 alpha; the code and saved history still use
that name: ``vertical=True`` on an Entry means a custom clip.)

Everything about picking clips — sources, links, the timeline, the table,
the preview transport — is the Clips page, inherited unchanged. This page
adds what a light video editor has: each clip carries its own shape, crop
and output resolution, edited on the preview, with a Result view showing
exactly what the clip will contain. Every clip is re-rendered as H.264 .mp4
(see run_vertical in core/jobs.py) instead of copied losslessly.

Re-rendering is real work, so the page sizes itself to the PC (see
core/device.py): it detects the processor, memory and graphics encoder in
the background and recommends Low-end or High-end limits — or says plainly
that custom clips are not recommended here.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ...core import clips as C
from ...core import device as D
from ...core.clips import ClipRange
from ...core.formats import FormatChoice
from ...core.history import History
from ...core.settings import Settings
from ...core.tools import Toolchain
from ..widgets import Card, SegmentedControl, faint, section_label
from .clips import COL_REAL, ClipsPage


class SizeWorker(QThread):
    """The source's real frame size, for placing the crop on the preview."""

    done = Signal(str, object)              # source, (w, h) or None

    def __init__(self, tools: Toolchain, source: str):
        super().__init__()
        self.tools, self.source = tools, source

    def run(self) -> None:
        self.done.emit(self.source, C.probe_size(self.tools, self.source))


class DeviceWorker(QThread):
    """Cores, memory and a working hardware encoder, off the UI thread."""

    done = Signal(object)

    def __init__(self, tools: Toolchain):
        super().__init__()
        self.tools = tools

    def run(self) -> None:
        self.done.emit(D.detect(self.tools))


class VerticalPage(ClipsPage):
    vertical = True
    power_changed = Signal()

    def __init__(self, tools: Toolchain, st: Settings, history: History,
                 parent: QWidget | None = None):
        self.device: D.Device | None = D.cached()
        self.profile = D.profile_for(st.custom_mode, self.device)
        self.max_clips = self.profile.max_clips
        # The source's shape; 16:9 is assumed until it has been measured.
        self.src_aspect = 16 / 9
        self.src_size: tuple[int, int] | None = None
        self._size_workers: list[SizeWorker] = []
        super().__init__(tools, st, history, parent)

        self.body_lay.insertWidget(1, self._build_hero())   # under the mode bar
        self.body_lay.insertWidget(self.body_lay.count() - 1,
                                   self._build_requirements_card())
        self.preview_lay.insertWidget(1, self._build_editor_bar())
        self.snap_btn.hide()                # re-rendering cuts exactly
        self.table.setHorizontalHeaderItem(COL_REAL, QTableWidgetItem("Output"))
        # A link's source is picked for the device, not by hand.
        for w in (self.qual, self.codec):
            w.hide()
        self.src_pick = faint("")
        self.remote_row.layout().insertWidget(1, self.src_pick)
        self.copy_note.setText(
            "Each clip cropped, resized and re-rendered on this PC "
            "(H.264 .mp4).")
        self.prev_note.setText(self._preview_hint())
        self.screen.setToolTip(
            "Drag the crop to move it · drag a corner or edge to resize · "
            "wheel to zoom · double-click to reset")
        self.screen.crop_changed.connect(self._on_crop_dragged)
        self.screen.reset_requested.connect(self._reset_crop)
        self._apply_profile()
        self._sync_crop()

        self._dev_worker: DeviceWorker | None = None
        if self.device is None:
            self._dev_worker = DeviceWorker(tools)
            self._dev_worker.done.connect(self._on_device)
            self._dev_worker.start()

    # ------------------------------------------------------------- build
    def _build_hero(self) -> QWidget:
        card = Card()
        card.setObjectName("Hero")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 14, 18, 15)
        v.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel("Custom clips")
        title.setObjectName("HeroTitle")
        top.addWidget(title)
        badge = QLabel("ANY SHAPE · ANY SIZE · PER CLIP")
        badge.setObjectName("Badge")
        top.addWidget(badge, 0, Qt.AlignVCenter)
        top.addStretch(1)
        v.addLayout(top)

        intro = faint(
            "Select a clip, then set its shape, crop and resolution on the "
            "preview — every clip can be different. New clips copy the "
            "selected one; Apply to all copies it everywhere.")
        intro.setWordWrap(True)
        v.addWidget(intro)

        # Under the title, not beside it, so the hero fits a narrow window.
        dev = QHBoxLayout()
        dev.setSpacing(12)
        self.device_lab = faint("Checking what this PC can do…")
        self.device_lab.setWordWrap(True)
        dev.addWidget(self.device_lab, 1)
        self.power_seg = SegmentedControl([("auto", "Auto"),
                                           ("low", "Low-end PC"),
                                           ("high", "High-end PC")])
        self.power_seg.setToolTip(
            "How much this PC is asked to do. Auto follows what anYTrim "
            "measured on this PC.")
        self.power_seg.changed.connect(self._on_power)
        dev.addWidget(self.power_seg)
        v.addLayout(dev)

        self.hero_warn = QLabel(
            "⚠  Custom clips are re-rendered on this device. That makes the "
            "processor (or graphics chip) work much harder than a lossless "
            "clip and takes longer — a lot longer on a low-end PC.")
        self.hero_warn.setObjectName("HeroWarn")
        self.hero_warn.setWordWrap(True)
        v.addWidget(self.hero_warn)

        row = QHBoxLayout()
        req = QPushButton("Check minimum requirements")
        req.setObjectName("Ghost")
        req.setCursor(Qt.PointingHandCursor)
        req.clicked.connect(self._show_requirements)
        row.addWidget(req)
        row.addSpacing(6)
        self.power_lab = faint("")
        self.power_lab.setWordWrap(True)
        row.addWidget(self.power_lab, 1)
        v.addLayout(row)
        return card

    def _build_editor_bar(self) -> QWidget:
        """The selected clip's settings, above the preview: what it is on
        the first row, how it is framed on the second."""
        bar = QWidget()
        rows = QVBoxLayout(bar)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)

        g = QHBoxLayout()
        g.setSpacing(10)
        self.clip_lab = section_label("Clip 1")
        self.clip_lab.setMinimumWidth(52)
        g.addWidget(self.clip_lab)
        self.aspect_seg = SegmentedControl([(k, k) for k, _ in C.ASPECTS])
        self.aspect_seg.setToolTip(
            "This clip's shape. Original keeps the source's shape; Free lets "
            "you drag any size.")
        self.aspect_seg.changed.connect(self._on_aspect)
        g.addWidget(self.aspect_seg)
        g.addWidget(faint("Resolution"))
        self.res_combo = QComboBox()
        self.res_combo.setToolTip("This clip's output resolution")
        self.res_combo.currentIndexChanged.connect(self._on_res)
        g.addWidget(self.res_combo)
        g.addStretch(1)
        rows.addLayout(g)

        g = QHBoxLayout()
        g.setSpacing(10)
        g.addWidget(faint("Zoom"))
        self.crop_zoom = QSlider(Qt.Horizontal)
        self.crop_zoom.setRange(100, 400)
        self.crop_zoom.setMinimumWidth(90)
        self.crop_zoom.valueChanged.connect(self._on_zoom)
        g.addWidget(self.crop_zoom, 1)
        self.crop_zoom_lab = faint("100%")
        self.crop_zoom_lab.setMinimumWidth(38)
        g.addWidget(self.crop_zoom_lab)
        self.view_seg = SegmentedControl([("frame", "Frame"),
                                          ("result", "Result")])
        self.view_seg.setToolTip(
            "Frame: the whole picture with the crop on it. Result: only what "
            "the finished clip will contain.")
        self.view_seg.changed.connect(
            lambda k: self.screen.set_result(k == "result"))
        g.addWidget(self.view_seg)
        fit = QPushButton("Reset")
        fit.setObjectName("Ghost")
        fit.setCursor(Qt.PointingHandCursor)
        fit.setToolTip("Largest crop of this shape, centred")
        fit.clicked.connect(self._reset_crop)
        g.addWidget(fit)
        self.all_btn = QPushButton("Apply to all")
        self.all_btn.setObjectName("Ghost")
        self.all_btn.setCursor(Qt.PointingHandCursor)
        self.all_btn.setToolTip(
            "Give every clip this clip's shape, crop and resolution")
        self.all_btn.clicked.connect(self._apply_all)
        g.addWidget(self.all_btn)
        rows.addLayout(g)
        return bar

    def _build_requirements_card(self) -> QWidget:
        self.req_card = Card()
        v = QVBoxLayout(self.req_card)
        v.setContentsMargins(16, 13, 16, 14)
        v.setSpacing(6)
        v.addWidget(section_label("Custom clips — minimum requirements"))
        low, high = D.PROFILES["low"], D.PROFILES["high"]
        text = QLabel(
            "Lossless clips are a straight copy and run on anything. Custom "
            "clips are re-rendered on this computer, so they need more:"
            "<ul style='margin-left:-18px'>"
            "<li><b>Minimum:</b> a 64-bit dual-core processor and 4 GB of "
            "memory. Below that anYTrim says custom clips are not "
            "recommended, and keeps batches tiny.</li>"
            "<li><b>Graphics encoder:</b> NVIDIA, Intel Quick Sync or AMD. "
            "When there is one, anYTrim renders on it and the processor "
            "stays almost idle.</li>"
            "<li><b>Disk:</b> about 15–30 MB free per 30 seconds of custom "
            "clip.</li>"
            "<li><b>Laptops:</b> plug in — rendering drains a battery fast."
            "</li></ul>"
            f"<b>Low-end PC</b>: up to {low.max_clips} clips per batch, "
            f"{low.short_side}p by default (up to {low.max_short}p), "
            f"{low.fps_cap} fps, one render at a time, half the cores left "
            f"free. Links are fetched at up to {low.src_height}p H.264."
            f"<br><b>High-end PC</b> (8 cores and 16 GB, or a graphics "
            f"encoder with 4 cores and 8 GB): up to {high.max_clips} clips, "
            f"{high.short_side}p by default (up to {high.max_short}p), the "
            f"source frame rate, two renders at once. Links are fetched at up "
            f"to {high.src_height}p.<br><br>"
            "Rendering runs at low priority, so the app and your other "
            "programs stay responsive while it works.")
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
                "double-click to reset · Space plays, I / O set IN / OUT at "
                "the playhead.")

    # ------------------------------------------------------- device fit
    def _on_device(self, dev: D.Device) -> None:
        self.device = dev
        self._apply_profile()
        self.power_changed.emit()            # the queue may run more at once

    def _on_power(self, key: str) -> None:
        self.st.custom_mode = key
        self.st.save()
        self._apply_profile()
        self.power_changed.emit()

    def _apply_profile(self) -> None:
        self.profile = prof = D.profile_for(self.st.custom_mode, self.device)
        self.power_seg.set_value(self.st.custom_mode
                                 if self.st.custom_mode in ("low", "high")
                                 else "auto")
        self.max_clips = prof.max_clips
        had = len(self.plan.ranges)
        # Lowering the maximum clamps the spin box, which trims the clips.
        self.count.setMaximum(self.max_clips)
        self.gen_count.setMaximum(self.max_clips)
        self.count.setToolTip(f"Number of clips, up to {self.max_clips}.")
        if had > self.max_clips:
            self._note(f"{prof.label} keeps {self.max_clips} clips per batch.")

        rec = D.recommend(self.device) if self.device else None
        if self.device is None:
            self.device_lab.setText("Checking what this PC can do…")
        else:
            pick = D.PROFILES[rec].label
            self.device_lab.setText(
                f"This PC: {self.device.summary()}  →  "
                + ("custom clips are not recommended here — lossless clips "
                   "work fine" if rec == "none" else f"{pick} recommended"))
        self.hero_warn.setText(
            "⚠  This PC is below the minimum for custom clips (2 cores, 4 GB). "
            "They will be slow and batches are kept tiny — lossless clips are "
            "the better choice here." if rec == "none" and
            self.st.custom_mode == "auto" else
            "⚠  Custom clips are re-rendered on this device. That makes the "
            "processor (or graphics chip) work much harder than a lossless "
            "clip and takes longer — a lot longer on a low-end PC.")
        fps = f"{prof.fps_cap} fps" if prof.fps_cap else "source frame rate"
        self.power_lab.setText(
            f"{prof.label}: up to {prof.max_clips} clips per batch, "
            f"{prof.short_side}p, {fps}, "
            + ("two rendering at once." if prof.renders > 1
               else "rendered one at a time."))
        self.src_pick.setText(
            f"Fetched at up to {prof.src_height}p"
            + (", H.264 (light to decode)" if prof.key != "high" else "")
            + f" — picked for {prof.label}.")

        self.res_combo.blockSignals(True)
        self.res_combo.clear()
        for short in C.RESOLUTIONS:
            if short <= prof.max_short:
                self.res_combo.addItem(f"{short}p", short)
        self.res_combo.blockSignals(False)
        self._sync_crop()
        self._fill_table()

    # ------------------------------------------------------- clip state
    def _aspect_of(self, r: ClipRange) -> float | None:
        """The pixel width/height *r* is locked to; None when free."""
        value = dict(C.ASPECTS).get(r.aspect, 9 / 16)
        return self.src_aspect if value == 0.0 else value

    def _crop_of(self, r: ClipRange) -> C.Rect:
        if r.crop is not None:
            return r.crop
        aspect = self._aspect_of(r)
        return C.fit_rect(self.src_aspect, aspect) if aspect else \
            (0.0, 0.0, 1.0, 1.0)

    def _res_of(self, r: ClipRange) -> int:
        return min(r.res or self.profile.short_side, self.profile.max_short)

    def _dims_of(self, r: ClipRange) -> tuple[int, int]:
        sw, sh = self.src_size or (round(1080 * self.src_aspect), 1080)
        box = C.crop_pixels(sw, sh, self._crop_of(r))
        locked = dict(C.ASPECTS).get(r.aspect)
        return C.out_dims(box[2], box[3], self._res_of(r), locked or None)

    def _real_text(self, r: ClipRange) -> str:
        w, h = self._dims_of(r)
        text = f"{r.aspect}  ·  {w}×{h}  ·  exact cut"
        if self.src_size:
            box = C.crop_pixels(*self.src_size, self._crop_of(r))
            if min(box[2], box[3]) * 1.1 < min(w, h):
                # More pixels than the crop holds: softer, and slower to render.
                text += f"  ·  upscaled from {min(box[2], box[3])}p"
        return text

    def _current_changed(self) -> None:
        self._sync_crop()

    def _sync_crop(self) -> None:
        """Show the selected clip's settings on the bar and the frames."""
        if not hasattr(self, "res_combo"):
            return              # the base page selects a row while building
        r = self._current_range()
        for w in (self.aspect_seg, self.crop_zoom, self.res_combo,
                  self.all_btn):
            w.setEnabled(r is not None)
        if r is None:
            for view in (self.screen, self.in_thumb, self.out_thumb):
                view.set_crop(None)
            return
        crop = self._crop_of(r)
        for view in (self.screen, self.in_thumb, self.out_thumb):
            view.set_crop(crop, self._aspect_of(r))
        self.clip_lab.setText(f"Clip {self.timeline.current + 1}"
                              if self.timeline.current >= 0 else "Clip 1")
        self.aspect_seg.set_value(r.aspect)
        _, _, w, h = crop
        zoom = int(round(min(1 / w, 1 / h) * 100))
        self.crop_zoom.blockSignals(True)
        self.crop_zoom.setValue(zoom)
        self.crop_zoom.blockSignals(False)
        self.crop_zoom_lab.setText(f"{zoom}%")
        self.res_combo.blockSignals(True)
        i = self.res_combo.findData(self._res_of(r))
        self.res_combo.setCurrentIndex(i if i >= 0 else
                                       self.res_combo.count() - 1)
        self.res_combo.blockSignals(False)

    def _changed(self, r: ClipRange) -> None:
        """One clip's settings moved: redraw it, and only its table row."""
        self._sync_crop()
        i = self.plan.ranges.index(r) if r in self.plan.ranges else -1
        if 0 <= i < self.table.rowCount():
            self.table.blockSignals(True)
            self._fill_row(i, r)
            self.table.blockSignals(False)

    def _on_crop_dragged(self, rect) -> None:
        r = self._current_range()
        if r is not None:
            r.crop = rect
            self._changed(r)

    def _on_aspect(self, key: str) -> None:
        r = self._current_range()
        if r is None or key == r.aspect:
            return
        x, y, w, h = self._crop_of(r)
        zoom = min(1 / w, 1 / h)
        r.aspect = key
        aspect = self._aspect_of(r)
        if dict(C.ASPECTS).get(key) == 0.0:
            r.crop = None                    # Original: the whole frame
        elif aspect is not None:
            r.crop = C.fit_rect(self.src_aspect, aspect, zoom,
                                x + w / 2, y + h / 2)
        self._changed(r)

    def _on_zoom(self, value: int) -> None:
        r = self._current_range()
        if r is None:
            return
        crop = self._crop_of(r)
        _, _, w, h = crop
        r.crop = self.screen.scaled(crop, min(1 / w, 1 / h) * 100 / value)
        self._changed(r)

    def _on_res(self, _index: int) -> None:
        r = self._current_range()
        if r is not None and self.res_combo.currentData():
            r.res = int(self.res_combo.currentData())
            self._changed(r)

    def _reset_crop(self) -> None:
        r = self._current_range()
        if r is not None:
            r.crop = None
            self._changed(r)

    def _apply_all(self) -> None:
        r = self._current_range()
        if r is None:
            return
        for other in self.plan.ranges:
            other.aspect, other.crop, other.res = r.aspect, r.crop, r.res
        self._fill_table()
        n = len(self.plan.ranges)
        self._note(f"Clip {self.timeline.current + 1}'s settings applied to "
                   f"all {n} clips.")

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
            self.src_size = size
            self._set_shape(size[0] / size[1], size[0] / size[1])

    def _set_shape(self, aspect: float, known: float | None) -> None:
        if known is None:
            self.src_size = None
        for view in (self.screen, self.in_thumb, self.out_thumb):
            view.set_content_aspect(known)
        if abs(aspect - self.src_aspect) > 0.001:
            self.src_aspect = aspect
            # Every locked crop keeps its centre and zoom in the new shape.
            for r in self.plan.ranges:
                locked = self._aspect_of(r)
                if r.crop is not None and locked is not None and \
                        dict(C.ASPECTS).get(r.aspect) != 0.0:
                    x, y, w, h = r.crop
                    r.crop = C.fit_rect(aspect, locked, min(1 / w, 1 / h),
                                        x + w / 2, y + h / 2)
        self._sync_crop()
        self._fill_table()

    def adopt(self, other: ClipsPage) -> None:
        super().adopt(other)
        self._sync_crop()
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
    def _entry_extras(self, r: ClipRange) -> dict:
        x, y, w, h = self._crop_of(r)
        locked = dict(C.ASPECTS).get(r.aspect)
        prof, res = self.profile, self._res_of(r)
        extras = dict(
            vertical=True, crop_x=x, crop_y=y, crop_w=w, crop_h=h,
            # Original and Free keep the rectangle as drawn; a locked shape
            # is re-fitted to the real frame when it renders.
            crop_aspect=locked or 0.0, shape=r.aspect, out_short=res,
            fps_cap=prof.fps_cap, render_mode=prof.key,
            spec_label=(f"Custom {r.aspect} {res}p  ·  {r.label}  ·  "
                        f"{C.format_timestamp(r.length)}"))
        if not self.plan.is_local:
            # The source is re-encoded anyway, so fetch only what the clip
            # needs, in a codec this PC decodes easily: 4K60 AV1 was a
            # gigabyte per five minutes and minutes of decoding per clip.
            choice = FormatChoice(mode="both", kind="preset",
                                  quality=str(prof.src_height),
                                  codec="vp9" if prof.key == "high" else "h264")
            extras.update(quality=choice.quality, codec=choice.codec,
                          selector=choice.selector(), sort=choice.sort())
        return extras
