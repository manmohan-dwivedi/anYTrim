"""The Queue page: everything currently downloading, waiting or paused."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
    QWidget,
)

from ...core.formats import human_size
from ..jobs import JobManager
from ..widgets import Divider, QueueRow, faint, progress_detail


class QueuePage(QWidget):
    reveal_asked = Signal(str, bool)      # path, select-the-file

    def __init__(self, manager: JobManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.manager = manager
        self.rows: dict[str, QueueRow] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(9)
        self.head_lab = QLabel("Nothing queued")
        self.head_lab.setObjectName("Title")
        head.addWidget(self.head_lab, 1)

        head.addWidget(faint("At once"))
        self.par_combo = QComboBox()
        for n in (1, 2, 3, 5, 10):
            self.par_combo.addItem(str(n), n)
        self.par_combo.setCurrentText(str(manager.st.max_parallel_jobs))
        self.par_combo.setToolTip("How many downloads may run simultaneously")
        self.par_combo.currentIndexChanged.connect(
            lambda _: self.manager.set_parallel_limit(self.par_combo.currentData())
        )
        head.addWidget(self.par_combo)

        for text, slot in (
            ("Pause all", self.manager.pause_all),
            ("Resume all", self.manager.resume_all),
            ("Clear finished", self.manager.clear_finished),
        ):
            b = QPushButton(text)
            b.setObjectName("Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            head.addWidget(b)

        folder = QPushButton("Open folder")
        folder.setObjectName("Ghost")
        folder.setCursor(Qt.PointingHandCursor)
        folder.clicked.connect(
            lambda: self.reveal_asked.emit(self.manager.st.download_dir, False)
        )
        head.addWidget(folder)
        lay.addLayout(head)
        lay.addWidget(Divider())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        holder = QWidget()
        holder.setObjectName("ScrollBody")
        self.list_lay = QVBoxLayout(holder)
        self.list_lay.setContentsMargins(0, 4, 0, 4)
        self.list_lay.setSpacing(10)
        self.list_lay.addStretch(1)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)

        self.empty_lab = QLabel("Fetch a link on the Download page to add something here.")
        self.empty_lab.setObjectName("Faint")
        self.empty_lab.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty_lab)

        # yt-dlp can sit alive but silent (a throttled or wedged connection).
        # Nothing fails, so no signal fires — this ticker is what notices.
        self.stall_timer = QTimer(self)
        self.stall_timer.setInterval(1000)
        self.stall_timer.timeout.connect(self._check_stalls)
        self.stall_timer.start()

        manager.added.connect(self._on_added)
        manager.changed.connect(self._on_changed)
        manager.progressed.connect(self._on_progress)
        manager.removed.connect(self._on_removed)
        manager.counts_changed.connect(self.refresh_header)

        # Rows are normally built from the 'added' signal, which has already
        # fired for anything in flight by the time a second window is
        # opened. Catch up on those, or the new window would show an empty
        # queue while downloads were plainly running.
        for jid in list(manager.jobs):
            self._on_added(jid)
        self.refresh_header()

    # ------------------------------------------------------------- rows
    def _on_added(self, jid: str) -> None:
        job = self.manager.jobs.get(jid)
        if not job or jid in self.rows:
            return
        row = QueueRow(jid, job.entry.title or job.entry.url,
                       job.entry.spec_label, job.entry.speed_mbps)
        row.pause_toggled.connect(self._toggle)
        row.cancel_asked.connect(self.manager.cancel)
        row.open_asked.connect(self._open)
        row.speed_changed.connect(self.manager.set_speed)
        row.restart_asked.connect(self.manager.restart)
        self.list_lay.insertWidget(self.list_lay.count() - 1, row)
        self.rows[jid] = row
        self._on_changed(jid)
        self.refresh_header()

    def _on_removed(self, jid: str) -> None:
        row = self.rows.pop(jid, None)
        if row:
            row.setParent(None)
            row.deleteLater()
        self.refresh_header()

    def _toggle(self, jid: str) -> None:
        job = self.manager.jobs.get(jid)
        if not job:
            return
        if job.state == "running":
            self.manager.pause(jid)
        else:
            self.manager.resume(jid)

    def _open(self, jid: str) -> None:
        job = self.manager.jobs.get(jid)
        if not job:
            return
        if job.entry.filepath and Path(job.entry.filepath).exists():
            self.reveal_asked.emit(job.entry.filepath, True)
        else:
            self.reveal_asked.emit(job.entry.out_dir or self.manager.st.download_dir,
                                   False)

    # ----------------------------------------------------------- updates
    def _on_changed(self, jid: str) -> None:
        job = self.manager.jobs.get(jid)
        row = self.rows.get(jid)
        if not job or not row:
            return
        row.set_speed_silently(job.entry.speed_mbps)
        pct = job.last.percent
        state = job.state

        if state == "running":
            if job.pausing:
                row.set_progress(pct, "Stopping…")
            elif job.cancelling:
                row.set_progress(pct, "Cancelling…")
            elif job.restarting:
                row.set_progress(
                    pct, "Reconnecting — continues from the .part file…")
            else:
                row.set_progress(pct, progress_detail(
                    job.last.downloaded, job.last.total,
                    job.last.speed, job.last.eta))
        elif state == "paused":
            done = human_size(job.entry.downloaded) if job.entry.downloaded else ""
            at = f"Paused at {pct:.1f}%" if pct is not None else "Paused"
            extra = f"  ·  {done} on disk" if done else ""
            row.set_paused(f"{at}{extra}  ·  resumes from the .part file", pct)
        elif state == "completed":
            name = Path(job.entry.filepath).name if job.entry.filepath else "finished"
            size = human_size(job.entry.filesize) if job.entry.filesize else ""
            row.set_done(f"{name}{('  ·  ' + size) if size else ''}")
        elif state == "failed":
            row.set_error(job.entry.error or "Download failed", pct)
        else:
            row.set_queued()
        self.refresh_header()

    def _on_progress(self, jid: str, prog) -> None:
        row = self.rows.get(jid)
        job = self.manager.jobs.get(jid)
        if not row or not job or job.state != "running":
            return
        if job.pausing or job.cancelling or job.restarting:
            return
        if prog.status == "finished":
            row.set_progress(100.0, "Merging / post-processing…")
        else:
            row.set_progress(prog.percent, progress_detail(
                prog.downloaded, prog.total, prog.speed, prog.eta))

    # Seconds of silence from yt-dlp before a running job is called stalled.
    STALL_AFTER = 20

    def _check_stalls(self) -> None:
        """Flag running jobs that have gone quiet, so Restart means something."""
        for jid, row in self.rows.items():
            job = self.manager.jobs.get(jid)
            if not job or job.state != "running":
                continue
            if job.pausing or job.cancelling or job.restarting:
                continue
            quiet = self.manager.stalled_for(jid)
            if quiet < self.STALL_AFTER:
                continue
            pct = job.last.percent
            got = human_size(job.last.downloaded) if job.last.downloaded else "nothing yet"
            row.set_progress(
                pct,
                f"Stalled — no data for {int(quiet)}s  ·  {got} so far  ·  "
                f"press Restart to reconnect",
                stalled=True,
            )

    def refresh_header(self) -> None:
        counts = self.manager.counts()
        self.empty_lab.setVisible(not self.rows)
        if not counts:
            self.head_lab.setText("Nothing queued")
            return
        names = {"running": "downloading", "queued": "queued", "paused": "paused",
                 "completed": "done", "failed": "failed"}
        order = ("running", "queued", "paused", "completed", "failed")
        parts = [f"{counts[k]} {names[k]}" for k in order if counts.get(k)]
        self.head_lab.setText("  ·  ".join(parts))
        self.par_combo.blockSignals(True)
        self.par_combo.setCurrentText(str(self.manager.st.max_parallel_jobs))
        self.par_combo.blockSignals(False)
