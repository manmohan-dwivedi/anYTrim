"""Command-line interface — the automation surface for anYTrim.

Everything the GUI does to a video is reachable from here, with no display
attached, which is what lets Claude (or any script, or CI) drive it:

    python -m anytrim info
    python -m anytrim formats "<url>" --json
    python -m anytrim download "<url>" --quality 1080 --codec h264
    python -m anytrim clip "<url-or-file>" --range 1:00:00-1:00:30 --range 2:10-2:40
    python -m anytrim history --state missing --json

Output contract, so parsers can rely on it:

* ``--json`` puts a single JSON document on **stdout** and nothing else.
* Progress and human-readable chatter always go to **stderr**.
* Exit code ``0`` success, ``1`` failure, ``2`` bad usage.

Downloads and clips started here are recorded in the same history file the
GUI reads, so the two stay in step.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

from .core import clips as C
from .core.downloader import DownloadResult, Progress
from .core.formats import (
    CODEC_PREFS, QUALITY_PRESETS, FormatChoice, audio_formats, human_size,
    video_formats,
)
from .core.history import Entry, History
from .core.jobs import clip_output_path, clip_paths, run_entry
from .core.probe import ProbeError, looks_like_playlist, probe, probe_playlist
from .core.settings import Settings
from .core.tools import Toolchain, detect

QUALITY_KEYS = [k for k, _, _ in QUALITY_PRESETS]
CODEC_KEYS = [k for k, _ in CODEC_PREFS]


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------

def emit(payload: dict, as_json: bool, lines: list[str] | None = None) -> None:
    """One JSON document on stdout, or human lines — never both."""
    if as_json:
        json.dump(payload, sys.stdout, indent=2, default=str)
        sys.stdout.write("\n")
    elif lines:
        print("\n".join(lines))


def note(*parts) -> None:
    """Human chatter. Always stderr, so stdout stays machine-readable."""
    print(*parts, file=sys.stderr, flush=True)


def fail(message: str, as_json: bool, code: int = 1) -> int:
    if as_json:
        json.dump({"ok": False, "error": message}, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        note(f"error: {message}")
    return code


class ProgressPrinter:
    """Throttled one-line progress on stderr."""

    def __init__(self, label: str, enabled: bool):
        self.label = label
        self.enabled = enabled
        self._last = -1

    def __call__(self, p: Progress) -> None:
        if not self.enabled:
            return
        pct = p.percent
        step = int(pct // 2) if pct is not None else -1
        if step == self._last:
            return
        self._last = step
        shown = f"{pct:5.1f}%" if pct is not None else "  ...."
        size = f" {human_size(p.downloaded)}" if p.downloaded else ""
        speed = f" at {human_size(p.speed)}/s" if p.speed else ""
        note(f"  {self.label} {shown}{size}{speed}")


# --------------------------------------------------------------------------
# Shared setup
# --------------------------------------------------------------------------

def load_context(args) -> tuple[Toolchain, Settings, History]:
    tools = detect()
    st = Settings.load()
    if getattr(args, "out", None):
        st.download_dir = str(Path(args.out).expanduser())
    if getattr(args, "speed", None) is not None:
        st.speed_limit_mbps = float(args.speed)
    return tools, st, History()


def require_tools(tools: Toolchain, as_json: bool, need_ffmpeg: bool = False):
    if not tools.ok:
        return fail("yt-dlp was not found. Install it with: "
                    "winget install yt-dlp.yt-dlp", as_json)
    if need_ffmpeg and not tools.ffmpeg:
        return fail("ffmpeg was not found. Install it with: "
                    "winget install Gyan.FFmpeg", as_json)
    return None


# --------------------------------------------------------------------------
# info
# --------------------------------------------------------------------------

def cmd_info(args) -> int:
    tools, st, hist = load_context(args)
    from .core.history import HISTORY_PATH
    from .core.settings import CONFIG_PATH
    payload = {
        "ok": tools.ok,
        "ytdlp": {"path": tools.ytdlp, "version": tools.version()},
        "ffmpeg": {"path": tools.ffmpeg, "found": bool(tools.ffmpeg)},
        # YouTube sets a JavaScript challenge yt-dlp has to execute, so a
        # missing engine is reported like any other absent tool.
        "jsruntime": {"path": tools.jsruntime, "found": bool(tools.jsruntime)},
        "complete": tools.complete,
        "download_dir": st.download_dir,
        "settings_file": str(CONFIG_PATH),
        "history_file": str(HISTORY_PATH),
        "history_entries": len(hist.entries),
        "quality_presets": QUALITY_KEYS,
        "codec_presets": CODEC_KEYS,
    }
    emit(payload, args.json, [
        f"yt-dlp       {tools.version()}  ({tools.ytdlp})",
        f"ffmpeg       {tools.ffmpeg or 'NOT FOUND'}",
        f"deno         {tools.jsruntime or 'NOT FOUND (YouTube will fail)'}",
        f"downloads    {st.download_dir}",
        f"settings     {CONFIG_PATH}",
        f"history      {HISTORY_PATH}  ({len(hist.entries)} entries)",
    ])
    return 0 if tools.ok else 1


# --------------------------------------------------------------------------
# formats
# --------------------------------------------------------------------------

def cmd_formats(args) -> int:
    tools, st, _ = load_context(args)
    if (bad := require_tools(tools, args.json)) is not None:
        return bad
    try:
        info = probe(tools, args.url, st.cookies_from_browser)
    except ProbeError as exc:
        return fail(str(exc), args.json)

    vids = video_formats(info.formats, include_muxed=False)
    auds = [f for f in audio_formats(info.formats) if not f.is_drc]

    payload = {
        "ok": True,
        "title": info.title,
        "uploader": info.uploader,
        "duration": info.duration,
        "duration_label": info.duration_label,
        "url": info.url,
        "is_live": info.is_live,
        "video": [{
            "id": f.format_id, "resolution": f.resolution, "fps": f.fps,
            "codec": f.vcodec_label, "bitrate_kbps": f.vbr or f.tbr,
            "filesize": f.filesize, "ext": f.ext,
            "hdr": f.is_hdr, "protocol": f.protocol,
        } for f in vids],
        "audio": [{
            "id": f.format_id, "codec": f.acodec_label,
            "bitrate_kbps": f.abr or f.tbr, "sample_rate": f.asr,
            "channels": f.channels, "filesize": f.filesize, "ext": f.ext,
        } for f in auds],
    }
    lines = [f"{info.title}", f"{info.uploader}  ·  {info.duration_label}", "",
             f"{'ID':<8}{'RES':<9}{'FPS':<5}{'CODEC':<8}{'BITRATE':<12}SIZE"]
    for f in vids[:14]:
        lines.append(f"{f.format_id:<8}{f.resolution:<9}{f.fps_label:<5}"
                     f"{f.vcodec_label:<8}{f.video_bitrate_label:<12}"
                     f"{f.size_label}")
    lines += ["", f"{'ID':<8}{'CODEC':<8}{'BITRATE':<12}{'RATE':<10}SIZE"]
    for f in auds:
        lines.append(f"{f.format_id:<8}{f.acodec_label:<8}"
                     f"{f.audio_bitrate_label:<12}{f.samplerate_label:<10}"
                     f"{f.size_label}")
    emit(payload, args.json, lines)
    return 0


# --------------------------------------------------------------------------
# download
# --------------------------------------------------------------------------

def _entry_for_download(args, st: Settings, title: str, url: str) -> Entry:
    choice = FormatChoice(mode=args.mode, kind="preset",
                          quality=args.quality, codec=args.codec)
    return Entry(
        url=url, title=title,
        mode=args.mode, choice_kind="preset",
        quality=args.quality, codec=args.codec,
        selector=choice.selector(), sort=choice.sort(),
        spec_label=choice.describe(),
        container=args.container or st.container,
        audio_format=args.audio_format or st.audio_format,
        speed_mbps=st.speed_limit_mbps,
        out_dir=st.download_dir,
    )


def cmd_download(args) -> int:
    tools, st, hist = load_context(args)
    if (bad := require_tools(tools, args.json)) is not None:
        return bad

    targets: list[tuple[str, str]] = []
    if args.playlist or looks_like_playlist(args.url):
        try:
            entries = probe_playlist(tools, args.url, st.cookies_from_browser,
                                     limit=args.limit)
        except ProbeError as exc:
            return fail(str(exc), args.json)
        targets = [(e.url, e.title) for e in entries][:args.limit]
        note(f"playlist: {len(targets)} video(s)")
    else:
        targets = [(args.url, args.url)]

    if args.dry_run:
        preview = [_entry_for_download(args, st, t, u) for u, t in targets]
        emit({"ok": True, "dry_run": True, "count": len(preview),
              "download_dir": st.download_dir,
              "items": [{"url": e.url, "selector": e.selector,
                         "sort": e.sort, "spec": e.spec_label} for e in preview]},
             args.json,
             [f"would download {len(preview)} item(s) into {st.download_dir}"]
             + [f"  {e.url}\n    -f {e.selector}" for e in preview])
        return 0

    results = []
    failures = 0
    for index, (url, title) in enumerate(targets, start=1):
        entry = _entry_for_download(args, st, title, url)
        hist.add(entry)
        entry.state = "running"
        note(f"[{index}/{len(targets)}] {title[:70]}")
        res: DownloadResult = run_entry(
            tools, st, entry,
            on_progress=ProgressPrinter("", not args.json and not args.quiet))
        entry.state = "completed" if res.ok else "failed"
        entry.filepath = res.filepath
        entry.error = "" if res.ok else res.error
        if res.ok and res.filepath and Path(res.filepath).is_file():
            entry.filesize = Path(res.filepath).stat().st_size
        hist.save()
        failures += 0 if res.ok else 1
        results.append({"url": url, "ok": res.ok, "file": res.filepath,
                        "error": res.error})
        note(("  done: " + res.filepath) if res.ok else ("  failed: " + res.error))

    emit({"ok": failures == 0, "downloaded": len(results) - failures,
          "failed": failures, "results": results}, args.json,
         [f"{len(results) - failures} succeeded, {failures} failed"])
    return 1 if failures else 0


# --------------------------------------------------------------------------
# clip
# --------------------------------------------------------------------------

def parse_range(text: str) -> tuple[float, float]:
    """``1:00:00-1:00:30`` or ``600..630`` -> (start, end) in seconds."""
    raw = text.replace("..", "-")
    if "-" not in raw:
        raise ValueError(f"range needs IN-OUT, got {text!r}")
    left, right = raw.split("-", 1)
    a, b = C.parse_timestamp(left), C.parse_timestamp(right)
    if a is None or b is None:
        raise ValueError(f"could not read times in {text!r}")
    if b <= a:
        raise ValueError(f"OUT must be after IN in {text!r}")
    return a, b


def cmd_clip(args) -> int:
    tools, st, hist = load_context(args)
    source = args.source
    is_local = Path(source).expanduser().is_file()
    if (bad := require_tools(tools, args.json, need_ffmpeg=is_local)) is not None:
        return bad

    try:
        ranges = [parse_range(r) for r in args.range]
    except ValueError as exc:
        return fail(str(exc), args.json, code=2)
    if len(ranges) > 20:
        return fail("at most 20 clips at a time", args.json, code=2)

    # Work out a title: a local file's stem, or the video's real title.
    if is_local:
        source = str(Path(source).expanduser().resolve())
        title = args.title or Path(source).stem
        url = ""
    else:
        try:
            info = probe(tools, source, st.cookies_from_browser)
        except ProbeError as exc:
            return fail(str(exc), args.json)
        title = args.title or info.title
        url = info.url

    folder = C.clip_folder(st.download_dir, title)
    choice = FormatChoice(mode="both", kind="preset",
                          quality=args.quality, codec=args.codec)

    planned = []
    for index, (start, end) in enumerate(ranges, start=1):
        entry = Entry(
            kind="clip_local" if is_local else "clip_remote",
            url=url, source_path=source if is_local else "",
            title=f"{title} — clip {index}", clip_of=title,
            clip_index=index, clip_start=start, clip_end=end,
            out_dir=st.download_dir, duration=end - start,
            spec_label=f"{C.format_timestamp(start)} → {C.format_timestamp(end)}",
            mode="both", choice_kind="preset",
            quality=args.quality, codec=args.codec,
            selector=choice.selector(), sort=choice.sort(),
            container=st.container, speed_mbps=st.speed_limit_mbps,
        )
        planned.append(entry)

    # A lossless cut can only start on a keyframe. Resolve where each cut
    # will really begin so the OUT point still lands where it was asked for.
    if is_local and not args.no_snap:
        note("finding keyframes…")
        for entry in planned:
            kf = C.keyframe_at_or_before(tools, source, entry.clip_start)
            if kf is not None:
                entry.clip_actual_start = kf

    if args.dry_run:
        emit({"ok": True, "dry_run": True, "source": source or url,
              "local": is_local, "folder": str(folder),
              "clips": [{
                  "index": e.clip_index,
                  "start": e.clip_start, "end": e.clip_end,
                  "actual_start": (e.clip_actual_start
                                   if e.clip_actual_start >= 0 else None),
                  "output": str(clip_output_path(e)) if is_local
                            else str(clip_paths(e)[0] / clip_paths(e)[1]),
              } for e in planned]}, args.json,
             [f"would write {len(planned)} clip(s) into {folder}"]
             + [f"  {e.clip_index:02d}  {C.format_timestamp(e.clip_start)}"
                f" → {C.format_timestamp(e.clip_end)}" for e in planned])
        return 0

    folder.mkdir(parents=True, exist_ok=True)
    results, failures = [], 0
    for entry in planned:
        hist.add(entry)
        entry.state = "running"
        note(f"[{entry.clip_index}/{len(planned)}] "
             f"{C.format_timestamp(entry.clip_start)} → "
             f"{C.format_timestamp(entry.clip_end)}")
        res = run_entry(tools, st, entry,
                        on_progress=ProgressPrinter(
                            "", not args.json and not args.quiet))
        entry.state = "completed" if res.ok else "failed"
        entry.filepath = res.filepath
        entry.error = "" if res.ok else res.error
        if res.ok and res.filepath and Path(res.filepath).is_file():
            entry.filesize = Path(res.filepath).stat().st_size
        hist.save()
        failures += 0 if res.ok else 1
        results.append({
            "index": entry.clip_index, "ok": res.ok, "file": res.filepath,
            "start": entry.clip_start, "end": entry.clip_end,
            "actual_start": (entry.clip_actual_start
                             if entry.clip_actual_start >= 0 else None),
            "error": res.error,
        })
        note(("  done: " + res.filepath) if res.ok else ("  failed: " + res.error))

    emit({"ok": failures == 0, "folder": str(folder),
          "created": len(results) - failures, "failed": failures,
          "lossless": True, "clips": results}, args.json,
         [f"{len(results) - failures} clip(s) written to {folder}"])
    return 1 if failures else 0


# --------------------------------------------------------------------------
# keyframes
# --------------------------------------------------------------------------

def cmd_keyframes(args) -> int:
    tools, _, _ = load_context(args)
    if (bad := require_tools(tools, args.json, need_ffmpeg=True)) is not None:
        return bad
    path = str(Path(args.file).expanduser())
    if not Path(path).is_file():
        return fail(f"no such file: {path}", args.json)
    at = C.parse_timestamp(args.at)
    if at is None:
        return fail(f"could not read a time from {args.at!r}", args.json, 2)

    near = C.keyframes_near(tools, path, at)
    snap = C.keyframe_at_or_before(tools, path, at)
    emit({"ok": True, "requested": at, "snapped_to": snap,
          "lead_in": (at - snap) if snap is not None else None,
          "nearby": near}, args.json,
         [f"requested  {C.format_timestamp(at, True)}",
          f"will start {C.format_timestamp(snap, True) if snap else '?'}"
          + (f"  ({at - snap:.3f}s earlier)" if snap else ""),
          "nearby keyframes: " + ", ".join(f"{k:.3f}" for k in near[:10])])
    return 0


# --------------------------------------------------------------------------
# history
# --------------------------------------------------------------------------

def cmd_history(args) -> int:
    hist = History()
    rows = hist.filtered(args.query or "", args.state)
    if args.limit:
        rows = rows[:args.limit]
    emit({"ok": True, "count": len(rows), "counts": hist.counts(),
          "entries": [asdict(e) | {"display_state": e.display_state,
                                   "file_exists": e.file_exists}
                      for e in rows]}, args.json,
         [f"{e.display_state:<13}{(e.title or e.url)[:60]:<62}"
          f"{human_size(e.filesize)}" for e in rows]
         or ["(nothing matches)"])
    return 0


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    # The output flags are accepted both before and after the subcommand,
    # because `anytrim clip ... --json` is how people (and scripts) actually
    # write it. SUPPRESS matters: without it the subparser's own default
    # would overwrite a --json given before the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true",
                        default=argparse.SUPPRESS,
                        help="emit a single JSON document on stdout")
    common.add_argument("--quiet", action="store_true",
                        default=argparse.SUPPRESS,
                        help="suppress progress lines on stderr")

    p = argparse.ArgumentParser(
        prog="anytrim",
        description="anYTrim — download and losslessly clip video from the "
                    "command line. Clips are never re-encoded.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Add --json to any command for machine-readable output on "
               "stdout; progress always goes to stderr.",
    )
    p.add_argument("--json", action="store_true",
                   help="emit a single JSON document on stdout")
    p.add_argument("--quiet", action="store_true",
                   help="suppress progress lines on stderr")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("info", parents=[common], help="show the toolchain and where files live")
    sp.set_defaults(func=cmd_info, out=None, speed=None)

    sp = sub.add_parser("formats", parents=[common], help="list the streams a URL offers")
    sp.add_argument("url")
    sp.set_defaults(func=cmd_formats, out=None, speed=None)

    sp = sub.add_parser("download", parents=[common], help="download a video or a playlist")
    sp.add_argument("url")
    sp.add_argument("--quality", choices=QUALITY_KEYS, default="best",
                    help="resolution ceiling (default: best)")
    sp.add_argument("--codec", choices=CODEC_KEYS, default="any",
                    help="preferred video codec (a preference, not a filter)")
    sp.add_argument("--mode", choices=["both", "video", "audio"], default="both")
    sp.add_argument("--container", choices=["mkv", "mp4", "auto"])
    sp.add_argument("--audio-format",
                    choices=["original", "opus", "m4a", "mp3", "flac", "wav"])
    sp.add_argument("--out", metavar="DIR", help="download folder")
    sp.add_argument("--speed", type=float, metavar="MBPS",
                    help="speed cap in megabits per second (0 = unlimited)")
    sp.add_argument("--playlist", action="store_true",
                    help="treat the URL as a playlist even if it looks single")
    sp.add_argument("--limit", type=int, default=50,
                    help="maximum playlist items (default: 50)")
    sp.add_argument("--dry-run", action="store_true",
                    help="show what would happen and exit")
    sp.set_defaults(func=cmd_download)

    sp = sub.add_parser(
        "clip", parents=[common], help="cut lossless clips from a URL or a local file",
        epilog="Ranges are IN-OUT, e.g. --range 1:00:00-1:00:30. Repeat "
               "--range for more clips; they may overlap.")
    sp.add_argument("source", help="a URL, or a path to a video file")
    sp.add_argument("--range", action="append", required=True, metavar="IN-OUT",
                    help="a clip range; repeat for several (max 20)")
    sp.add_argument("--title", help="override the folder/file naming title")
    sp.add_argument("--quality", choices=QUALITY_KEYS, default="best",
                    help="for URL sources: resolution ceiling")
    sp.add_argument("--codec", choices=CODEC_KEYS, default="any")
    sp.add_argument("--out", metavar="DIR",
                    help="parent folder; clips go in '<title> clips' inside it")
    sp.add_argument("--speed", type=float, metavar="MBPS")
    sp.add_argument("--no-snap", action="store_true",
                    help="skip keyframe lookup for local files (faster, but "
                         "the OUT point may drift)")
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(func=cmd_clip)

    sp = sub.add_parser("keyframes", parents=[common],
                        help="where a lossless cut would really start")
    sp.add_argument("file")
    sp.add_argument("--at", required=True, metavar="TIME",
                    help="the IN point you want, e.g. 1:00:00")
    sp.set_defaults(func=cmd_keyframes, out=None, speed=None)

    sp = sub.add_parser("history", parents=[common], help="list recorded downloads and clips")
    sp.add_argument("--state", default="all",
                    choices=["all", "completed", "missing", "failed",
                             "paused", "cancelled"])
    sp.add_argument("--query", help="match title or URL")
    sp.add_argument("--limit", type=int, default=0)
    sp.set_defaults(func=cmd_history, out=None, speed=None)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        note("interrupted")
        return 130
    except Exception as exc:                            # noqa: BLE001
        return fail(f"{type(exc).__name__}: {exc}", getattr(args, "json", False))


if __name__ == "__main__":
    raise SystemExit(main())
