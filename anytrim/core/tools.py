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


def _is_reparse(path: str | Path) -> bool:
    """True for a junction or symlink.

    Windows 11 24H2 refuses to traverse a reparse point created by a
    non-elevated process when the caller runs at a different privilege
    level: the call dies with WinError 448, "the path cannot be traversed
    because it contains an untrusted mount point". Such a path is worse
    than no path at all -- it passes every existence check and then fails
    on use -- so anYTrim treats it as absent.
    """
    try:
        return os.path.islink(path)
    except OSError:
        return True


def _usable(path: str | Path) -> bool:
    return Path(path).is_file() and not _is_reparse(path)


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
    if _usable(bundled):
        return str(bundled)

    on_path = shutil.which(name)
    if on_path and _usable(on_path):
        return on_path

    # winget's Links directory holds symlinks, so this normally loses to
    # the package directory below. It stays for the rare real .exe shim.
    shim = _winget_links() / exe
    if _usable(shim):
        return str(shim)

    for pattern in extra_globs or []:
        # recursive=True, or "**" matches exactly one directory level and
        # a binary sitting directly in the package folder is never found.
        hits = glob.glob(str(_winget_packages() / pattern), recursive=True)
        for hit in sorted(hits, reverse=True):
            if _usable(hit):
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
    Finding node here would only hand yt-dlp a path that explodes --
    and yt-dlp would find it by itself, which is why `child_env` below
    takes such directories off the PATH it hands the subprocess.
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

    def child_env(self) -> dict[str, str]:
        """Environment for a yt-dlp subprocess.

        yt-dlp looks for its JavaScript engine on PATH and nowhere else,
        so this does two things to PATH:

        * puts our engine's directory first, so yt-dlp uses the engine
          anYTrim installed -- including one sitting beside anYTrim.exe,
          which needs no PATH entry and no administrator -- rather than
          falling through to whatever the machine happens to expose;
        * drops every directory that is a junction or symlink. A Node
          version manager (nvm4w, fnm) puts one on PATH, and Windows
          refuses to traverse it (see `_is_reparse`), so yt-dlp picking
          that `node` dies with WinError 448 instead of downloading. We
          cannot stop yt-dlp from searching, only from finding.

        Nothing else yt-dlp needs comes from PATH: ffmpeg is passed
        explicitly with --ffmpeg-location.
        """
        env = dict(os.environ)
        keep = [d for d in env.get("PATH", "").split(os.pathsep)
                if d and not _is_reparse(d)]
        if self.jsruntime:
            directory = str(Path(self.jsruntime).parent)
            keep = [directory] + [d for d in keep if d != directory]
        env["PATH"] = os.pathsep.join(keep)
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


def owns_ytdlp(tools: Toolchain) -> bool:
    """True when yt-dlp is the copy anYTrim installed beside itself.

    Only that copy is anYTrim's to update. One from winget, pip or scoop
    belongs to that package manager, and replacing it underneath would
    leave the manager's records wrong.
    """
    if not tools.ytdlp:
        return False
    try:
        return Path(tools.ytdlp).resolve().parent == _app_dir().resolve()
    except OSError:
        return False


class YtDlpUpdateError(Exception):
    """Why yt-dlp could not be updated, worded for the person reading it."""


def update_ytdlp(tools: Toolchain, timeout: int = 300) -> str:
    """Bring the bundled yt-dlp up to date; return its version afterwards.

    YouTube changes often enough that a copy a few weeks old stops working,
    so a bundled yt-dlp that never moves is a slow-motion breakage. This
    runs yt-dlp's own updater (``-U``), which fetches the newest stable
    release from GitHub and checks it against the SHA-256 sums published
    beside it before swapping the file. On Windows it renames the running
    exe aside first, so downloads already in progress are not disturbed.

    Raises YtDlpUpdateError when the copy is not ours or the update failed.
    """
    if not owns_ytdlp(tools):
        raise YtDlpUpdateError(
            "yt-dlp was installed by something other than anYTrim, so "
            "update it the same way (for winget: winget upgrade yt-dlp.yt-dlp).")
    try:
        out = subprocess.run(
            [tools.ytdlp, "-U"], capture_output=True, text=True,
            timeout=timeout, creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise YtDlpUpdateError("The yt-dlp update timed out.") from None
    except OSError as exc:
        raise YtDlpUpdateError(f"yt-dlp could not be started ({exc}).") from None
    if out.returncode != 0:
        tail = (out.stderr or out.stdout).strip().splitlines()[-1:] or [""]
        raise YtDlpUpdateError(
            f"yt-dlp could not update itself: {tail[0] or f'exit code {out.returncode}'}")
    return tools.version()


def detect() -> Toolchain:
    return Toolchain(ytdlp=find_ytdlp(), ffmpeg=find_ffmpeg(),
                     jsruntime=find_jsruntime())
