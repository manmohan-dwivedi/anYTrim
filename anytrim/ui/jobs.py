"""Download queue: scheduling, pause/resume, live speed changes.

Every job is backed by a history Entry, so the queue and the history page
are two views of the same records rather than two parallel lists that can
drift apart.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from ..core import device
from ..core.downloader import DownloadResult, Progress, folder_error
from ..core.history import Entry, History
from ..core.jobs import clip_output_path, clip_paths, request_for, run_entry
from ..core.settings import Settings
from ..core.tools import Toolchain

# clip_paths / clip_output_path / request_for live in core.jobs so the CLI
# can reach them without importing Qt. Re-exported here for callers that
# already import them from this module.
__all__ = ["clip_paths", "clip_output_path", "request_for",
           "DownloadWorker", "Job", "JobManager"]


class DownloadWorker(QThread):
    """Runs one entry on a worker thread and reports back through signals.

    The actual work lives in :func:`anytrim.core.jobs.run_entry`; this is
    only the Qt wrapper around it.
    """

    tick = Signal(str, object)      # entry id, Progress
    done = Signal(str, object)      # entry id, DownloadResult

    def __init__(self, job_id: str, tools: Toolchain, st: Settings,
                 entry: Entry, stop_event: threading.Event):
        super().__init__()
        self.job_id = job_id
        self.tools, self.st, self.entry = tools, st, entry
        self.stop_event = stop_event

    def run(self) -> None:
        try:
            res = run_entry(
                self.tools, self.st, self.entry,
                on_progress=lambda p: self.tick.emit(self.job_id, p),
                stop_event=self.stop_event,
            )
        except OSError as exc:
            res = DownloadResult(False, -1, "", folder_error(exc))
        except Exception as exc:                        # noqa: BLE001
            res = DownloadResult(False, -1, "", f"{type(exc).__name__}: {exc}")
        self.done.emit(self.job_id, res)


@dataclass
class Job:
    entry: Entry
    worker: DownloadWorker | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    pausing: bool = False
    cancelling: bool = False
    restarting: bool = False        # stop then immediately start again
    last: Progress = field(default_factory=Progress)
    last_tick: float = 0.0          # when progress last arrived (stall check)
    started_at: float = 0.0

    @property
    def id(self) -> str:
        return self.entry.id

    @property
    def state(self) -> str:
        return self.entry.state


class JobManager(QObject):
    """Owns the live queue. Emits per-job signals the pages render from."""

    added = Signal(str)
    changed = Signal(str)           # state / metadata changed
    progressed = Signal(str, object)
    removed = Signal(str)
    counts_changed = Signal()

    def __init__(self, tools: Toolchain, st: Settings, history: History):
        super().__init__()
        self.tools, self.st, self.history = tools, st, history
        self.jobs: dict[str, Job] = {}

    # ------------------------------------------------------------ adding
    def enqueue(self, entry: Entry, autostart: bool = True) -> Job:
        if entry.id not in {e.id for e in self.history.entries}:
            self.history.add(entry)
        entry.state = "queued" if autostart else "paused"
        self.history.save()

        job = Job(entry=entry)
        self.jobs[entry.id] = job
        self.added.emit(entry.id)
        self.counts_changed.emit()
        if autostart:
            self.pump()
        return job

    def adopt(self, entry: Entry) -> Job:
        """Put an existing history entry back under management, paused."""
        job = self.jobs.get(entry.id)
        if job:
            return job
        job = Job(entry=entry)
        self.jobs[entry.id] = job
        self.added.emit(entry.id)
        self.counts_changed.emit()
        return job

    # --------------------------------------------------------- scheduling
    def active_count(self) -> int:
        return sum(1 for j in self.jobs.values() if j.state == "running")

    def pump(self) -> None:
        limit = max(1, int(self.st.max_parallel_jobs))
        # A render already uses every core, so running more at once only
        # slows each one down; downloads are not limited by this.
        renders = device.profile_for(self.st.custom_mode,
                                       device.cached()).renders
        for job in list(self.jobs.values()):
            if self.active_count() >= limit:
                return
            if job.state != "queued":
                continue
            if job.entry.vertical and sum(
                    1 for j in self.jobs.values()
                    if j.state == "running" and j.entry.vertical) >= renders:
                continue
            self._start(job)

    def _start(self, job: Job) -> None:
        job.entry.state = "running"
        job.entry.error = ""
        job.pausing = job.cancelling = job.restarting = False
        job.stop_event = threading.Event()
        job.started_at = _now()
        job.last_tick = _now()
        self.history.save()

        worker = DownloadWorker(
            job.id, self.tools, self.st, job.entry, job.stop_event
        )
        worker.tick.connect(self._on_tick)
        worker.done.connect(self._on_done)
        job.worker = worker
        worker.start()
        self.changed.emit(job.id)
        self.counts_changed.emit()

    # ------------------------------------------------------------ signals
    def _on_tick(self, jid: str, prog: Progress) -> None:
        job = self.jobs.get(jid)
        if not job or job.state != "running":
            return
        job.last = prog
        job.last_tick = _now()
        job.entry.downloaded = prog.downloaded
        if prog.total:
            job.entry.filesize = prog.total
        self.progressed.emit(jid, prog)

    def _on_done(self, jid: str, res: DownloadResult) -> None:
        job = self.jobs.get(jid)
        if not job:
            return
        job.worker = None

        # ORDER MATTERS. Cancel and pause must be checked BEFORE restart.
        # A restart (from a speed change) stops yt-dlp and waits for this
        # callback to start it again. If the user presses Pause or Cancel
        # during that window, they have to win -- checking `restarting`
        # first would relaunch the download and silently drop their click,
        # which looked exactly like a stuck, unstoppable job.
        if job.cancelling:
            job.entry.state = "cancelled"
            job.entry.finished_at = _now()
            self.history.save()
            self.jobs.pop(jid, None)
            self.removed.emit(jid)
            self.counts_changed.emit()
            self.pump()
            return

        if job.pausing:
            job.entry.state = "paused"
            self.history.save()
            self.changed.emit(jid)
            self.counts_changed.emit()
            self.pump()
            return

        if job.restarting:
            # A setting changed mid-download (usually the speed cap), or the
            # user asked for a restart because it stalled. The .part file
            # means this costs a reconnect, not a re-download.
            job.restarting = False
            self._start(job)
            return

        if res.ok:
            job.entry.state = "completed"
            job.entry.filepath = res.filepath or job.entry.filepath
            job.entry.finished_at = _now()
            job.entry.error = ""
            try:
                if job.entry.filepath and Path(job.entry.filepath).is_file():
                    job.entry.filesize = Path(job.entry.filepath).stat().st_size
            except OSError:
                pass
        else:
            job.entry.state = "failed"
            job.entry.error = res.error or "Download failed"
            job.entry.finished_at = _now()

        self.history.save()
        self.changed.emit(jid)
        self.counts_changed.emit()
        self.pump()

    # ------------------------------------------------------------ controls
    def pause(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if not job:
            return
        if job.state == "running":
            # Abandon any restart that was in flight, so a pause pressed
            # during "applying new speed cap" is not undone by it.
            job.restarting = False
            job.pausing = True
            job.stop_event.set()
            self.changed.emit(jid)
        elif job.state == "queued":
            job.entry.state = "paused"
            self.history.save()
            self.changed.emit(jid)
            self.counts_changed.emit()

    def resume(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if job and job.state in ("paused", "failed"):
            job.entry.state = "queued"
            self.history.save()
            self.changed.emit(jid)
            self.pump()

    def cancel(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if not job:
            return
        if job.state == "running":
            job.restarting = False      # cancel outranks a pending restart
            job.pausing = False
            job.cancelling = True
            job.stop_event.set()
            self.changed.emit(jid)
        else:
            job.entry.state = "cancelled"
            job.entry.finished_at = _now()
            self.history.save()
            self.jobs.pop(jid, None)
            self.removed.emit(jid)
            self.counts_changed.emit()
            self.pump()

    def restart(self, jid: str) -> None:
        """Force a fresh yt-dlp process for this job.

        The escape hatch for a download that has gone quiet: yt-dlp is still
        alive so nothing has "failed", but no bytes are arriving. Restarting
        reconnects and resumes from the .part.
        """
        job = self.jobs.get(jid)
        if not job:
            return
        if job.state == "running":
            job.pausing = job.cancelling = False
            job.restarting = True
            job.stop_event.set()
            self.changed.emit(jid)
        elif job.state in ("paused", "failed", "cancelled"):
            self.resume(jid)

    def stalled_for(self, jid: str) -> float:
        """Seconds since this running job last reported progress."""
        job = self.jobs.get(jid)
        if not job or job.state != "running" or not job.last_tick:
            return 0.0
        return max(0.0, _now() - job.last_tick)

    def set_speed(self, jid: str, mbps: float) -> None:
        """Change a link's cap, even while it is downloading."""
        job = self.jobs.get(jid)
        if not job:
            return
        job.entry.speed_mbps = max(0.0, float(mbps))
        self.history.save()
        if job.state == "running":
            # --limit-rate is fixed for the life of a yt-dlp process, so the
            # only way to apply a new cap is to restart it. Resume makes that
            # cheap: it continues from the .part instead of starting over.
            job.restarting = True
            job.stop_event.set()
        self.changed.emit(jid)

    def set_parallel_limit(self, n: int) -> None:
        self.st.max_parallel_jobs = max(1, int(n))
        self.st.save()
        self.pump()

    def pause_all(self) -> None:
        for jid, job in list(self.jobs.items()):
            if job.state == "running":
                self.pause(jid)
            elif job.state == "queued":
                job.entry.state = "paused"
                self.changed.emit(jid)
        self.history.save()
        self.counts_changed.emit()

    def resume_all(self) -> None:
        for jid, job in list(self.jobs.items()):
            if job.state in ("paused", "failed"):
                job.entry.state = "queued"
        self.history.save()
        for jid in self.jobs:
            self.changed.emit(jid)
        self.counts_changed.emit()
        self.pump()

    def clear_finished(self) -> None:
        for jid, job in list(self.jobs.items()):
            if job.state in ("completed", "failed", "cancelled"):
                self.jobs.pop(jid, None)
                self.removed.emit(jid)
        self.counts_changed.emit()

    def shutdown(self, wait_ms: int = 4000) -> None:
        live = [j for j in self.jobs.values() if j.state == "running"]
        for job in live:
            job.pausing = True          # keep the .part, mark resumable
            job.entry.state = "paused"
            job.stop_event.set()
        for job in live:
            if job.worker:
                job.worker.wait(wait_ms)
        self.history.save()

    def counts(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for j in self.jobs.values():
            c[j.state] = c.get(j.state, 0) + 1
        return c


def _now() -> float:
    return time.time()
