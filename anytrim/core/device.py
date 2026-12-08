"""What this PC can comfortably do, and the custom-clip settings that follow.

Lossless clips are a stream copy and run on anything. Custom clips are
re-encoded, so anYTrim sizes them to the machine: it reads the core count,
the memory and whether the graphics chip has an H.264 encoder (which takes
almost all of the work off the processor), and recommends a mode.

    none  below the minimum: custom clips still work, slowly, and the page
          says so; limits are the Low-end ones, tighter
    low   a few clips per batch, 720p, 30 fps, one render at a time
    high  more clips, 1080p, the source frame rate, two renders at once

Nothing here imports Qt, so the CLI can use it too.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from dataclasses import dataclass

from .tools import CREATE_NO_WINDOW, Toolchain

# Tried in this order; the first that encodes a test frame wins.
HW_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")
ENCODER_NAMES = {"h264_nvenc": "NVIDIA", "h264_qsv": "Intel Quick Sync",
                 "h264_amf": "AMD", "libx264": "processor"}


@dataclass(frozen=True)
class Profile:
    key: str
    label: str
    max_clips: int        # per batch
    renders: int          # custom clips rendering at once
    short_side: int       # default output resolution (the short side)
    max_short: int        # highest resolution offered
    fps_cap: int          # 0 = keep the source frame rate
    src_height: int       # tallest source fetched for a link
    x264_preset: str      # when there is no hardware encoder
    half_threads: bool    # leave half the cores free for everything else


PROFILES = {
    "none": Profile("none", "Not recommended", 2, 1, 720, 720, 30, 1080,
                    "superfast", True),
    "low": Profile("low", "Low-end", 5, 1, 720, 1080, 30, 1080,
                   "superfast", True),
    "high": Profile("high", "High-end", 10, 2, 1080, 1440, 0, 1440,
                    "veryfast", False),
}


@dataclass
class Device:
    cores: int
    ram_gb: float
    encoder: str          # a HW_ENCODERS name, or "libx264"

    @property
    def hardware(self) -> bool:
        return self.encoder != "libx264"

    def summary(self) -> str:
        enc = (f"{ENCODER_NAMES[self.encoder]} video encoder" if self.hardware
               else "no hardware video encoder")
        ram = f"{self.ram_gb:.0f} GB memory" if self.ram_gb else "memory unknown"
        return f"{self.cores} cores · {ram} · {enc}"


def recommend(dev: Device) -> str:
    """'none', 'low' or 'high' for this machine."""
    if dev.cores < 2 or (dev.ram_gb and dev.ram_gb < 3.5):
        return "none"
    big = dev.cores >= 8 and (not dev.ram_gb or dev.ram_gb >= 15)
    helped = dev.hardware and dev.cores >= 4 and (not dev.ram_gb
                                                  or dev.ram_gb >= 7.5)
    return "high" if big or helped else "low"


def profile_for(mode: str, dev: Device | None) -> Profile:
    """The Settings value ('auto', 'low', 'high') resolved to a Profile."""
    if mode in ("low", "high"):
        return PROFILES[mode]
    return PROFILES[recommend(dev)] if dev else PROFILES["low"]


def ram_gb() -> float:
    """Installed memory in GB, or 0 when it cannot be read."""
    if sys.platform == "win32":
        class _Mem(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = _Mem()
        m.dwLength = ctypes.sizeof(_Mem)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullTotalPhys / 2 ** 30
        except Exception:                    # noqa: BLE001
            return 0.0
        return 0.0
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (ValueError, OSError, AttributeError):
        return 0.0


_encoder_cache: dict[str, str] = {}


def hardware_encoder(tools: Toolchain) -> str:
    """The first hardware H.264 encoder that really works here, else libx264.

    An encoder can be compiled into ffmpeg and still fail (no such GPU, an
    old driver), so each is asked to encode a tiny test clip. Cached per
    ffmpeg; costs well under a second on first use.
    """
    ff = tools.ffmpeg or ""
    if ff in _encoder_cache:
        return _encoder_cache[ff]
    found = "libx264"
    for enc in HW_ENCODERS if ff else ():
        try:
            r = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-nostdin",
                 "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                 "-vf", "format=nv12", "-c:v", enc, "-f", "null", "-"],
                capture_output=True, timeout=15, creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            found = enc
            break
    _encoder_cache[ff] = found
    return found


_last: list[Device] = []


def detect(tools: Toolchain) -> Device:
    dev = Device(os.cpu_count() or 1, ram_gb(), hardware_encoder(tools))
    _last[:] = [dev]
    return dev


def cached() -> Device | None:
    """The last detect() result, for code that must not wait for one."""
    return _last[0] if _last else None
