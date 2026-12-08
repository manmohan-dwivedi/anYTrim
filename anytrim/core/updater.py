"""Keeping anYTrim itself up to date.

Asks GitHub for the newest stable release. If it is newer than this build,
downloads its installer, checks it against the SHA-256 published beside it,
and hands over: the same Inno Setup installer anyone would run by hand,
started silently over this copy. Settings, history and the tools beside the
.exe all survive that, exactly as they survive a manual upgrade.

What leaves the machine: one HTTPS request to api.github.com carrying a
User-Agent of ``anYTrim/<version>``, and, only when you choose to update,
the download of the installer and its checksum from github.com. No
identifier, no settings, nothing about your downloads.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .. import about
from .tools import app_dir

API_URL = (f"https://api.github.com/repos/{about.GITHUB_USER}/"
           f"{about.REPO_NAME}/releases/latest")
USER_AGENT = f"{about.APP_NAME}/{about.VERSION}"

# An installer name comes from the release, and becomes a file name here.
# Nothing with a path separator, a drive or a leading dot gets through.
_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.exe")


class UpdateError(Exception):
    """Why an update did not happen, worded for the person reading it."""


@dataclass(frozen=True)
class Release:
    version: str            # "1.0.6", no leading v
    page_url: str           # the release page, for "what's new"
    installer_url: str
    installer_name: str
    size: int
    checksum_url: str | None


# ------------------------------------------------------------------ versions
def parse_version(text: str) -> tuple[int, ...] | None:
    # A pre-release suffix (1.1.0-alpha) is read as its numbers.
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)(?:-[0-9A-Za-z.]+)?", (text or "").strip())
    return tuple(int(p) for p in match.group(1).split(".")) if match else None


def is_newer(candidate: str, current: str = about.VERSION) -> bool:
    """Numeric, not alphabetical: 1.0.10 is newer than 1.0.9.

    Anything that does not parse is never newer, so a strangely named tag
    can only ever fail to offer an update, not offer a downgrade.
    """
    a, b = parse_version(candidate), parse_version(current)
    if a is None or b is None:
        return False
    width = max(len(a), len(b))         # 1.0 and 1.0.0 are the same release
    a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    if a == b:                          # 1.1.0 is newer than 1.1.0-alpha
        return "-" in current and "-" not in candidate
    return a > b


# ------------------------------------------------------------------- network
def _open(url: str, timeout: float):
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429) and exc.headers.get("X-RateLimit-Remaining") == "0":
            raise UpdateError(
                "GitHub is limiting update checks from this network. "
                "Try again in an hour.") from exc
        raise UpdateError(f"GitHub answered {exc.code} {exc.reason}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateError(
            f"Could not reach GitHub to check for updates ({reason}). "
            "Check the internet connection.") from exc


def release_from_json(data: dict) -> Release:
    """Pick the installer and its checksum out of a GitHub release."""
    assets = data.get("assets") or []
    installer = next((a for a in assets
                      if str(a.get("name", "")).lower().endswith(".exe")), None)
    if installer is None:
        raise UpdateError("The newest release has no installer attached yet. "
                          "Try again in a few minutes.")
    name = str(installer.get("name", ""))
    if not _SAFE_NAME.fullmatch(name):
        raise UpdateError(f"The newest release's installer has an unusable "
                          f"name ({name!r}), so anYTrim will not save it.")
    checksum = next((a for a in assets
                     if str(a.get("name", "")).lower() == f"{name.lower()}.sha256"), None)
    return Release(
        version=str(data.get("tag_name", "")).lstrip("vV"),
        page_url=str(data.get("html_url") or about.RELEASES_URL),
        installer_url=str(installer.get("browser_download_url", "")),
        installer_name=name,
        size=int(installer.get("size") or 0),
        checksum_url=checksum.get("browser_download_url") if checksum else None,
    )


def check(current: str = about.VERSION, timeout: float = 20) -> Release | None:
    """The newest stable release if it is newer than *current*, else None."""
    with _open(API_URL, timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    release = release_from_json(data)
    return release if is_newer(release.version, current) else None


def parse_checksum(text: str) -> str | None:
    """The hash out of a ``HASH *file.exe`` line, as build.ps1 writes it."""
    match = re.search(r"\b([A-Fa-f0-9]{64})\b", text or "")
    return match.group(1).upper() if match else None


def update_dir() -> Path:
    folder = Path(tempfile.gettempdir()) / "anYTrim-update"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def download(release: Release,
             progress: Callable[[int, int], None] | None = None,
             cancelled: Callable[[], bool] | None = None,
             timeout: float = 60) -> Path:
    """Fetch the installer and prove it is the file that was published.

    Refuses outright when the release carries no checksum: this file is
    about to be executed, and "probably fine" is not a standard for that.
    The download goes to a .part file that only becomes the installer once
    its hash matches, so a cut-off or tampered download never sits there
    looking runnable.
    """
    if not release.checksum_url:
        raise UpdateError(
            "This release has no published checksum, so anYTrim will not run "
            "its installer. Download it from the release page instead.")
    with _open(release.checksum_url, timeout) as response:
        expected = parse_checksum(response.read(4096).decode("utf-8", "replace"))
    if not expected:
        raise UpdateError("The release's checksum file could not be read.")

    folder = update_dir()
    for old in folder.iterdir():        # earlier attempts, other versions
        if old.is_file():
            old.unlink(missing_ok=True)
    final = folder / release.installer_name
    part = final.with_name(final.name + ".part")

    digest = hashlib.sha256()
    done = 0
    try:
        with _open(release.installer_url, timeout) as response, \
                open(part, "wb") as out:
            total = int(response.headers.get("Content-Length") or release.size or 0)
            while chunk := response.read(256 * 1024):
                if cancelled and cancelled():
                    raise UpdateError("Update cancelled.")
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if digest.hexdigest().upper() != expected:
            raise UpdateError(
                "The downloaded installer does not match the checksum published "
                "with it, so it was thrown away rather than run. Try again; if "
                "it keeps happening, download it from the release page.")
        os.replace(part, final)
    except (OSError, TimeoutError, http.client.HTTPException) as exc:
        raise UpdateError(f"The download stopped part way ({exc}).") from exc
    finally:
        part.unlink(missing_ok=True)
    return final


# --------------------------------------------------------------------- install
def can_self_update() -> bool:
    """Only an installed Windows build can replace itself.

    Run from source, "this copy" is a git checkout, and pointing an
    installer at it would scatter a release build over the working tree.
    """
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def _writable(folder: Path) -> bool:
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def install_args(installer: Path, target: Path, writable: bool) -> list[str]:
    """The command line that upgrades *target* in place.

    Silent when this user can write the install folder -- the normal,
    per-user install -- with /update=1 telling setup to start anYTrim again
    when it is done (see the [Run] section of anYTrim.iss). Otherwise this
    is a machine-wide install, and a silent per-user setup would quietly
    put a second copy somewhere else; the wizard is shown instead, where
    its privileges page can ask for administrator rights.
    """
    if not writable:
        return [str(installer)]
    return [str(installer), "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS",
            f"/DIR={target}", "/update=1"]


def install(installer: Path) -> None:
    """Start setup over this copy, then return so the caller can quit."""
    if not can_self_update():
        raise UpdateError("This copy of anYTrim is running from source, so it "
                          "cannot replace itself. Pull the new version instead.")
    target = app_dir()
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
             if sys.platform == "win32" else 0)
    try:
        subprocess.Popen(install_args(installer, target, _writable(target)),
                         close_fds=True, creationflags=flags)
    except OSError as exc:
        raise UpdateError(f"Could not start the installer ({exc}).") from exc
