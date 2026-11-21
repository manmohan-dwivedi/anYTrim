"""Finding the bundled image assets, frozen or not.

PyInstaller unpacks ``--add-data`` payloads into a directory it advertises
as ``sys._MEIPASS``; running from source there is no such thing and the
files sit beside this module. One helper hides the difference so callers
never have to care.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PACKAGE_RELATIVE = Path("anytrim") / "ui" / "assets"


def asset_dir() -> Path:
    """Directory holding the brand images."""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidate = Path(bundled) / _PACKAGE_RELATIVE
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parent / "assets"


def asset(name: str) -> str:
    """Absolute path to *name*, or "" when it is missing.

    Missing art must never be fatal: a build that forgot --add-data should
    still open a usable window, just without the logo.
    """
    path = asset_dir() / name
    return str(path) if path.is_file() else ""
