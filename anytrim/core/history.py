"""Persistent download history.

Everything that has ever been queued lives here, including items whose file
has since been deleted from disk. That is the point: history is a record of
*what you downloaded*, not an index of *what is currently on the drive*, so
you can re-download something months later with the same settings.

Stored as JSON so it stays inspectable and hand-editable. Written atomically
(temp file + replace) so a crash mid-write cannot leave a truncated file.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .formats import human_size
from .settings import config_dir

HISTORY_PATH = config_dir() / "history.json"
MAX_ENTRIES = 5000

@dataclass
class Entry:
    """One download, past or present."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    url: str = ""
    title: str = ""
    uploader: str = ""
    duration: float | None = None
    thumbnail: str = ""

    # "download"    -- an ordinary whole-video grab
    # "clip_remote" -- fetch only a time range, via --download-sections
    # "clip_local"  -- cut a range out of a file already on disk
    kind: str = "download"
    source_path: str = ""          # clip_local: the file being cut
    clip_start: float = 0.0
    clip_end: float = 0.0
    clip_index: int = 0            # 1-based, for naming and ordering
    clip_actual_start: float = -1.0  # after keyframe snap; -1 = unknown
    clip_of: str = ""              # title of the source video
    # A custom clip ("vertical" is its 1.1.0-alpha name), re-encoded. The
    # crop is a rectangle in fractions of the frame; see core/clips.py.
    vertical: bool = False
    crop_x: float = 0.0
    crop_y: float = 0.0
    crop_w: float = 1.0
    crop_h: float = 1.0
    crop_aspect: float = 0.0       # width/height to keep, 0 = free shape
    shape: str = ""                # the editor's name for it: "9:16", "Free"
    out_short: int = 0             # output resolution, short side; 0 = old rule
    fps_cap: int = 0               # highest frame rate kept; 0 = source's
    render_mode: str = ""          # device profile it was sized for (low, high)

    # What was asked for (enough to repeat the download exactly).
    mode: str = "both"
    choice_kind: str = "preset"
    quality: str = "best"
    codec: str = "any"
    video_id: str = ""
    audio_id: str = ""
    selector: str = ""
    sort: str = ""
    spec_label: str = ""
    audio_lang: str = ""           # a dub's language code; "" = original audio
    name_suffix: str = ""          # " (2)": same video, other format, same folder

    container: str = "mkv"
    audio_format: str = "original"
    speed_mbps: float = 0.0
    out_dir: str = ""

    # Outcome.
    state: str = "queued"
    filepath: str = ""
    filesize: int = 0
    downloaded: int = 0
    error: str = ""

    added_at: float = field(default_factory=time.time)
    finished_at: float = 0.0

    # -- disk awareness ----------------------------------------------------
    @property
    def file_exists(self) -> bool:
        return bool(self.filepath) and Path(self.filepath).is_file()

    @property
    def part_path(self) -> Path | None:
        """The .part left behind by an interrupted download, if any."""
        if not self.filepath:
            return None
        p = Path(self.filepath + ".part")
        return p if p.is_file() else None

    @property
    def is_missing(self) -> bool:
        """Completed once, but the file is no longer on disk."""
        return self.state == "completed" and not self.file_exists

    @property
    def is_clip(self) -> bool:
        return self.kind in ("clip_remote", "clip_local")

    @property
    def clip_length(self) -> float:
        return max(0.0, self.clip_end - self.clip_start)

    @property
    def display_state(self) -> str:
        if self.is_missing:
            return "missing"
        return self.state

    @property
    def size_on_disk(self) -> int:
        try:
            return Path(self.filepath).stat().st_size if self.file_exists else 0
        except OSError:
            return 0

    # -- what the History table shows ---------------------------------------
    @property
    def type_label(self) -> str:
        if self.is_clip:
            return "Custom clip" if self.vertical else "Clip"
        return "Audio" if self.mode == "audio" else "Video"

    @property
    def length_label(self) -> str:
        """A clip's range and length; a download's duration."""
        def ts(secs: float) -> str:
            m, s = divmod(int(max(0.0, secs)), 60)
            h, m = divmod(m, 60)
            return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
        if self.is_clip:
            return (f"{ts(self.clip_start)} → {ts(self.clip_end)}  ·  "
                    f"{ts(self.clip_length)}")
        return ts(self.duration) if self.duration else "—"

    @property
    def quality_label(self) -> str:
        if self.vertical:
            res = f"{self.out_short}p" if self.out_short else "re-encoded"
            return f"{self.shape} · {res}" if self.shape else res
        if self.kind == "clip_local":
            return "Original · lossless"
        if self.kind == "clip_remote":
            q = "Best" if self.quality in ("", "best") else f"{self.quality}p"
            return f"{q} · lossless"
        # Old clip rows kept their range here; downloads keep the format.
        return self.spec_label or "—"

    @property
    def size_label(self) -> str:
        """On-disk size when the file exists, progress while running; a
        failed or cancelled job shows nothing rather than its estimate."""
        if self.file_exists:
            return human_size(self.size_on_disk)
        if self.state == "running" and self.filesize:
            return (f"{human_size(self.downloaded)} of "
                    f"~{human_size(self.filesize)}" if self.downloaded
                    else f"~{human_size(self.filesize)}")
        return "—"

    def age_label(self) -> str:
        secs = max(0, time.time() - (self.finished_at or self.added_at))
        for limit, div, unit in (
            (60, 1, "s"), (3600, 60, "min"), (86400, 3600, "h"),
            (86400 * 30, 86400, "d"),
        ):
            if secs < limit:
                n = int(secs / div)
                return "just now" if unit == "s" and n < 5 else f"{n}{unit} ago"
        return time.strftime("%d %b %Y", time.localtime(self.finished_at or self.added_at))


class History:
    """The whole list, newest first."""

    def __init__(self, path: Path = HISTORY_PATH):
        self.path = path
        self.entries: list[Entry] = []
        #: Empty when the last save worked. The history page shows it, so a
        #: failed write is visible rather than discovered at next restart.
        self.save_error = ""
        #: Set when the file could not be read and was put aside; the
        #: history page shows it too.
        self.load_note = ""
        # Ids removed here, so a merge does not bring them back from disk.
        self._removed: set[str] = set()
        # The file as this object last read or wrote it. Anything else means
        # another process (the CLI, usually) wrote it in the meantime.
        self._stamp: tuple[int, int] | None = None
        self.load()

    # -- io ---------------------------------------------------------------
    def _stamp_now(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def _read(self) -> list[Entry]:
        """The entries on disk. Raises OSError when the file cannot be read.

        A file that reads but does not parse is never written over: it may
        be a hand edit one comma away from fine. It is renamed and kept, and
        an empty history starts in its place.
        """
        if not self.path.is_file():
            return []
        text = self.path.read_text(encoding="utf-8")
        try:
            raw = json.loads(text)
            if not isinstance(raw, list):
                raise ValueError("not a list")
        except ValueError:                 # JSONDecodeError is one
            bad = self.path.with_name(
                f"{self.path.stem}.bad-{time.strftime('%Y%m%d-%H%M%S')}.json")
            os.replace(self.path, bad)     # OSError -> unreadable, no writes
            self.load_note = (f"{self.path.name} could not be read, so it was "
                              f"kept as {bad.name} and a new history started.")
            return []
        known = {f.name for f in fields(Entry)}
        return [Entry(**{k: v for k, v in row.items() if k in known})
                for row in raw if isinstance(row, dict)]

    def load(self) -> None:
        try:
            self.entries = self._read()
            self._stamp = self._stamp_now()
        except OSError as exc:
            # Locked or unreadable: start empty, and leave _stamp unset so
            # save() reads the file again before it may write anything.
            self.entries = []
            self._stamp = None
            self.save_error = f"could not read {self.path.name}: {exc}"

    def _merge_from_disk(self) -> None:
        """Take in entries another process added since we last looked.

        The CLI keeps its own History while the window may be open. Without
        this, whichever saved last wrote its list over the other's.
        An entry both sides know keeps this side's copy.
        """
        mine = {e.id for e in self.entries}
        extra = [e for e in self._read()
                 if e.id not in mine and e.id not in self._removed]
        if extra:
            self.entries.extend(extra)
            self.entries.sort(key=lambda e: e.added_at, reverse=True)

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        try:
            # shortcut: no file lock, so a write landing between this read
            # and the replace below is still lost; the window is a few ms.
            # Add a lock if two writers ever run all the time.
            if self._stamp_now() != self._stamp:
                self._merge_from_disk()
            del self.entries[MAX_ENTRIES:]
            tmp.write_text(
                json.dumps([asdict(e) for e in self.entries], indent=1),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)     # atomic on Windows and POSIX
            self._stamp = self._stamp_now()
            self.save_error = ""
        except OSError as exc:
            # A full disk or a locked file must not crash a download, but
            # it must not be silent either: the window still shows the
            # history, so without this the user learns it was never saved
            # at the next restart.
            self.save_error = str(exc)
            print(f"[history] could not save: {exc}", file=sys.stderr)

    # -- mutation ----------------------------------------------------------
    def add(self, entry: Entry) -> Entry:
        if entry.kind == "download":
            entry.name_suffix = self._clash_suffix(entry)
        self.entries.insert(0, entry)
        self.save()
        return entry

    def _clash_suffix(self, entry: Entry) -> str:
        """Keep a different format of a video already here off its file name.

        yt-dlp names both files alike and skips the second as "already
        downloaded", so asking for 720p after 1080p used to hand back the
        1080p file under a 720p label. The same format again still reuses
        the file it made last time -- that is what Download again wants.
        """
        same_place = [e for e in self.entries
                      if e.kind == "download" and e.url == entry.url
                      and e.out_dir == entry.out_dir
                      and e.audio_lang == entry.audio_lang]
        fmt = (entry.selector, entry.sort, entry.mode, entry.container,
               entry.audio_format)
        for e in same_place:
            if (e.selector, e.sort, e.mode, e.container, e.audio_format) == fmt:
                return e.name_suffix
        if not same_place:
            return ""
        used = {e.name_suffix for e in same_place}
        return next(f" ({n})" for n in range(2, len(used) + 3)
                    if f" ({n})" not in used)

    def get(self, entry_id: str) -> Entry | None:
        return next((e for e in self.entries if e.id == entry_id), None)

    def update(self, entry_id: str, **changes) -> Entry | None:
        e = self.get(entry_id)
        if not e:
            return None
        for k, v in changes.items():
            if hasattr(e, k):
                setattr(e, k, v)
        self.save()
        return e

    def remove(self, entry_ids: list[str], delete_files: bool = False) -> tuple[int, int]:
        """Drop entries. Returns (entries removed, files deleted)."""
        wanted = set(entry_ids)
        self._removed |= wanted
        removed = files = 0
        keep = [e for e in self.entries if e.id not in wanted]
        # "Download again" writes to the same path, so two rows can share
        # one file. Deleting the old row must not take the new one's file.
        in_use = {os.path.normcase(os.path.abspath(e.filepath))
                  for e in keep if e.filepath}
        for e in self.entries:
            if e.id not in wanted:
                continue
            removed += 1
            if delete_files:
                for target in (Path(e.filepath) if e.filepath else None, e.part_path):
                    if target and os.path.normcase(os.path.abspath(target)) in in_use:
                        continue
                    if target and target.is_file():
                        try:
                            target.unlink()
                            files += 1
                        except OSError:
                            pass
        self.entries = keep
        self.save()
        return removed, files

    def mark_interrupted(self) -> list[Entry]:
        """Called at startup: anything still 'running' died with the app."""
        touched = []
        for e in self.entries:
            if e.state in ("running", "queued"):
                e.state = "paused"
                e.error = "Interrupted when the app closed"
                touched.append(e)
        if touched:
            self.save()
        return touched

    # -- queries -----------------------------------------------------------
    def filtered(self, query: str = "", state: str = "all") -> list[Entry]:
        q = query.strip().lower()
        out = []
        for e in self.entries:
            if state != "all" and e.display_state != state:
                continue
            if q and q not in e.title.lower() and q not in e.url.lower():
                continue
            out.append(e)
        return out

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for e in self.entries:
            k = e.display_state
            c[k] = c.get(k, 0) + 1
        return c
