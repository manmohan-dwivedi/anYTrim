"""Normalising yt-dlp's raw format dicts into something a table can show.

yt-dlp hands back a flat list of dicts with inconsistent keys: some have
`filesize`, some only `filesize_approx`, some neither; codecs arrive as
raw fourcc-ish strings like `avc1.64002A`. This module turns that into
typed rows with display-ready fields, and builds the `-f` selector string.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

NONE = "none"


# --------------------------------------------------------------------------
# Pretty-printing helpers
# --------------------------------------------------------------------------

def human_size(n: float | None) -> str:
    if not n:
        return "—"
    step = 1024.0
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < step:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= step
    return f"{n:.1f} PB"


def human_rate(kbps: float | None) -> str:
    """yt-dlp reports bitrates in kbit/s."""
    if not kbps:
        return "—"
    if kbps >= 1000:
        return f"{kbps / 1000:.1f} Mbps"
    return f"{kbps:.0f} kbps"


def human_duration(seconds: float | None) -> str:
    if not seconds:
        return "—"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


_VCODEC_NAMES = (
    ("av01", "AV1"), ("avc1", "H.264"), ("h264", "H.264"),
    ("vp09", "VP9"), ("vp9", "VP9"), ("vp8", "VP8"),
    ("hev1", "HEVC"), ("hvc1", "HEVC"), ("h265", "HEVC"),
    ("theora", "Theora"), ("mp4v", "MPEG-4"),
)

_ACODEC_NAMES = (
    ("mp4a", "AAC"), ("aac", "AAC"), ("opus", "Opus"), ("vorbis", "Vorbis"),
    ("mp3", "MP3"), ("ec-3", "E-AC3"), ("ac-3", "AC3"), ("flac", "FLAC"),
    ("alac", "ALAC"),
)


def _pretty_codec(raw: str | None, table: tuple[tuple[str, str], ...]) -> str:
    if not raw or raw == NONE:
        return "—"
    low = raw.lower()
    for needle, label in table:
        if low.startswith(needle) or needle in low:
            return label
    return raw.split(".")[0]


# --------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Fmt:
    """One selectable yt-dlp format."""

    format_id: str
    ext: str
    kind: str                 # "video" | "audio" | "muxed"
    vcodec: str
    acodec: str
    width: int | None
    height: int | None
    fps: float | None
    tbr: float | None         # total bitrate, kbit/s
    vbr: float | None
    abr: float | None
    asr: int | None           # audio sample rate, Hz
    channels: int | None
    filesize: int | None      # exact if known, else estimate
    filesize_exact: bool
    note: str
    dynamic_range: str
    language: str
    protocol: str

    # -- display ----------------------------------------------------------
    @property
    def resolution(self) -> str:
        if self.kind == "audio":
            return "audio"
        if self.height:
            return f"{self.height}p"
        if self.width:
            return f"{self.width}w"
        return "—"

    @property
    def fps_label(self) -> str:
        return f"{self.fps:g}" if self.fps else "—"

    @property
    def vcodec_label(self) -> str:
        return _pretty_codec(self.vcodec, _VCODEC_NAMES)

    @property
    def acodec_label(self) -> str:
        return _pretty_codec(self.acodec, _ACODEC_NAMES)

    @property
    def size_label(self) -> str:
        s = human_size(self.filesize)
        return s if self.filesize_exact or s == "—" else f"~{s}"

    @property
    def video_bitrate_label(self) -> str:
        return human_rate(self.vbr or self.tbr)

    @property
    def audio_bitrate_label(self) -> str:
        return human_rate(self.abr or (self.tbr if self.kind == "audio" else None))

    @property
    def samplerate_label(self) -> str:
        return f"{self.asr / 1000:g} kHz" if self.asr else "—"

    @property
    def channels_label(self) -> str:
        if not self.channels:
            return "—"
        return {1: "Mono", 2: "Stereo"}.get(self.channels, f"{self.channels}ch")

    @property
    def is_hdr(self) -> bool:
        dr = (self.dynamic_range or "").upper()
        return bool(dr) and dr != "SDR"

    @property
    def language_name(self) -> str:
        """"German", "English (US) original" -- or the bare code.

        YouTube puts the track's language first in the note of a dubbed
        video ("German, medium"); a single-language video's note is only
        the quality ("medium"), so the code is all there is.
        """
        for part in (self.note or "").split(","):
            part = part.replace("(default)", "").strip()
            if part and part.lower() not in _QUALITY_WORDS:
                return part
        return self.language

    @property
    def is_original_language(self) -> bool:
        return "original" in (self.note or "").lower()

    @property
    def is_drc(self) -> bool:
        """YouTube's dynamic-range-compressed audio. Quieter, extra processing."""
        return "DRC" in (self.note or "").upper()

    @property
    def proto_rank(self) -> int:
        """Prefer plain-HTTP DASH streams over HLS.

        YouTube exposes the same resolutions twice: as DASH (protocol
        "https", exact filesize known) and as HLS (protocol "m3u8_native",
        no filesize and a `tbr` that is a wildly optimistic peak estimate).
        Ranking on bitrate alone makes the HLS variant look like the best
        stream on the page, which it is not -- so protocol outranks bitrate.
        """
        p = (self.protocol or "").lower()
        if "m3u8" in p:
            return 0
        return 1

    # Rough quality rank used for sorting and for "best" presets.
    @property
    def rank(self) -> tuple:
        return (
            self.height or 0,
            self.fps or 0,
            1 if self.is_hdr else 0,
            self.proto_rank,
            self.vbr or self.tbr or 0,
        )

    @property
    def effective_abr(self) -> float:
        """Bitrate adjusted for codec efficiency.

        Opus is roughly 1.3x as efficient as AAC in this bitrate range, so a
        117 kbps Opus track genuinely sounds better than a 129 kbps AAC one.
        Comparing raw numbers would pick the AAC track.
        """
        base = self.abr or (self.tbr if self.kind == "audio" else 0) or 0
        mult = {
            "FLAC": 4.0, "ALAC": 4.0,       # lossless always wins
            "Opus": 1.3, "Vorbis": 1.1,
        }.get(self.acodec_label, 1.0)
        return base * mult

    @property
    def audio_rank(self) -> tuple:
        return (
            0 if self.is_drc else 1,       # prefer non-DRC
            self.channels or 0,
            self.effective_abr,
            self.proto_rank,
        )


_QUALITY_WORDS = {"ultralow", "low", "medium", "high", "drc"}

# A language code goes into a yt-dlp selector, so anything that could end
# the [language=...] filter early is refused rather than escaped.
_LANG_CODE = re.compile(r"[A-Za-z0-9-]{1,20}")


def audio_languages(fmts: list[Fmt]) -> list[tuple[str, str]]:
    """(code, name) for each audio language, original first.

    Empty unless there are at least two: one language is no choice.
    """
    names: dict[str, str] = {}
    original = ""
    for f in fmts:
        if f.kind != "audio" or not _LANG_CODE.fullmatch(f.language or ""):
            continue
        names.setdefault(f.language, f.language_name)
        if f.is_original_language and not original:
            original = f.language
            names[f.language] = f.language_name
    if len(names) < 2:
        return []
    return sorted(names.items(),
                  key=lambda kv: (kv[0] != original, kv[1].lower()))


def _as_int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _as_float(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def parse_formats(raw_formats: Iterable[dict]) -> list[Fmt]:
    """Turn yt-dlp's `formats` list into Fmt rows, dropping junk."""
    out: list[Fmt] = []
    for f in raw_formats or []:
        ext = (f.get("ext") or "").lower()
        vcodec = (f.get("vcodec") or NONE)
        acodec = (f.get("acodec") or NONE)

        # Storyboards arrive as vcodec "images" / ext "mhtml". Not downloads.
        if ext == "mhtml" or vcodec == "images":
            continue
        if vcodec == NONE and acodec == NONE:
            continue

        if vcodec != NONE and acodec != NONE:
            kind = "muxed"
        elif vcodec != NONE:
            kind = "video"
        else:
            kind = "audio"

        size = _as_int(f.get("filesize"))
        exact = size is not None
        if size is None:
            size = _as_int(f.get("filesize_approx"))

        out.append(Fmt(
            format_id=str(f.get("format_id") or ""),
            ext=ext,
            kind=kind,
            vcodec=vcodec,
            acodec=acodec,
            width=_as_int(f.get("width")),
            height=_as_int(f.get("height")),
            fps=_as_float(f.get("fps")),
            tbr=_as_float(f.get("tbr")),
            vbr=_as_float(f.get("vbr")),
            abr=_as_float(f.get("abr")),
            asr=_as_int(f.get("asr")),
            channels=_as_int(f.get("audio_channels")),
            filesize=size,
            filesize_exact=exact,
            note=str(f.get("format_note") or ""),
            dynamic_range=str(f.get("dynamic_range") or ""),
            language=str(f.get("language") or ""),
            protocol=str(f.get("protocol") or ""),
        ))
    return out


def video_formats(fmts: list[Fmt], include_muxed: bool = True) -> list[Fmt]:
    kinds = {"video", "muxed"} if include_muxed else {"video"}
    rows = [f for f in fmts if f.kind in kinds]
    return sorted(rows, key=lambda f: f.rank, reverse=True)


def audio_formats(fmts: list[Fmt]) -> list[Fmt]:
    rows = [f for f in fmts if f.kind == "audio"]
    return sorted(rows, key=lambda f: f.audio_rank, reverse=True)


# --------------------------------------------------------------------------
# Selector construction
# --------------------------------------------------------------------------

def build_selector(mode: str, video: Fmt | None, audio: Fmt | None) -> str:
    """Produce the string handed to yt-dlp's -f.

    mode is "both" | "video" | "audio".

    Note the fallbacks: an exact format id can vanish between the probe and
    the download (YouTube rotates them), so every selector ends in a generic
    alternative rather than hard-failing.
    """
    if mode == "audio":
        if audio:
            return f"{audio.format_id}/bestaudio/best"
        return "bestaudio/best"

    if mode == "video":
        if video:
            return f"{video.format_id}/bestvideo/best"
        return "bestvideo/best"

    # Both. A muxed pick already carries audio, so don't bolt another track on.
    if video and video.kind == "muxed":
        return f"{video.format_id}/best"
    if video and audio:
        return f"{video.format_id}+{audio.format_id}/{video.format_id}/bestvideo+bestaudio/best"
    if video:
        return f"{video.format_id}+bestaudio/{video.format_id}/best"
    if audio:
        return f"bestvideo+{audio.format_id}/bestvideo+bestaudio/best"
    return "bestvideo+bestaudio/best"


# --------------------------------------------------------------------------
# Per-link choices
# --------------------------------------------------------------------------

# (key, label, max height). 0 = no ceiling.
QUALITY_PRESETS: list[tuple[str, str, int]] = [
    ("best", "Best available", 0),
    ("2160", "2160p (4K)", 2160),
    ("1440", "1440p (2K)", 1440),
    ("1080", "1080p", 1080),
    ("720", "720p", 720),
    ("480", "480p", 480),
    ("360", "360p", 360),
]

# (key, label, yt-dlp -S vcodec preference)
CODEC_PREFS: list[tuple[str, str]] = [
    ("any", "Any codec"),
    ("h264", "H.264 (most compatible)"),
    ("av1", "AV1 (smallest)"),
    ("vp9", "VP9"),
]

_CODEC_SORT = {"h264": "vcodec:h264", "av1": "vcodec:av01", "vp9": "vcodec:vp9"}

MODES: list[tuple[str, str]] = [
    ("both", "Video + Audio"),
    ("video", "Video only"),
    ("audio", "Audio only"),
]


@dataclass
class FormatChoice:
    """What the user picked for one link.

    Two flavours:

    * **preset** -- "1080p, prefer H.264". Resolved by yt-dlp at download
      time, so it works on a playlist entry that has never been probed.
    * **exact** -- specific format ids chosen from the tables. Only possible
      after probing that particular video.

    Hard constraints go in `-f`; preferences go in `-S`. Putting codec
    preference in `-f` would make the download *fail* when that codec is
    absent at that resolution; in `-S` it just falls to the next best.
    """

    mode: str = "both"              # both | video | audio
    kind: str = "preset"            # preset | exact
    quality: str = "best"           # key from QUALITY_PRESETS
    codec: str = "any"              # key from CODEC_PREFS
    audio_lang: str = ""            # language code; "" = the original
    video_id: str = ""              # kind == "exact"
    audio_id: str = ""
    label: str = ""                 # human summary for the queue/history

    # -- derived ----------------------------------------------------------
    @property
    def max_height(self) -> int:
        for key, _, h in QUALITY_PRESETS:
            if key == self.quality:
                return h
        return 0

    def selector(self) -> str:
        if self.kind == "exact":
            return build_selector(
                self.mode,
                _stub(self.video_id) if self.video_id else None,
                _stub(self.audio_id) if self.audio_id else None,
            )

        h = self.max_height
        # A video with no track in the asked language still downloads,
        # with its original audio, instead of failing. The language pick
        # uses `bv`, not `bv*`: a pre-merged stream (YouTube's 360p "18")
        # already has the original audio, and yt-dlp then drops the dub.
        lang = (f"[language={self.audio_lang}]"
                if _LANG_CODE.fullmatch(self.audio_lang) else "")
        if self.mode == "audio":
            return f"ba{lang}/bestaudio/best" if lang else "bestaudio/best"

        if not h:
            if self.mode == "video":
                return "bv*/b"
            return f"bv+ba{lang}/bv*+ba/b" if lang else "bv*+ba/b"
        # The `?` in height<=? makes the filter skip formats with no known
        # height rather than rejecting them outright; the plain fallbacks
        # after the slashes keep a capped request from failing entirely.
        cap = f"[height<=?{h}]"
        if self.mode == "video":
            return f"bv*{cap}/b{cap}/bv*/b"
        pick = f"bv{cap}+ba{lang}/" if lang else ""
        return f"{pick}bv*{cap}+ba/b{cap}/bv*+ba/b"

    def sort(self) -> str:
        """The -S string. Empty for exact picks (ids already decide it)."""
        if self.kind == "exact":
            return ""
        if self.mode == "audio":
            return "channels,acodec:opus,abr,proto"
        parts = ["res", "fps", "hdr:12"]
        if self.codec in _CODEC_SORT:
            parts.append(_CODEC_SORT[self.codec])
        # proto before br: a DASH stream with a real filesize beats an HLS
        # variant whose advertised bitrate is a fantasy peak.
        parts += ["proto", "br", "channels", "acodec:opus", "ext"]
        return ",".join(parts)

    def describe(self, fallback: str = "") -> str:
        if self.label:
            return self.label
        if self.kind == "exact":
            bits = [b for b in (self.video_id, self.audio_id) if b]
            return f"format {'+'.join(bits)}" if bits else fallback
        qlabel = next((l for k, l, _ in QUALITY_PRESETS if k == self.quality), "Best")
        if self.mode == "audio":
            return "Audio only" + (f" · {self.audio_lang}" if self.audio_lang else "")
        clabel = "" if self.codec == "any" else \
            next((l.split(" ")[0] for k, l in CODEC_PREFS if k == self.codec), "")
        tail = " · video only" if self.mode == "video" else ""
        if self.audio_lang and self.mode != "video":
            tail += f" · {self.audio_lang} audio"
        return f"{qlabel}{(' · ' + clabel) if clabel else ''}{tail}"

    def copy(self) -> "FormatChoice":
        return FormatChoice(**self.__dict__)


def _stub(fid: str) -> Fmt:
    """Minimal Fmt carrying just an id, for build_selector."""
    return Fmt(
        format_id=fid, ext="", kind="video", vcodec="", acodec="",
        width=None, height=None, fps=None, tbr=None, vbr=None, abr=None,
        asr=None, channels=None, filesize=None, filesize_exact=False,
        note="", dynamic_range="", language="", protocol="",
    )


def estimate_size(mode: str, video: Fmt | None, audio: Fmt | None) -> int | None:
    parts: list[int] = []
    if mode in ("both", "video") and video and video.filesize:
        parts.append(video.filesize)
    if mode in ("both", "audio") and audio and audio.filesize:
        if not (mode == "both" and video and video.kind == "muxed"):
            parts.append(audio.filesize)
    return sum(parts) if parts else None
