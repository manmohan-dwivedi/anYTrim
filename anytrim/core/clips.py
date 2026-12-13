"""Clip model and the lossless-cut machinery behind it.

THE ONE RULE: clips are never re-encoded. Every path here is a stream copy
(`-c copy` locally, yt-dlp's `--download-sections` without
`--force-keyframes-at-cuts` remotely), so the bytes in a clip are the bytes
from the source.

The price of that is keyframe snapping. A compressed video can only start
decoding at a keyframe, so a clip's IN point moves back to the nearest
keyframe at or before the time you asked for. The OUT point is frame
accurate, because trailing packets are simply dropped. You cannot have both
bit-identical output and a frame-accurate IN point on long-GOP video --
anything that claims otherwise is re-encoding.

The one exception is opt-in: custom clips (cropped, resized), because a crop has
to be re-encoded. See "Cropped clips" at the bottom.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

from .tools import CREATE_NO_WINDOW, Toolchain

# Distinct hues for clip ranges, legible on both themes.
CLIP_COLORS: list[str] = [
    "#5b8cff",  # blue
    "#3ecf8e",  # green
    "#e3b341",  # amber
    "#f2555a",  # red
    "#b57bff",  # violet
    "#36c5d6",  # cyan
    "#ff8f5e",  # orange
    "#e86fb0",  # pink
]


def clip_color(index: int) -> str:
    return CLIP_COLORS[index % len(CLIP_COLORS)]


# --------------------------------------------------------------------------
# Time parsing / formatting
# --------------------------------------------------------------------------

_TS_RE = re.compile(r"^\s*(?:(\d+):)?(?:(\d{1,2}):)?(\d{1,2}(?:\.\d+)?)\s*$")


def parse_timestamp(text: str) -> float | None:
    """Accept 90, 1:30, 1:30.5, 01:02:03, 1:02:03.25 -> seconds."""
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    m = _TS_RE.match(s)
    if not m:
        return None
    a, b, c = m.groups()
    secs = float(c)
    if b is not None:
        secs += int(b) * 60
        if a is not None:
            secs += int(a) * 3600
    elif a is not None:
        secs += int(a) * 60
    return secs


def format_timestamp(secs: float | None, with_ms: bool = False) -> str:
    if secs is None or secs < 0:
        secs = 0.0
    total = int(secs)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    base = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    if with_ms:
        base += f".{int(round((secs - total) * 1000)):03d}"
    return base


def stamp_for_name(secs: float) -> str:
    """Filesystem-safe timestamp: 0-01-30."""
    total = int(max(0.0, secs))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}-{m:02d}-{s:02d}"


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(text: str, limit: int = 60) -> str:
    cleaned = _BAD.sub("", text or "").strip().rstrip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > limit:
        cut = cleaned[:limit]
        # Prefer a word boundary so folders read "… Part 1 FULL" rather than
        # "… Part 1 FULL G", but only if that keeps most of the budget.
        space = cut.rfind(" ")
        if space >= limit * 0.6:
            cut = cut[:space]
        cleaned = cut.rstrip(" -–—_.")
    return cleaned or "video"


def clip_folder(base_dir: str | Path, title: str) -> Path:
    """Every clip from one video lands in '<short title> clips'."""
    return Path(base_dir) / f"{safe_name(title, 40)} clips"


def clip_filename(title: str, index: int, start: float, end: float) -> str:
    """Stem only -- the extension comes from the source stream."""
    return (f"{safe_name(title, 40)} {index:02d} "
            f"{stamp_for_name(start)}_{stamp_for_name(end)}")


# --------------------------------------------------------------------------
# Clip ranges
# --------------------------------------------------------------------------

@dataclass
class ClipRange:
    """One IN/OUT pair. Ranges may freely overlap each other."""

    start: float = 0.0
    end: float = 10.0
    enabled: bool = True
    # Filled in once we have probed the source; what the cut will REALLY
    # start at after snapping back to a keyframe.
    actual_start: float | None = None
    # Custom clips only: this clip's shape (an ASPECTS key), its crop in
    # fractions of the frame (None = the largest window of that shape,
    # centred) and its output resolution as the short side (0 = default).
    aspect: str = "9:16"
    crop: "Rect | None" = None
    res: int = 0

    def normalised(self, duration: float | None = None) -> "ClipRange":
        a, b = sorted((max(0.0, self.start), max(0.0, self.end)))
        if duration:
            a = min(a, duration)
            b = min(b, duration)
        if b - a < 0.05:
            b = a + 0.05
        return replace(self, start=a, end=b)

    @property
    def length(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def label(self) -> str:
        return f"{format_timestamp(self.start)} → {format_timestamp(self.end)}"

    @property
    def lead_in(self) -> float:
        """Extra seconds the keyframe snap adds before the requested IN."""
        if self.actual_start is None:
            return 0.0
        return max(0.0, self.start - self.actual_start)


# The clip list is capped so one video cannot queue an unbounded number of
# ffmpeg runs. 20 is generous for the "pull highlights out of a long
# recording" case this is built for.
MAX_CLIPS = 20


def sequential_ranges(begin: float, span: float, count: int,
                      duration: float | None,
                      limit: int = MAX_CLIPS) -> tuple[list[ClipRange], str]:
    """Lay out back-to-back clips of *span* seconds starting at *begin*.

    Returns ``(ranges, note)``. ``ranges`` is empty when nothing can be laid
    out at all, and ``note`` then says why; when only some of the requested
    clips fit, the list is trimmed and ``note`` says by how much. An empty
    note means the request was satisfied exactly.

    *duration* may be None — a video whose length has not been probed yet.
    Nothing is clamped in that case, so callers that care (the GUI does)
    should wait for a real duration before offering this.
    """
    span = max(0.05, float(span))
    begin = max(0.0, float(begin))
    want = max(1, min(int(limit), int(count)))
    note = ""

    if duration:
        if begin >= duration:
            return [], ("the first clip already starts at the end of the "
                        "video")
        fits = int((duration - begin) // span)
        if fits < 1:
            return [], (f"{format_timestamp(span)} does not fit after "
                        f"{format_timestamp(begin)}")
        if fits < want:
            note = (f"only {fits} × {format_timestamp(span)} fit from "
                    f"{format_timestamp(begin)}")
            want = fits

    return ([ClipRange(begin + i * span, begin + (i + 1) * span)
             for i in range(want)], note)


@dataclass
class ClipPlan:
    """Everything needed to cut one video into N clips."""

    title: str = ""
    url: str = ""
    source_path: str = ""          # local file, if we have one
    duration: float | None = None
    out_dir: str = ""
    ranges: list[ClipRange] = field(default_factory=list)

    @property
    def is_local(self) -> bool:
        return bool(self.source_path) and Path(self.source_path).is_file()

    @property
    def active(self) -> list[ClipRange]:
        return [r.normalised(self.duration) for r in self.ranges if r.enabled]

    def folder(self) -> Path:
        return clip_folder(self.out_dir, self.title)


# --------------------------------------------------------------------------
# Keyframe discovery (local sources only)
# --------------------------------------------------------------------------

def keyframes_near(tools: Toolchain, path: str, around: float,
                   back: float = 20.0, forward: float = 10.0,
                   timeout: int = 60) -> list[float]:
    """Keyframe timestamps in a window around `around`, ascending.

    Reads only that window (`-read_intervals`), so it stays fast even on a
    four-hour file.
    """
    probe = _ffprobe_path(tools)
    if not probe:
        return []
    start = max(0.0, around - back)
    span = back + forward
    cmd = [
        probe, "-v", "error",
        # Packet flags, not `-skip_frame nokey`: the VP9 decoder ignores
        # that option and reports every frame, so the snap looked exact.
        "-select_streams", "v:0",
        "-show_entries", "packet=pts_time,flags",
        "-of", "csv=p=0",
        "-read_intervals", f"{start:.3f}%+{span:.3f}",
        path,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
    except (subprocess.TimeoutExpired, OSError):
        return []
    return parse_keyframe_packets(out.stdout or "")


def parse_keyframe_packets(stdout: str) -> list[float]:
    """Times of the keyframe packets in ffprobe's `pts_time,flags` csv."""
    times: list[float] = []
    for line in stdout.splitlines():
        pts, _, flags = line.strip().partition(",")
        if "K" not in flags:
            continue
        try:
            times.append(float(pts))
        except ValueError:          # pts_time can be N/A
            continue
    return sorted(times)


def keyframe_at_or_before(tools: Toolchain, path: str, t: float) -> float | None:
    """The cut-in point ffmpeg will actually use for a stream copy."""
    if t <= 0:
        return 0.0
    for back in (20.0, 60.0, 180.0):
        kfs = [k for k in keyframes_near(tools, path, t, back=back, forward=2.0)
               if k <= t + 1e-6]
        if kfs:
            return kfs[-1]
    return None


def probe_duration(tools: Toolchain, path: str) -> float | None:
    probe = _ffprobe_path(tools)
    if not probe:
        return None
    try:
        out = subprocess.run(
            [probe, "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        return float((out.stdout or "").strip())
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def probe_size(tools: Toolchain, path: str) -> tuple[int, int] | None:
    """(width, height) of the first video stream, or None."""
    probe = _ffprobe_path(tools)
    if not probe:
        return None
    try:
        out = subprocess.run(
            [probe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        w, h = (int(x) for x in (out.stdout or "").strip().split(",")[:2])
        return (w, h) if w > 0 and h > 0 else None
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def _ffprobe_path(tools: Toolchain) -> str | None:
    if not tools.ffmpeg:
        return None
    p = Path(tools.ffmpeg)
    cand = p.with_name("ffprobe" + p.suffix)
    return str(cand) if cand.is_file() else None


# --------------------------------------------------------------------------
# ffmpeg argument construction (local lossless cut)
# --------------------------------------------------------------------------

def local_cut_args(tools: Toolchain, source: str, out_path: str,
                   start: float, end: float,
                   actual_start: float | None = None) -> list[str]:
    """A stream-copy cut. No encoder is ever named, so nothing re-encodes.

    `-ss` goes BEFORE `-i`: that is an input seek, which jumps straight to
    the keyframe. Putting it after `-i` with `-c copy` yields a clip that
    opens on frozen or black frames.

    Duration is measured from the real (snapped) start so the OUT point
    still lands where the user asked.
    """
    begin = actual_start if actual_start is not None else start
    duration = max(0.05, end - begin)
    return [
        tools.ffmpeg or "ffmpeg",
        "-hide_banner", "-nostdin", "-y",
        "-nostats", "-progress", "pipe:1",
        "-ss", f"{begin:.3f}",
        "-i", source,
        "-t", f"{duration:.3f}",
        "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?",
        "-c", "copy",                      # <- the whole point
        "-avoid_negative_ts", "make_zero",
        "-map_chapters", "-1",
        out_path,
    ]


# --------------------------------------------------------------------------
# Custom clips (cropped and resized, 9:16 by default) -- the opt-in exception
# --------------------------------------------------------------------------
#
# A crop changes which pixels exist, so it cannot be a stream copy. Cropped
# clips are therefore re-encoded, and only they are: the lossless path above
# is untouched. They are tuned to be kind to slow machines: x264 'veryfast',
# the long side capped at 1920, and ffmpeg run at below-normal priority so
# the app and the rest of the PC stay responsive while it works.
#
# A crop is stored as a rectangle in FRACTIONS of the frame, (x, y, w, h)
# with every value 0..1, so it means the same thing on the low-res preview
# and on the full-size source.

MAX_SIDE = 1920
MIN_SIDE = 0.05           # smallest crop, as a fraction of the frame

# Presets offered in the editor. 0.0 is the source's own shape (a resize
# with no crop until you zoom), None is free: any shape.
ASPECTS: list[tuple[str, float | None]] = [
    ("9:16", 9 / 16), ("1:1", 1.0), ("4:5", 4 / 5), ("16:9", 16 / 9),
    ("Original", 0.0), ("Free", None),
]
# Output resolutions offered, by the short side: 1080 is 1080x1920 at 9:16.
RESOLUTIONS = [480, 720, 1080, 1440]
MAX_LONG = 3840

Rect = tuple[float, float, float, float]


def _even(n: float) -> int:
    return max(2, int(n) // 2 * 2)


def fit_rect(src_aspect: float, aspect: float, zoom: float = 1.0,
             cx: float = 0.5, cy: float = 0.5) -> Rect:
    """The largest *aspect* window (width/height, in pixels) that fits a
    frame of *src_aspect*, shrunk by *zoom* and centred on (cx, cy)."""
    ratio = aspect / src_aspect          # width/height in fraction units
    w, h = (ratio, 1.0) if ratio <= 1 else (1.0, 1 / ratio)
    zoom = max(1.0, zoom)
    w, h = max(MIN_SIDE, w / zoom), max(MIN_SIDE, h / zoom)
    return clamp_rect((cx - w / 2, cy - h / 2, w, h))


def clamp_rect(r: Rect) -> Rect:
    """Keep a rectangle inside the frame, sliding it rather than squashing."""
    x, y, w, h = r
    w = min(1.0, max(MIN_SIDE, w))
    h = min(1.0, max(MIN_SIDE, h))
    return (min(max(0.0, x), 1.0 - w), min(max(0.0, y), 1.0 - h), w, h)


def crop_pixels(width: int, height: int, r: Rect) -> tuple[int, int, int, int]:
    """*r* as (x, y, w, h) in source pixels, all even, inside the frame."""
    x, y, w, h = clamp_rect(r)
    pw = min(_even(w * width), _even(width))
    ph = min(_even(h * height), _even(height))
    px = min(int(x * width) // 2 * 2, width - pw)
    py = min(int(y * height) // 2 * 2, height - ph)
    return max(0, px), max(0, py), pw, ph


def output_size(w: int, h: int) -> tuple[int, int]:
    """Size of the rendered clip: the crop itself, long side capped."""
    scale = min(1.0, MAX_SIDE / max(w, h))
    return _even(w * scale), _even(h * scale)


def out_dims(w: int, h: int, short: int,
             aspect: float | None = None) -> tuple[int, int]:
    """The rendered size of a *w* x *h* crop at resolution *short*.

    A locked shape gives exact numbers (9:16 at 1080 is 1080x1920, not the
    1078x1920 rounding of the crop would give). *short* 0 keeps the old
    rule: the crop's own size, long side capped at 1920.
    """
    if short <= 0:
        return output_size(w, h)
    ratio = aspect if aspect else w / max(1, h)
    ow, oh = (short, short / ratio) if ratio <= 1 else (short * ratio, short)
    scale = min(1.0, MAX_LONG / max(ow, oh))
    return _even(round(ow * scale)), _even(round(oh * scale))


def encoder_args(encoder: str, preset: str = "veryfast",
                 threads: int = 0) -> list[str]:
    """Video encoder settings at roughly the same visual quality."""
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr",
                "-cq", "23", "-b:v", "0"]
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "medium",
                "-global_quality", "23"]
    if encoder == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp",
                "-qp_i", "21", "-qp_p", "23", "-qp_b", "25"]
    out = ["-c:v", "libx264", "-preset", preset, "-crf", "20"]
    return out + (["-threads", str(threads)] if threads else [])


def vertical_args(tools: Toolchain, source: str, out_path: str,
                  begin: float, length: float,
                  box: tuple[int, int, int, int],
                  size: tuple[int, int] | None = None, fps_cap: int = 0,
                  encoder: str = "libx264", preset: str = "veryfast",
                  threads: int = 0) -> list[str]:
    """Re-encode [begin, begin+length) cropped to *box*, as an H.264 .mp4.

    Re-encoding makes the IN point frame accurate as a side effect, so the
    keyframe snap does not apply here. -ss before -i is still a fast seek:
    ffmpeg decodes from the keyframe before and drops frames up to *begin*.
    """
    x, y, w, h = box
    vf = f"crop={w}:{h}:{x}:{y}"
    ow, oh = size or output_size(w, h)
    if (ow, oh) != (w, h):
        vf += f",scale={ow}:{oh}:flags=bicubic,setsar=1"
    # Hardware encoders take nv12; x264 wants planar 4:2:0.
    vf += ",format=" + ("yuv420p" if encoder == "libx264" else "nv12")
    return [
        tools.ffmpeg or "ffmpeg",
        "-hide_banner", "-nostdin", "-y",
        "-nostats", "-progress", "pipe:1",
        "-ss", f"{max(0.0, begin):.3f}",
        "-i", source,
        "-t", f"{max(0.05, length):.3f}",
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", vf,
        *(["-fpsmax", str(fps_cap)] if fps_cap else []),
        *encoder_args(encoder, preset, threads),
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        "-map_chapters", "-1",
        out_path,
    ]
