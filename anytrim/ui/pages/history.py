"""The History page.

Keeps a record of everything ever downloaded, including items whose file has
since been deleted — so you can re-download later with the same settings, or
tweak them first. File operations (open, reveal, delete) run from here.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ...core.history import Entry, History
from ..dialogs import DeleteDialog
from ..widgets import Divider, faint

HEADERS = ["", "Status", "Title", "Type", "Length", "Quality", "Size",
           "When", "Folder"]
(COL_PICK, COL_STATE, COL_TITLE, COL_TYPE, COL_LEN, COL_SPEC, COL_SIZE,
 COL_WHEN, COL_WHERE) = range(len(HEADERS))

STATE_LABELS = {
    "completed": "Done",
    "missing": "File missing",
    "failed": "Failed",
    "paused": "Paused",
    "queued": "Queued",
    "running": "Downloading",
    "cancelled": "Cancelled",
}


class HistoryPage(QWidget):
    redownload_asked = Signal(object)     # list[Entry]
    edit_asked = Signal(str)              # url -> Download page
    clip_asked = Signal(str, str)         # filepath, title -> Clips page
    reveal_asked = Signal(str, bool)
    open_file_asked = Signal(str)
    changed = Signal()                    # history mutated -> refresh counts

    def __init__(self, history: History, manager=None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.history = history
        self.manager = manager            # so deletes can clear the queue too
        self._colors: dict[str, QColor] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(9)
        self.head_lab = QLabel("History")
        self.head_lab.setObjectName("Title")
        head.addWidget(self.head_lab, 0)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title or URL…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.reload())
        head.addWidget(self.search, 1)

        self.filter = QComboBox()
        for key, label in (("all", "All"), ("completed", "Done"),
                           ("missing", "File missing"), ("failed", "Failed"),
                           ("paused", "Paused"), ("cancelled", "Cancelled")):
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(lambda _: self.reload())
        head.addWidget(self.filter)

        self.all_btn = QPushButton("Tick all")
        self.all_btn.setObjectName("Ghost")
        self.all_btn.setCursor(Qt.PointingHandCursor)
        self.all_btn.clicked.connect(lambda: self._tick_all(True))
        head.addWidget(self.all_btn)

        self.none_btn = QPushButton("Clear ticks")
        self.none_btn.setObjectName("Ghost")
        self.none_btn.setCursor(Qt.PointingHandCursor)
        self.none_btn.clicked.connect(lambda: self._tick_all(False))
        head.addWidget(self.none_btn)
        lay.addLayout(head)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.buttons: dict[str, QPushButton] = {}
        for key, text, slot in (
            ("open", "Open file", self._open_file),
            ("reveal", "Show in folder", self._reveal),
            ("clip", "Create clips", self._clips),
            ("copy", "Copy link", self._copy_link),
            ("again", "Download again", self._again),
            ("edit", "Edit && download", self._edit),
            ("delete", "Delete…", self._delete),
        ):
            b = QPushButton(text)
            b.setObjectName("Danger" if key == "delete" else "Ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.setEnabled(False)
            b.clicked.connect(slot)
            self.buttons[key] = b
            if key == "delete":
                bar.addSpacing(18)
            bar.addWidget(b)
        bar.addStretch(1)
        self.sel_lab = faint("")
        bar.addWidget(self.sel_lab)
        lay.addLayout(bar)
        # A history file that was set aside, or a save that failed.
        self.note_lab = QLabel("")
        self.note_lab.setObjectName("StatWarn")
        self.note_lab.setWordWrap(True)
        self.note_lab.hide()
        lay.addWidget(self.note_lab)
        lay.addWidget(Divider())

        self.table = QTableWidget()
        self.table.setColumnCount(len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.doubleClicked.connect(lambda _: self._open_file())
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(len(HEADERS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(COL_TITLE, QHeaderView.Stretch)
        hh.setHighlightSections(False)
        lay.addWidget(self.table, 1)

        QShortcut(QKeySequence.SelectAll, self.table,
                  activated=lambda: self._tick_all(True),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.Delete, self.table, activated=self._delete,
                  context=Qt.WidgetWithChildrenShortcut)

        self.empty_lab = QLabel("Nothing here yet.")
        self.empty_lab.setObjectName("Faint")
        self.empty_lab.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty_lab)

        self.reload()

    # ------------------------------------------------------------ theming
    def set_palette(self, p) -> None:
        self._colors = {
            "completed": QColor(p.success), "missing": QColor(p.warning),
            "paused": QColor(p.warning), "failed": QColor(p.danger),
            "running": QColor(p.accent), "queued": QColor(p.muted),
            "cancelled": QColor(p.faint),
        }
        self.reload()

    # ------------------------------------------------------------ loading
    def reload(self) -> None:
        # Both the highlight and the tick boxes have to survive a rebuild:
        # reload() runs on every job state change, and losing the selection
        # mid-way made group actions feel broken.
        keep_sel = {e.id for e in self._highlighted()}
        keep_tick = self._ticked_ids()
        h = self.history
        note = h.load_note or (f"History could not be saved: {h.save_error}"
                               if h.save_error else "")
        self.note_lab.setText(note)
        self.note_lab.setVisible(bool(note))

        rows = self.history.filtered(self.search.text(), self.filter.currentData())
        t = self.table
        t.blockSignals(True)
        t.setRowCount(0)
        for i, e in enumerate(rows):
            t.insertRow(i)
            state = e.display_state

            pick = QTableWidgetItem()
            pick.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled
                          | Qt.ItemIsSelectable)
            pick.setCheckState(Qt.Checked if e.id in keep_tick else Qt.Unchecked)
            pick.setData(Qt.UserRole, e.id)
            t.setItem(i, COL_PICK, pick)

            cells = [
                # "Downloading" was shown for local cuts and renders too.
                ("Rendering" if e.vertical else
                 "Cutting" if e.kind == "clip_local" else "Downloading")
                if state == "running" else STATE_LABELS.get(state, state),
                e.title or e.url,
                e.type_label,
                e.length_label,
                e.quality_label,
                e.size_label,
                e.age_label(),
                str(Path(e.out_dir).name or e.out_dir) if e.out_dir else "—",
            ]
            for offset, text in enumerate(cells):
                c = COL_STATE + offset
                item = QTableWidgetItem(str(text))
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if c == COL_STATE:
                    tint = self._colors.get(state)
                    if tint is not None:
                        item.setForeground(tint)
                if c == COL_TITLE:
                    item.setToolTip(
                        f"{e.title}\n{e.url}\n{e.filepath or '(no file)'}"
                        + (f"\n{e.error}" if e.error else "")
                    )
                t.setItem(i, c, item)
        t.blockSignals(False)

        if keep_sel:
            sm, model = t.selectionModel(), t.model()
            for r in range(t.rowCount()):
                cell = t.item(r, COL_PICK)
                if cell and cell.data(Qt.UserRole) in keep_sel:
                    sm.select(model.index(r, 0),
                              QItemSelectionModel.Select | QItemSelectionModel.Rows)

        total = len(self.history.entries)
        counts = self.history.counts()
        bits = [f"{total} item{'s' if total != 1 else ''}"]
        if counts.get("missing"):
            bits.append(f"{counts['missing']} missing")
        if self.history.save_error:
            # Otherwise the list looks saved on screen and is not on disk.
            bits.append("NOT BEING SAVED — see the log")
        self.head_lab.setText(
            "History  ·  " + "  ·  ".join(bits) if total else "History"
        )
        self.empty_lab.setVisible(not rows)
        self._on_selection()

    # ---------------------------------------------------------- selection
    def _entry_at(self, row: int) -> Entry | None:
        item = self.table.item(row, COL_PICK)
        return self.history.get(item.data(Qt.UserRole)) if item else None

    def _ticked_ids(self) -> set[str]:
        out = set()
        for r in range(self.table.rowCount()):
            item = self.table.item(r, COL_PICK)
            if item and item.checkState() == Qt.Checked:
                out.add(item.data(Qt.UserRole))
        return out

    def _highlighted(self) -> list[Entry]:
        out = []
        for ix in self.table.selectionModel().selectedRows():
            e = self._entry_at(ix.row())
            if e:
                out.append(e)
        return out

    def selected_entries(self) -> list[Entry]:
        """Ticked rows win; otherwise whatever is highlighted."""
        ticked = self._ticked_ids()
        if ticked:
            return [e for e in self.history.entries if e.id in ticked]
        return self._highlighted()

    def _tick_all(self, on: bool) -> None:
        t = self.table
        t.blockSignals(True)
        for r in range(t.rowCount()):
            item = t.item(r, COL_PICK)
            if item:
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)
        t.blockSignals(False)
        self._on_selection()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == COL_PICK:
            self._on_selection()

    def _on_selection(self) -> None:
        sel = self.selected_entries()
        one = len(sel) == 1
        any_sel = bool(sel)
        has_file = any(e.file_exists for e in sel)

        self.buttons["open"].setEnabled(one and sel[0].file_exists)
        self.buttons["clip"].setEnabled(one and sel[0].file_exists)
        self.buttons["reveal"].setEnabled(has_file or (one and bool(sel[0].out_dir)))
        self.buttons["copy"].setEnabled(any_sel)
        self.buttons["again"].setEnabled(any_sel)
        self.buttons["edit"].setEnabled(one)
        self.buttons["delete"].setEnabled(any_sel)

        if not sel:
            self.sel_lab.setText("")
            return
        how = "ticked" if self._ticked_ids() else "selected"
        missing = sum(1 for e in sel if e.is_missing)
        txt = f"{len(sel)} {how}"
        if missing:
            txt += f"  ·  {missing} with no file on disk"
        self.sel_lab.setText(txt)

    def _menu(self, pos) -> None:
        if not self.selected_entries():
            return
        m = QMenu(self)
        for key, text in (("open", "Open file"), ("reveal", "Show in folder"),
                          ("clip", "Create clips"), ("copy", "Copy link"),
                          ("again", "Download again"),
                          ("edit", "Edit && download"), ("delete", "Delete…")):
            act = m.addAction(text)
            act.setEnabled(self.buttons[key].isEnabled())
            act.triggered.connect(self.buttons[key].click)
            if key in ("clip", "edit"):
                m.addSeparator()
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ actions
    def _open_file(self) -> None:
        sel = self.selected_entries()
        if len(sel) == 1 and sel[0].file_exists:
            self.open_file_asked.emit(sel[0].filepath)

    def _reveal(self) -> None:
        sel = self.selected_entries()
        if not sel:
            return
        e = next((x for x in sel if x.file_exists), sel[0])
        if e.file_exists:
            self.reveal_asked.emit(e.filepath, True)
        elif e.out_dir:
            self.reveal_asked.emit(e.out_dir, False)

    def _clips(self) -> None:
        sel = self.selected_entries()
        if len(sel) == 1 and sel[0].file_exists:
            self.clip_asked.emit(sel[0].filepath, sel[0].title)

    def _copy_link(self) -> None:
        sel = self.selected_entries()
        if sel:
            cb = QGuiApplication.clipboard()
            if cb:
                cb.setText("\n".join(e.url for e in sel))
                self.sel_lab.setText(f"Copied {len(sel)} link(s)")

    def _again(self) -> None:
        sel = self.selected_entries()
        if sel:
            self.redownload_asked.emit(sel)

    def _edit(self) -> None:
        sel = self.selected_entries()
        if len(sel) == 1:
            self.edit_asked.emit(sel[0].url)

    def _delete(self) -> None:
        sel = self.selected_entries()
        if not sel:
            return
        dlg = DeleteDialog(sel, self)
        if dlg.exec() != DeleteDialog.Accepted:
            return

        ids = [e.id for e in sel]
        # An entry can still be live in the queue. Drop those jobs first, or
        # the queue would keep showing (and downloading) something that no
        # longer exists in history.
        stopped = 0
        if self.manager is not None:
            for jid in ids:
                if jid in self.manager.jobs:
                    self.manager.cancel(jid)
                    stopped += 1

        removed, files = self.history.remove(ids, delete_files=dlg.delete_files)
        self.reload()
        self.changed.emit()

        msg = f"Removed {removed} from history"
        if stopped:
            msg += f", stopped {stopped} in the queue"
        if dlg.delete_files:
            msg += f", deleted {files} file(s)"
        self.sel_lab.setText(msg)
