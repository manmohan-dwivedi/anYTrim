"""Turning a history Entry into actual work.

This is the single execution path shared by the GUI queue and the CLI. Both
hand an :class:`~anytrim.core.history.Entry` to :func:`run_entry` and get a
:class:`~anytrim.core.downloader.DownloadResult` back; neither needs to know
whether that meant yt-dlp or a local ffmpeg cut.

Nothing here imports Qt, so automation can drive the whole pipeline with no
display attached.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

from .clips import (
    clip_filename, clip_folder, crop_pixels, fit_rect, out_dims,
    probe_duration, probe_size, vertical_args,
)
from .device import PROFILES, hardware_encoder
from .downloader import (
    DownloadRequest, DownloadResult, Progress, run_download, run_ffmpeg,
    run_local_clip,
)
from .history import Entry
from .settings import Settings
from .tools import Toolchain

ProgressHook = Callable[[Progress], None]


# --------------------------------------------------------------------------
# Where a clip's file goes
# --------------------------------------------------------------------------

def clip_paths(entry: Entry) -> tuple[Path, str]:
    """``(folder, filename stem)`` for a clip.

    Every clip cut from one video shares a ``<short title> clips`` folder,
    so a session's output stays grouped instead of scattering across the
    download directory.
    """
    title = entry.clip_of or entry.title
    folder = clip_folder(entry.out_dir, title)
    stem = clip_filename(title, entry.clip_index or 1,
                         entry.clip_start, entry.clip_end)
    return folder, stem


def clip_output_path(entry: Entry) -> Path:
    """Full path for a *local* clip.

    The source container is reused deliberately: a stream copy back into the
    same container is always valid, whereas forcing ``.mp4`` can reject Opus
    audio that the source carried happily.
    """
    folder, stem = clip_paths(entry)
    suffix = Path(entry.source_path).suffix or ".mkv"
    return folder / f"{stem}{suffix}"


# --------------------------------------------------------------------------
# Entry -> yt-dlp request
# --------------------------------------------------------------------------

def request_for(entry: Entry) -> DownloadRequest:
    """Build the yt-dlp request for a download or a remote clip."""
    req = DownloadRequest(
        url=entry.url,
        selector=entry.selector,
        mode=entry.mode,
        title_hint=entry.title,
        sort=entry.sort,
        speed_mbps=entry.speed_mbps,
        container=entry.container,
        audio_format=entry.audio_format,
        out_dir=entry.out_dir,
        name_suffix=(f" [{entry.audio_lang}]" if entry.audio_lang else "")
        + entry.name_suffix,
    )
    if entry.kind == "clip_remote":
        folder, stem = clip_paths(entry)
        folder.mkdir(parents=True, exist_ok=True)
        req.section = (entry.clip_start, entry.clip_end)
        # The stem is literal text inside a yt-dlp output template, so a '%'
        # in the video title would be read as a field placeholder and break
        # the download. '%%' is how you write one literal percent.
        literal = str(folder / stem).replace("%", "%%")
        req.out_template = f"{literal}.%(ext)s"
    return req


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------

def run_entry(
    tools: Toolchain,
    settings: Settings,
    entry: Entry,
    on_progress: ProgressHook | None = None,
    stop_event: threading.Event | None = None,
) -> DownloadResult:
    """Execute one entry, whatever kind it is. Blocking.

    * ``clip_local``  -> ffmpeg stream copy out of a file already on disk
    * ``clip_remote`` -> yt-dlp ``--download-sections`` for just that range
    * anything else   -> an ordinary yt-dlp download

    A clip with ``vertical`` set is cropped and re-encoded instead.
    """
    if entry.is_clip and entry.vertical:
        return run_vertical(tools, settings, entry, on_progress, stop_event)

    if entry.kind == "clip_local":
        out = clip_output_path(entry)
        actual = (entry.clip_actual_start
                  if entry.clip_actual_start >= 0 else None)
        return run_local_clip(
            tools, entry.source_path, str(out),
            entry.clip_start, entry.clip_end,
            actual_start=actual,
            on_progress=on_progress, stop_event=stop_event,
        )

    return run_download(
        tools, settings, request_for(entry),
        on_progress=on_progress, stop_event=stop_event,
    )


def vertical_output_path(entry: Entry) -> Path:
    folder, stem = clip_paths(entry)
    return folder / f"{stem} custom.mp4"


def run_vertical(
    tools: Toolchain,
    settings: Settings,
    entry: Entry,
    on_progress: ProgressHook | None = None,
    stop_event: threading.Event | None = None,
) -> DownloadResult:
    """Crop and resize one custom clip (9:16 or any shape), re-encoded.

    A local source is read directly. A URL is first fetched losslessly, as
    an ordinary remote clip would be, into a temporary file next to the
    output; that file is deleted once the custom clip is written.
    """
    if not tools.ffmpeg:
        return DownloadResult(False, -1, "", "ffmpeg was not found.")
    out = vertical_output_path(entry)
    out.parent.mkdir(parents=True, exist_ok=True)
    length = entry.clip_length
    temp: Path | None = None

    if entry.kind == "clip_local":
        source, begin = entry.source_path, entry.clip_start
        if not Path(source).is_file():
            return DownloadResult(False, -1, "", f"Source file is gone: {source}")
    else:
        req = request_for(entry)
        req.out_template = req.out_template.replace(".%(ext)s",
                                                    " source.%(ext)s")
        got = run_download(tools, settings, req, on_progress=on_progress,
                           stop_event=stop_event)
        if not got.ok or not Path(got.filepath).is_file():
            return got if not got.ok else DownloadResult(
                False, got.returncode, "", "The downloaded range was not found.")
        temp = Path(got.filepath)
        source = str(temp)
        # The fetched range starts at the keyframe before the IN point, and
        # its end is exact, so whatever is longer than asked is lead-in.
        fetched = probe_duration(tools, source) or length
        begin = max(0.0, fetched - length)

    try:
        size = probe_size(tools, source)
        if size is None:
            return DownloadResult(False, -1, "",
                                  "Could not read the video's frame size.")
        x, y, w, h = entry.crop_x, entry.crop_y, entry.crop_w, entry.crop_h
        if entry.crop_aspect > 0:
            # The page may not have measured the source yet (a link, a
            # fresh mode flip), so re-fit the shape to the real frame here,
            # keeping the crop's centre and zoom.
            x, y, w, h = fit_rect(size[0] / size[1], entry.crop_aspect,
                                  min(1 / w, 1 / h), x + w / 2, y + h / 2)
        box = crop_pixels(*size, (x, y, w, h))
        dims = out_dims(box[2], box[3], entry.out_short,
                        entry.crop_aspect or None)
        prof = PROFILES.get(entry.render_mode, PROFILES["low"])
        threads = max(1, (os.cpu_count() or 2) // 2) if prof.half_threads else 0
        encoder = hardware_encoder(tools)
        while True:
            cmd = vertical_args(tools, source, str(out), begin, length, box,
                                dims, entry.fps_cap, encoder,
                                prof.x264_preset, threads)
            res = run_ffmpeg(cmd, str(out), length, on_progress, stop_event,
                             low_priority=True)
            # A graphics driver can refuse mid-way (busy, asleep, updated):
            # the processor encoder always works, so fall back to it.
            if res.ok or res.cancelled or encoder == "libx264":
                return res
            encoder = "libx264"
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
