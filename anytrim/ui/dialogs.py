"""Modal dialogs: exact format picking, and delete confirmation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

from ..core import formats as fm
from ..core.formats import FormatChoice
from ..core.probe import MediaInfo
from .widgets import FormatTable, SegmentedControl, section_label


class FormatPickerDialog(QDialog):
    """Pick exact video/audio stream ids for one video."""

    def __init__(self, info: MediaInfo, choice: FormatChoice,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.info = info
        self.choice = choice.copy()
        self.setWindowTitle("Choose exact formats")
        self.setMinimumSize(880, 620)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(13)

        title = QLabel(info.title)
        title.setObjectName("Title")
        title.setWordWrap(True)
        lay.addWidget(title)
        sub = QLabel(f"{info.uploader}  ·  {info.duration_label}")
        sub.setObjectName("Faint")
        lay.addWidget(sub)

        self.mode_seg = SegmentedControl(fm.MODES)
        self.mode_seg.set_value(self.choice.mode)
        self.mode_seg.changed.connect(self._on_mode)
        lay.addWidget(self.mode_seg)

        self.vlabel = section_label("Video")
        lay.addWidget(self.vlabel)
        self.vtable = FormatTable("video")
        self.vtable.load(fm.video_formats(info.formats, include_muxed=False))
        lay.addWidget(self.vtable, 3)

        self.alabel = section_label("Audio")
        lay.addWidget(self.alabel)
        self.atable = FormatTable("audio")
        self.atable.load([f for f in fm.audio_formats(info.formats) if not f.is_drc]
                         or fm.audio_formats(info.formats))
        lay.addWidget(self.atable, 2)

        if self.choice.video_id:
            self.vtable.select_format_id(self.choice.video_id)
        if self.choice.audio_id:
            self.atable.select_format_id(self.choice.audio_id)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self
        )
        buttons.button(QDialogButtonBox.Ok).setText("Use these formats")
        buttons.button(QDialogButtonBox.Ok).setObjectName("Primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._on_mode(self.choice.mode)

    def _on_mode(self, mode: str) -> None:
        show_v = mode in ("both", "video")
        show_a = mode in ("both", "audio")
        self.vlabel.setVisible(show_v)
        self.vtable.setVisible(show_v)
        self.alabel.setVisible(show_a)
        self.atable.setVisible(show_a)

    def result_choice(self) -> FormatChoice:
        mode = self.mode_seg.value()
        v = self.vtable.selected_format() if mode in ("both", "video") else None
        a = self.atable.selected_format() if mode in ("both", "audio") else None

        bits = []
        if v:
            bits.append(f"{v.resolution}{v.fps_label if v.fps else ''} {v.vcodec_label}")
        if a:
            bits.append(f"{a.acodec_label} {a.audio_bitrate_label}")

        return FormatChoice(
            mode=mode,
            kind="exact",
            video_id=v.format_id if v else "",
            audio_id=a.format_id if a else "",
            label=" · ".join(bits) or "exact formats",
        )


class DeleteDialog(QDialog):
    """IDM-style: remove the history entry, and optionally the file too."""

    def __init__(self, entries: list, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Delete")
        self.setMinimumWidth(500)

        # Count BOTH finished files and the .part files left by interrupted
        # downloads. Counting only finished files left the checkbox disabled
        # for paused or failed items that still had gigabytes on disk.
        finished = sum(1 for e in entries if e.file_exists)
        parts = sum(1 for e in entries if e.part_path is not None)
        on_disk = finished + parts
        count = len(entries)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(13)

        what = "1 item" if count == 1 else f"{count} items"
        head = QLabel(f"Remove {what} from history?")
        head.setObjectName("Title")
        lay.addWidget(head)

        if on_disk:
            bits = []
            if finished:
                bits.append(f"{finished} downloaded file{'s' if finished != 1 else ''}")
            if parts:
                bits.append(f"{parts} partial .part file{'s' if parts != 1 else ''}")
            note = "On disk right now: " + " and ".join(bits) + "."
        else:
            note = "Nothing from this selection is on disk any more."
        sub = QLabel(note + "\nRemoving the history entry on its own never "
                             "touches your files.")
        sub.setObjectName("Faint")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        # Always tickable. Disabling it when the scan found nothing meant a
        # user who knew a file was there (sidecar .webp/.info.json, a file
        # moved since, a path we failed to record) had no way to ask for it
        # to be cleaned up. With nothing on disk it is simply a no-op.
        self.also_files = QCheckBox(
            f"Also delete those files from disk ({on_disk} found)"
            if on_disk else "Also delete any files found on disk (none found)"
        )
        lay.addWidget(self.also_files)

        warn = QLabel("Deleting files cannot be undone.")
        warn.setObjectName("StatErr")
        warn.setVisible(False)
        self.also_files.toggled.connect(warn.setVisible)
        lay.addWidget(warn)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Remove")
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        for b in (cancel, ok):
            b.setCursor(Qt.PointingHandCursor)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)

    @property
    def delete_files(self) -> bool:
        return self.also_files.isChecked()
