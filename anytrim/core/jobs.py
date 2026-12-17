"""Turning a history Entry into actual work.

This is the single execution path shared by the GUI queue and the CLI. Both
hand an :class:`~anytrim.core.history.Entry` to :func:`run_entry` and get a
:class:`~anytrim.core.downloader.DownloadResult` back; neither needs to know
whether that meant yt-dlp or a local ffmpeg cut.

Nothing here imports Qt, so automation can drive the whole pipeline with no
display attached.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from .clips import clip_filename, clip_folder
from .downloader import (
    DownloadRequest, DownloadResult, Progress, run_download, run_local_clip,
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
    """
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
