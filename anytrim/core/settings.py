"""Persisted user settings (a small JSON file next to the app data)."""

from __future__ import annotations

import json
import os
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
        try:
            CONFIG_PATH.write_text(
                json.dumps(asdict(self), indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    # yt-dlp's --limit-rate wants bytes per second. 1 Mbps = 1e6 bits = 125000 B.
    def limit_rate_arg(self) -> str | None:
        if self.speed_limit_mbps and self.speed_limit_mbps > 0:
            return f"{int(self.speed_limit_mbps * 125_000)}"
        return None
