"""Project identity and links.

Everything user-visible about *who* this project is lives here, so forking
or rebranding means editing one file. The build script reads VERSION,
PUBLISHER and REPO_URL out of this module when it stamps the installer, so
there is no second copy to keep in step.

Forking? Replace ``GITHUB_USER`` and ``DONATE_URL``. Those two strings are
the only ones that need changing, and ``is_placeholder()`` below keeps the
app from showing a dead link while they are still unedited.
"""

from __future__ import annotations

APP_NAME = "anYTrim"
VERSION = "1.0.7"
TAGLINE = "Download and losslessly clip video, on Windows."

# --- replace these two when you fork -------------------------------------
GITHUB_USER = "manmohan-dwivedi"

# The website's donate page, because it lists every way to give (GitHub
# Sponsors, Buy Me a Coffee, and whatever is added later) and most people
# have no GitHub account. A fork can point this straight at
# f"https://github.com/sponsors/{GITHUB_USER}" instead.
DONATE_URL = "https://www.8bitalgo.com/donate"
DONATE_LABEL = "Donate"
# -------------------------------------------------------------------------

REPO_NAME = "anYTrim"
PUBLISHER = GITHUB_USER            # shown by Windows in Apps & features
AUTHOR_URL = f"https://github.com/{GITHUB_USER}"
REPO_URL = f"{AUTHOR_URL}/{REPO_NAME}"
ISSUES_URL = f"{REPO_URL}/issues"
DISCUSSIONS_URL = f"{REPO_URL}/discussions"
RELEASES_URL = f"{REPO_URL}/releases/latest"
DOCS_URL = f"{REPO_URL}/blob/main/docs/USER-GUIDE.md"

# Shown beside the donate button. Keep it short and non-nagging.
DONATE_BLURB = (
    "anYTrim is free and open source. If it saved you time you can chip in — "
    "entirely optional, and nothing in the app is gated behind it."
)

# Third-party tools anYTrim drives. Surfaced in the About panel so users can
# see what is actually doing the work, and under what licence.
CREDITS = [
    ("yt-dlp", "https://github.com/yt-dlp/yt-dlp", "Unlicense"),
    ("FFmpeg", "https://ffmpeg.org", "LGPL/GPL"),
    ("Qt for Python (PySide6)", "https://doc.qt.io/qtforpython/", "LGPLv3"),
]


def is_placeholder() -> bool:
    """True while the fork-me links have not been filled in.

    The Settings panel shows a warning rather than opening a dead link while
    this is true, so a fork that forgets to edit this file fails loudly.
    """
    return "YOUR-" in GITHUB_USER or "YOUR-" in DONATE_URL
