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

    @classmethod
    def load(cls) -> "Settings":
        if CONFIG_PATH.is_file():
            try:
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return cls()
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in raw.items() if k in known})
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
