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


DENO_GLOB = r"DenoLand.Deno*\**\deno.exe"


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


def find_jsruntime() -> str | None:
    """Locate the JavaScript engine yt-dlp needs for YouTube.

    YouTube now hands out a JavaScript challenge that must be executed
    before a video's stream URLs can be worked out. yt-dlp runs it in a
    real engine, and with none available every YouTube link fails -- so
    this is a hard dependency of the thing anYTrim exists to do, not a
    nicety.

    Deno is the one anYTrim installs: a single binary, no package manager
    behind it, and it refuses file and network access unless told
    otherwise, which is what you want around a script fetched from a
    video page.

    `node` is deliberately not a candidate. It almost always arrives via a
    version manager -- nvm4w, fnm -- which puts a *junction* on PATH, and
    Windows 11 24H2 will not traverse a junction created by a
    non-elevated process: the call fails with WinError 448, "the path
    cannot be traversed because it contains an untrusted mount point".
    Finding node here would only hand yt-dlp a path that explodes. yt-dlp
    may still discover node on its own, which is what `child_env` below
    is for.
    """
    return find_binary("deno", [DENO_GLOB])


@dataclass(frozen=True)
class Toolchain:
    ytdlp: str | None
    ffmpeg: str | None
    # Defaulted so the two-argument form used by older callers and the
    # tests keeps working; a missing engine breaks YouTube, not every site.
    jsruntime: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.ytdlp)

    @property
    def complete(self) -> bool:
        """Everything installed, YouTube included.

        Distinct from `ok`: without a JavaScript engine anYTrim still
        downloads from every site that does not set a challenge, so a
        missing engine greys out YouTube rather than the whole app.
        """
        return bool(self.ytdlp and self.ffmpeg and self.jsruntime)

    @property
    def ffmpeg_dir(self) -> str | None:
        """Directory to hand yt-dlp via --ffmpeg-location."""
        return str(Path(self.ffmpeg).parent) if self.ffmpeg else None

    def child_env(self) -> dict[str, str] | None:
        """Environment for a yt-dlp subprocess, or None to inherit ours.

        yt-dlp looks for its JavaScript engine on PATH and nowhere else,
        so an engine sitting beside anYTrim.exe -- where install-tools.ps1
        puts it, needing no PATH entry and no administrator -- would be
        invisible to it. Putting that directory first means yt-dlp uses
        the engine we installed rather than falling through to whatever
        `node` the machine happens to expose.
        """
        if not self.jsruntime:
            return None
        directory = str(Path(self.jsruntime).parent)
        env = dict(os.environ)
        path = env.get("PATH", "")
        if directory in path.split(os.pathsep):
            return env
        env["PATH"] = f"{directory}{os.pathsep}{path}" if path else directory
        return env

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
    return Toolchain(ytdlp=find_ytdlp(), ffmpeg=find_ffmpeg(),
                     jsruntime=find_jsruntime())
