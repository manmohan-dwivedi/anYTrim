"""Locating the external binaries anYTrim drives.

anYTrim deliberately shells out to the real yt-dlp executable instead of
importing the yt-dlp Python package. Two reasons:

  1. yt-dlp ships extractor fixes constantly. A user can run
     `winget upgrade yt-dlp.yt-dlp` and immediately benefit, without
     touching anYTrim's virtualenv.
  2. A crashed or hung extractor takes down a subprocess, not the GUI.
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Windows: stop every subprocess from flashing a console window.
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _winget_links() -> Path:
    return Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links"))


def _winget_packages() -> Path:
    return Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"))


def _app_dir() -> Path:
    """Directory to look in for a bundled binary.

    When frozen by PyInstaller this is the folder holding the .exe, so a
    portable build can ship yt-dlp.exe/ffmpeg.exe beside itself.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def app_dir() -> Path:
    """Public alias: where a bundled binary would live."""
    return _app_dir()


def installer_script() -> str | None:
    """Path to install-tools.ps1, so the app can repair its own toolchain.

    Installed builds get a copy beside the .exe; a source checkout has it
    in installer/. Returns None if neither exists.
    """
    for candidate in (_app_dir() / "install-tools.ps1",
                      _app_dir() / "installer" / "install-tools.ps1"):
        if candidate.is_file():
            return str(candidate)
    return None


def find_binary(name: str, extra_globs: list[str] | None = None) -> str | None:
    """Return a usable path for *name* (e.g. "yt-dlp"), or None.

    Search order: bundled beside the app -> PATH -> winget shims ->
    winget package dirs (which carry version numbers, hence the glob).
    """
    exe = f"{name}.exe" if sys.platform == "win32" else name

    bundled = _app_dir() / exe
    if bundled.is_file():
        return str(bundled)

    on_path = shutil.which(name)
    if on_path:
        return on_path

    shim = _winget_links() / exe
    if shim.is_file():
        return str(shim)

    for pattern in extra_globs or []:
        for hit in sorted(glob.glob(str(_winget_packages() / pattern)), reverse=True):
            if Path(hit).is_file():
                return hit

    return None


def find_ytdlp() -> str | None:
    return find_binary("yt-dlp", [r"yt-dlp.yt-dlp*\**\yt-dlp.exe"])


def find_ffmpeg() -> str | None:
    return find_binary("ffmpeg", [r"*FFmpeg*\**\bin\ffmpeg.exe", r"*ffmpeg*\**\bin\ffmpeg.exe"])


@dataclass(frozen=True)
class Toolchain:
    ytdlp: str | None
    ffmpeg: str | None

    @property
    def ok(self) -> bool:
        return bool(self.ytdlp)

    @property
    def ffmpeg_dir(self) -> str | None:
        """Directory to hand yt-dlp via --ffmpeg-location."""
        return str(Path(self.ffmpeg).parent) if self.ffmpeg else None

    def version(self) -> str:
        if not self.ytdlp:
            return "not found"
        try:
            out = subprocess.run(
                [self.ytdlp, "--version"],
                capture_output=True, text=True, timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
            return out.stdout.strip() or "unknown"
        except Exception:
            return "unknown"


def detect() -> Toolchain:
    return Toolchain(ytdlp=find_ytdlp(), ffmpeg=find_ffmpeg())
