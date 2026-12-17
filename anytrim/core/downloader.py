"""Driving yt-dlp and reading its progress back out.

Progress comes from `--progress-template`, which makes yt-dlp emit one
machine-readable line per tick instead of the human progress bar. That is
far more reliable than scraping `[download]  42.3% of ...`.
"""

from __future__ import annotations

import re
import subprocess
import sys
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from .settings import Settings, cookie_failure


def folder_error(exc: OSError) -> str:
    """Explain a folder that could not be created or written.

    The common cause on Windows 10/11 is Controlled folder access
    (Ransomware protection): it blocks apps it does not know from writing
    to Documents, Pictures, Videos and Desktop, and Python only sees "file
    not found" or "access denied". The user saw a "Protected folder access
    blocked" notification; this names the two ways out.
    """
    where = exc.filename or "that folder"
    return (f"Windows would not let anYTrim write to “{where}”. If Windows "
            "Security showed “Protected folder access blocked”, Controlled "
            "folder access is guarding that folder: allow anYTrim (and ffmpeg "
            "and yt-dlp) under Windows Security → Ransomware protection, or "
            "choose a Save to folder outside Documents, Pictures, Videos and "
            f"Desktop. ({exc.strerror or exc})")
from .tools import CREATE_NO_WINDOW, Toolchain

# Tag prefixes so our lines are unmistakable in the output stream.
PROG_TAG = "YTGPROG"
FILE_TAG = "YTGFILE"

PROGRESS_TEMPLATE = (
    f"download:{PROG_TAG}|%(progress.status)s|%(progress.downloaded_bytes)s"
    "|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s"
    "|%(progress.speed)s|%(progress.eta)s"
    "|%(progress.fragment_index)s|%(progress.fragment_count)s"
)

# yt-dlp prints "NA" for fields that have no value yet.
_NA = {"NA", "None", "", "none"}


def _num(tok: str) -> float | None:
    if tok in _NA:
        return None
    try:
        return float(tok)
    except ValueError:
        return None


@dataclass
class Progress:
    status: str = "starting"
    downloaded: int = 0
    total: int | None = None
    speed: float | None = None          # bytes/sec
    eta: int | None = None              # seconds
    fragment_index: int | None = None
    fragment_count: int | None = None

    @property
    def percent(self) -> float | None:
        if self.total and self.total > 0:
            return min(100.0, self.downloaded / self.total * 100.0)
        if self.fragment_count and self.fragment_index is not None:
            return min(100.0, self.fragment_index / self.fragment_count * 100.0)
        return None

    @classmethod
    def parse(cls, line: str) -> "Progress | None":
        if not line.startswith(PROG_TAG):
            return None
        p = line.split("|")
        if len(p) < 9:
            return None
        total = _num(p[3]) or _num(p[4])
        return cls(
            status=p[1] if p[1] not in _NA else "downloading",
            downloaded=int(_num(p[2]) or 0),
            total=int(total) if total else None,
            speed=_num(p[5]),
            eta=int(_num(p[6])) if _num(p[6]) is not None else None,
            fragment_index=int(_num(p[7])) if _num(p[7]) is not None else None,
            fragment_count=int(_num(p[8])) if _num(p[8]) is not None else None,
        )


def limit_rate_bytes(mbps: float) -> str | None:
    """Mbps (as on a speed test) -> yt-dlp's bytes/sec. 1 Mbps = 125,000 B/s."""
    if mbps and mbps > 0:
        return str(int(mbps * 125_000))
    return None


@dataclass
class DownloadRequest:
    """One download. Per-link fields override the global Settings when set."""

    url: str
    selector: str
    mode: str                           # "both" | "video" | "audio"
    title_hint: str = ""
    sort: str = ""                      # yt-dlp -S string; "" = don't pass it
    speed_mbps: float = 0.0             # 0 = unlimited for THIS link
    container: str | None = None        # None = fall back to Settings
    audio_format: str | None = None
    out_dir: str = ""                   # "" = fall back to Settings
    # Clip support. `section` makes yt-dlp fetch only that time range, and
    # `out_template` replaces the usual filename template outright.
    section: tuple[float, float] | None = None
    out_template: str = ""
    # Added before the extension, e.g. " [de]": a dubbed copy must not land
    # on the original's file name, where yt-dlp would skip it as done.
    name_suffix: str = ""

    def resolved_container(self, st: Settings) -> str:
        return self.container if self.container is not None else st.container

    def resolved_audio_format(self, st: Settings) -> str:
        return self.audio_format if self.audio_format is not None else st.audio_format

    def resolved_dir(self, st: Settings) -> str:
        return self.out_dir or st.download_dir


@dataclass
class DownloadResult:
    ok: bool
    returncode: int
    filepath: str = ""
    error: str = ""
    cancelled: bool = False
    log: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Command construction
# --------------------------------------------------------------------------

def build_command(tools: Toolchain, st: Settings, req: DownloadRequest) -> list[str]:
    if not tools.ytdlp:
        raise RuntimeError("yt-dlp was not found.")

    out_dir = req.resolved_dir(st)
    container = req.resolved_container(st)
    audio_format = req.resolved_audio_format(st)
    out_tmpl = req.out_template or str(Path(out_dir) / st.filename_template)
    head, ext, tail = out_tmpl.rpartition(".%(ext)s")
    if req.name_suffix and ext:
        out_tmpl = f"{head}{req.name_suffix.replace('%', '%%')}{ext}{tail}"

    cmd: list[str] = [
        tools.ytdlp,
        "--newline",                       # one progress line per tick
        "--progress-template", PROGRESS_TEMPLATE,
        "--print", f"after_move:{FILE_TAG}|%(filepath)s",
        # --print implies BOTH --quiet and --simulate in yt-dlp. Without
        # --no-simulate nothing downloads. --progress un-silences the
        # progress line, but --quiet still swallows everything else --
        # including ffmpeg's status output during a --download-sections cut
        # (so clips looked stalled) and most error context. --no-quiet
        # restores both.
        "--no-simulate",
        "--progress",
        "--no-quiet",
        "--no-warnings",
        "--no-playlist",
        "--continue",                      # resume from .part (this is the resume)
        "--retries", "25",
        "--fragment-retries", "25",
        "--throttled-rate", "100K",        # reconnect if YouTube throttles us
        "-f", req.selector,
        "-o", out_tmpl,
    ]

    if tools.ffmpeg_dir:
        cmd += ["--ffmpeg-location", tools.ffmpeg_dir]

    if req.sort:
        cmd += ["-S", req.sort]

    if req.section is not None:
        start, end = req.section
        # NOTE: no --force-keyframes-at-cuts. That flag makes yt-dlp
        # RE-ENCODE the edges to hit exact frames, which is precisely the
        # quality loss clips are supposed to avoid. Without it the section
        # is a stream copy and the IN point snaps to a keyframe.
        cmd += ["--download-sections", f"*{start:.3f}-{end:.3f}"]

    # A section download runs through ffmpeg, which ignores yt-dlp's
    # fragment concurrency. Passing it just adds noise to the command.
    if st.concurrent_fragments > 1 and req.section is None:
        cmd += ["--concurrent-fragments", str(st.concurrent_fragments)]

    # Per-link speed cap wins; 0 on the link means "unlimited for this one",
    # which is why this is not `req.speed_mbps or st.speed_limit_mbps`.
    rate = limit_rate_bytes(req.speed_mbps)
    if rate:
        cmd += ["--limit-rate", rate]

    if st.cookies_from_browser:
        cmd += ["--cookies-from-browser", st.cookies_from_browser]

    # --- container / extraction ------------------------------------------
    if req.mode == "audio":
        if audio_format != "original":
            # -x runs ffmpeg to extract/convert. "0" is best VBR quality.
            cmd += ["-x", "--audio-format", audio_format, "--audio-quality", "0"]
        # else: the audio-only stream is already a standalone file. Leave it be.
    elif req.mode == "both":
        if container in ("mkv", "mp4"):
            cmd += ["--merge-output-format", container]
    else:  # video-only
        if container in ("mkv", "mp4"):
            # Lossless re-container; only acts if the ext differs.
            cmd += ["--remux-video", container]

    # --- extras -----------------------------------------------------------
    if st.embed_metadata:
        cmd.append("--embed-metadata")
    if st.embed_chapters and req.mode != "audio":
        cmd.append("--embed-chapters")
    if st.embed_thumbnail:
        cmd.append("--embed-thumbnail")
    if st.write_thumbnail:
        cmd.append("--write-thumbnail")
    if st.embed_subs and req.mode != "audio":
        cmd += ["--embed-subs", "--sub-langs", st.sub_langs or "en.*"]

    # See probe.py: "--" ends option parsing, so a pasted string that
    # starts with "-" fails as a URL instead of running as an option.
    cmd += ["--", req.url]
    return cmd


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------

_ERROR_RE = re.compile(r"^ERROR:\s*(.+)$")

# yt-dlp uses its ffmpeg downloader for --download-sections, and ffmpeg
# reports through its own status line rather than yt-dlp's progress hooks.
# Without parsing this, a section download emits ONE progress tick for its
# whole run, which makes a perfectly healthy clip look stalled.
_FF_TIME = re.compile(r"\btime=(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_FF_SIZE = re.compile(r"\bL?size=\s*(\d+)(?:KiB|kB)")


def _ffmpeg_status(line: str, span: float) -> Progress | None:
    m = _FF_TIME.search(line)
    if not m or span <= 0:
        return None
    done = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    frac = max(0.0, min(1.0, done / span))
    sz = _FF_SIZE.search(line)
    written = int(sz.group(1)) * 1024 if sz else 0
    return Progress(
        status="downloading",
        downloaded=written,
        total=int(written / frac) if (written and frac > 0.02) else None,
        speed=None,
        eta=int(max(0.0, span - done)),
        fragment_index=int(frac * 1000),
        fragment_count=1000,
    )


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill yt-dlp *and its children*.

    The Windows yt-dlp.exe is a PyInstaller one-file build: the process we
    spawn is only the bootloader, which unpacks to a temp dir and runs the
    real interpreter as a child. Calling proc.terminate() kills the
    bootloader while the child keeps downloading -- and keeps the stdout
    pipe open, so our read loop never ends and the download never stops.
    taskkill /T walks the tree and takes the whole thing down.
    """
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True, timeout=20,
                creationflags=CREATE_NO_WINDOW,
            )
            return
        except Exception:                       # noqa: BLE001
            pass
    for attempt in (proc.terminate, proc.kill):
        try:
            attempt()
        except Exception:                       # noqa: BLE001
            pass


_FFMPEG_PROGRESS = re.compile(r"^(\w+)=(.*)$")


def run_local_clip(
    tools: Toolchain,
    source: str,
    out_path: str,
    start: float,
    end: float,
    actual_start: float | None = None,
    on_progress: Callable[[Progress], None] | None = None,
    stop_event: threading.Event | None = None,
) -> DownloadResult:
    """Cut a range out of a local file by stream copy. Never re-encodes.

    Progress comes from ffmpeg's own `-progress pipe:1`, which prints
    key=value lines instead of its usual status bar.
    """
    from .clips import local_cut_args          # avoid a circular import

    if not tools.ffmpeg:
        return DownloadResult(False, -1, "", "ffmpeg was not found.")
    if not Path(source).is_file():
        return DownloadResult(False, -1, "", f"Source file is gone: {source}")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cmd = local_cut_args(tools, source, out_path, start, end, actual_start)
    begin = actual_start if actual_start is not None else start
    return run_ffmpeg(cmd, out_path, max(0.05, end - begin),
                      on_progress, stop_event)


# Windows priority class for the re-encoding ffmpeg. A slow machine stays
# usable while a custom clip renders; it just takes a little longer.
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000 if sys.platform == "win32" else 0


def run_ffmpeg(
    cmd: list[str],
    out_path: str,
    total_secs: float,
    on_progress: Callable[[Progress], None] | None = None,
    stop_event: threading.Event | None = None,
    low_priority: bool = False,
) -> DownloadResult:
    """Run one ffmpeg command that writes *out_path*, reporting progress."""
    log: list[str] = []
    flags = CREATE_NO_WINDOW | (BELOW_NORMAL_PRIORITY_CLASS if low_priority
                                else 0)
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=flags,
        )
    except OSError as exc:
        return DownloadResult(False, -1, "", f"Could not start ffmpeg: {exc}")

    killed = threading.Event()

    def _watch() -> None:
        if stop_event is None:
            return
        while proc.poll() is None:
            if stop_event.wait(0.25):
                killed.set()
                _kill_tree(proc)
                return

    watcher = threading.Thread(target=_watch, daemon=True)
    watcher.start()

    written = 0
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.strip()
        if not line:
            continue
        m = _FFMPEG_PROGRESS.match(line)
        if not m:
            log.append(line)
            if len(log) > 200:
                del log[:100]
            continue
        key, value = m.group(1), m.group(2).strip()
        if key == "total_size" and value.isdigit():
            written = int(value)
        elif key == "out_time_us" and value.lstrip("-").isdigit():
            done = max(0, int(value)) / 1_000_000.0
            if on_progress:
                frac = min(1.0, done / total_secs)
                on_progress(Progress(
                    status="downloading",
                    downloaded=written or int(frac * 1000),
                    total=written and int(written / max(frac, 1e-6)) or 1000,
                    speed=None,
                    eta=int(max(0.0, total_secs - done)),
                ))

    rc = proc.wait()
    if killed.is_set():
        Path(out_path).unlink(missing_ok=True)   # a half-written clip is junk
        return DownloadResult(False, rc, "", "Stopped", True, log)

    if rc == 0 and Path(out_path).is_file() and Path(out_path).stat().st_size > 0:
        if on_progress:
            size = Path(out_path).stat().st_size
            on_progress(Progress("finished", size, size))
        return DownloadResult(True, 0, out_path, "", False, log)

    tail = " | ".join(log[-3:]) if log else f"ffmpeg exited {rc}"
    Path(out_path).unlink(missing_ok=True)
    return DownloadResult(False, rc, "", tail, False, log)


def run_download(
    tools: Toolchain,
    st: Settings,
    req: DownloadRequest,
    on_progress: Callable[[Progress], None] | None = None,
    on_line: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
) -> DownloadResult:
    """Run one download; see :func:`_run_download_once`.

    If yt-dlp cannot read the chosen browser's cookies (missing, locked by
    the open browser, or encrypted), the download is tried once more
    without them: most videos need no sign-in.
    """
    res = _run_download_once(tools, st, req, on_progress, on_line, stop_event)
    if (not res.ok and not res.cancelled and st.cookies_from_browser
            and cookie_failure(" ".join([res.error, *res.log[-20:]]))):
        res = _run_download_once(tools, replace(st, cookies_from_browser=""),
                                 req, on_progress, on_line, stop_event)
    return res


def _run_download_once(
    tools: Toolchain,
    st: Settings,
    req: DownloadRequest,
    on_progress: Callable[[Progress], None] | None = None,
    on_line: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
) -> DownloadResult:
    """Run one download to completion. Blocking; call from a worker thread.

    Setting *stop_event* terminates yt-dlp. The partially written `.part`
    file is left in place, so calling this again with the same request
    picks up where it left off.
    """
    cmd = build_command(tools, st, req)
    Path(req.resolved_dir(st)).mkdir(parents=True, exist_ok=True)

    log: list[str] = []
    filepath = ""
    error = ""
    section_span = (req.section[1] - req.section[0]) if req.section else 0.0

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
        # Same JavaScript engine the probe used. Without it a download can
        # pick a different engine from the one that just worked.
        env=tools.child_env(),
    )

    killer_fired = threading.Event()

    def _watch_stop() -> None:
        """Terminate yt-dlp when the UI asks us to pause or cancel."""
        if stop_event is None:
            return
        while proc.poll() is None:
            if stop_event.wait(0.25):
                killer_fired.set()
                _kill_tree(proc)
                return

    watcher = threading.Thread(target=_watch_stop, daemon=True)
    watcher.start()

    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip("\r\n")
        if not line:
            continue

        prog = Progress.parse(line)
        if prog is not None:
            if on_progress:
                on_progress(prog)
            continue

        if section_span and on_progress:
            ffp = _ffmpeg_status(line, section_span)
            if ffp is not None:
                on_progress(ffp)
                continue

        if line.startswith(FILE_TAG):
            filepath = line.split("|", 1)[1].strip()
            continue

        m = _ERROR_RE.match(line)
        if m:
            error = m.group(1).strip()

        log.append(line)
        if len(log) > 400:
            del log[:200]
        if on_line:
            on_line(line)

    rc = proc.wait()
    cancelled = killer_fired.is_set()

    if not filepath:
        # Fall back to whatever yt-dlp said it was writing.
        for line in reversed(log):
            if "Destination:" in line:
                filepath = line.split("Destination:", 1)[1].strip()
                break
            if "Merging formats into" in line:
                filepath = line.split("Merging formats into", 1)[1].strip().strip('"')
                break

    if cancelled:
        return DownloadResult(False, rc, filepath, "Stopped", True, log)

    if rc == 0:
        return DownloadResult(True, rc, filepath, "", False, log)

    return DownloadResult(
        False, rc, filepath,
        error or f"yt-dlp exited with code {rc}", False, log,
    )
