"""Persisted user settings (a small JSON file next to the app data)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "anYTrim"
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_PATH = config_dir() / "settings.json"


def default_download_dir() -> str:
    """Where new downloads land until the user picks somewhere else.

    Videos\anYTrim keeps the app's output together and out of the way of
    whatever else lives in Videos. Downloads is the fallback for the rare
    machine without a Videos folder.
    """
    videos = Path.home() / "Videos"
    if videos.is_dir():
        return str(videos / "anYTrim")
    return str(Path.home() / "Downloads")


COOKIE_BROWSERS = ["chrome", "edge", "firefox", "brave", "opera", "vivaldi",
                   "chromium"]

# Where each browser keeps its profile on Windows: yt-dlp reads cookies from
# there and fails every request when the folder is missing.
_BROWSER_DIRS = {
    "chrome": ("LOCALAPPDATA", r"Google\Chrome\User Data"),
    "edge": ("LOCALAPPDATA", r"Microsoft\Edge\User Data"),
    "firefox": ("APPDATA", r"Mozilla\Firefox\Profiles"),
    "brave": ("LOCALAPPDATA", r"BraveSoftware\Brave-Browser\User Data"),
    "opera": ("APPDATA", r"Opera Software\Opera Stable"),
    "vivaldi": ("LOCALAPPDATA", r"Vivaldi\User Data"),
    "chromium": ("LOCALAPPDATA", r"Chromium\User Data"),
}


def browser_installed(spec: str) -> bool:
    """True if the browser in a cookies setting ("chrome", "chrome:Profile 1")
    has a profile on this PC. Unknown names and other systems are trusted."""
    name = spec.split(":")[0].split("+")[0].strip().lower()
    if sys.platform != "win32" or name not in _BROWSER_DIRS:
        return True
    var, sub = _BROWSER_DIRS[name]
    base = os.environ.get(var)
    return not base or (Path(base) / sub).is_dir()


def cookie_failure(text: str) -> bool:
    """yt-dlp could not read the browser's cookies (missing, locked by the
    open browser, or encrypted beyond its reach)."""
    low = text.lower()
    return "cookie" in low and ("database" in low or "decrypt" in low)


def without_cookies(cmd: list[str]) -> list[str]:
    """*cmd* with its ``--cookies-from-browser VALUE`` pair removed."""
    if "--cookies-from-browser" not in cmd:
        return list(cmd)
    i = cmd.index("--cookies-from-browser")
    return cmd[:i] + cmd[i + 2:]


@dataclass
class Settings:
    download_dir: str = field(default_factory=default_download_dir)

    # --- Throughput -------------------------------------------------------
    # 0 means unlimited. Stored in Mbps because that is what people read off
    # a speed test; converted to yt-dlp's bytes/sec at the call site.
    speed_limit_mbps: float = 0.0
    concurrent_fragments: int = 8
    # 3 at a time by default. Past that you are mostly splitting the same
    # bandwidth and giving YouTube more reason to throttle; 10 is the cap.
    max_parallel_jobs: int = 3

    # --- Output -----------------------------------------------------------
    container: str = "mkv"          # mkv | mp4 | auto
    audio_format: str = "opus"      # opus | m4a | mp3 | flac | wav | original
    filename_template: str = "%(title).120B [%(id)s].%(ext)s"

    # --- Extras -----------------------------------------------------------
    embed_metadata: bool = True
    embed_thumbnail: bool = True
    embed_chapters: bool = True
    embed_subs: bool = False
    sub_langs: str = "en.*"
    write_thumbnail: bool = False
    cookies_from_browser: str = ""  # "", chrome, edge, firefox, brave...

    # --- UI ---------------------------------------------------------------
    theme: str = "dark"             # dark | light
    # One request to api.github.com at start-up. Off means anYTrim makes
    # no network request of its own until "Check for updates" is pressed.
    check_updates: bool = True
    # Custom clips are sized to the PC: "auto" follows what core/device.py
    # recommends for this machine; "low" or "high" is the user's override.
    custom_mode: str = "auto"

    @classmethod
    def load(cls) -> "Settings":
        if CONFIG_PATH.is_file():
            try:
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return cls()
            known = {f.name for f in fields(cls)}
            if raw.get("vertical_powerful") and "custom_mode" not in raw:
                raw["custom_mode"] = "high"   # the 1.1.0-alpha switch
            st = cls(**{k: v for k, v in raw.items() if k in known})
            # A browser that is not installed breaks every link (yt-dlp
            # stops at "could not find ... cookies database"), so drop it.
            if st.cookies_from_browser and not browser_installed(
                    st.cookies_from_browser):
                st.cookies_from_browser = ""
                st.save()
            return st
        return cls()

    def save(self) -> None:
        """Write the settings file, all of it or none of it.

        `write_text` truncates before it writes, so a crash or a full disk
        half way through leaves a file that `load` cannot parse -- and
        `load` answers an unparseable file with defaults, silently. The
        cost of the simple version is therefore every preference the user
        ever set. Writing a temp file and renaming it means the real file
        is either the old one or the new one, never a torn mixture; the
        rename is atomic on Windows and POSIX alike. History already does
        this, for the same reason.
        """
        tmp = CONFIG_PATH.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(asdict(self), indent=2), encoding="utf-8"
            )
            os.replace(tmp, CONFIG_PATH)
        except OSError as exc:
            # Silence here is how a read-only profile or a full disk turns
            # into "it keeps forgetting my settings" with nothing to go on.
            print(f"[settings] could not save: {exc}", file=sys.stderr)
            tmp.unlink(missing_ok=True)

    # yt-dlp's --limit-rate wants bytes per second. 1 Mbps = 1e6 bits = 125000 B.
    def limit_rate_arg(self) -> str | None:
        if self.speed_limit_mbps and self.speed_limit_mbps > 0:
            return f"{int(self.speed_limit_mbps * 125_000)}"
        return None
