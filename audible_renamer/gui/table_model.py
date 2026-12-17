"""Table model showing scanned books, their match and the rename preview."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor

from ..matching import best_match
from ..models import BookMatch, LibraryBook, PlannedBook
from ..planner import build_plan

COLUMNS = ("", "Current", "Audible match", "New folder", "New files", "Status")
COL_CHECK, COL_CURRENT, COL_MATCH, COL_FOLDER, COL_FILES, COL_STATUS = range(6)

GREEN = QColor(30, 120, 60)
RED = QColor(170, 40, 40)
GRAY = QColor(120, 120, 120)
ORANGE = QColor(160, 100, 20)


@dataclass
class Row:
    match: BookMatch
    selected: bool = True
    plan: PlannedBook | None = None
    error: str = field(default="")


class BookTableModel(QAbstractTableModel):
    selection_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[Row] = []

    # -- population ------------------------------------------------------

    def set_matches(self, matches: list[BookMatch]) -> None:
        self.beginResetModel()
        self._rows = [Row(match=match) for match in matches]
        self.endResetModel()
        self.selection_changed.emit()

    def row_count(self) -> int:
        return len(self._rows)

    def row_at(self, row: int) -> Row:
        return self._rows[row]

    def rematch(self, library: list[LibraryBook]) -> None:
        """Re-run automatic matching, leaving manual choices untouched."""
        for row in self._rows:
            if row.match.manual or row.match.ignored:
                continue
            fresh = best_match(row.match.book, library)
            row.match.library_book = fresh.library_book
            row.match.score = fresh.score
            row.match.reason = fresh.reason
        if self._rows:
            self.dataChanged.emit(
                self.index(0, COL_MATCH),
                self.index(len(self._rows) - 1, COL_STATUS),
            )

    def set_match(self, row: int, library_book: LibraryBook | None) -> None:
        match = self._rows[row].match
        match.library_book = library_book
        match.manual = True
        match.score = 1.0 if library_book is not None else 0.0
        match.reason = "manual" if library_book is not None else ""
        self.dataChanged.emit(self.index(row, COL_MATCH), self.index(row, COL_STATUS))

    def set_ignored(self, row: int, ignored: bool) -> None:
        self._rows[row].match.ignored = ignored
        self.dataChanged.emit(self.index(row, COL_MATCH), self.index(row, COL_STATUS))

    def apply_external(
        self, row: int, library_book: LibraryBook, score: float, reason: str
    ) -> None:
        """Attach a match found by an online fallback source."""
        match = self._rows[row].match
        match.library_book = library_book
        match.manual = True
        match.score = score
        match.reason = reason
        self.dataChanged.emit(self.index(row, COL_MATCH), self.index(row, COL_STATUS))

    def find_row_by_folder(self, folder: str) -> int | None:
        target = os.path.normcase(os.path.normpath(folder))
        for index, row in enumerate(self._rows):
            if (
                os.path.normcase(os.path.normpath(str(row.match.book.folder)))
                == target
            ):
                return index
        return None

    # -- selection -------------------------------------------------------

    def selected_matches(self) -> list[BookMatch]:
        return [
            row.match
            for row in self._rows
            if row.selected and not row.match.ignored
        ]

    def set_all_selected(self, selected: bool) -> None:
        for row in self._rows:
            row.selected = selected
        if self._rows:
            self.dataChanged.emit(
                self.index(0, COL_CHECK), self.index(len(self._rows) - 1, COL_CHECK)
            )
        self.selection_changed.emit()

    def invert_selection(self) -> None:
        for row in self._rows:
            row.selected = not row.selected
        if self._rows:
            self.dataChanged.emit(
                self.index(0, COL_CHECK), self.index(len(self._rows) - 1, COL_CHECK)
            )
        self.selection_changed.emit()

    # -- previews --------------------------------------------------------

    def refresh_plans(self, **options) -> None:
        for row in self._rows:
            row.error = ""
            try:
                row.plan = build_plan(row.match, **options)
            except Exception as exc:  # noqa: BLE001 - keep the table alive
                row.plan = None
                row.error = str(exc)
        if self._rows:
            self.dataChanged.emit(
                self.index(0, COL_FOLDER),
                self.index(len(self._rows) - 1, COL_STATUS),
            )

    # -- Qt model API ----------------------------------------------------

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        return None

    def flags(self, index: QModelIndex):
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == COL_CHECK:
            flags |= Qt.ItemIsUserCheckable
        return flags

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        column = index.column()
        plan = row.plan
        match = row.match

        if role == Qt.CheckStateRole and column == COL_CHECK:
            return Qt.Checked if row.selected else Qt.Unchecked

        if role == Qt.DisplayRole:
            if column == COL_CURRENT:
                count = len(match.book.audio_files)
                suffix = f" ({count} files)" if count != 1 else ""
                return f"{match.book.folder.name}{suffix}"
            if column == COL_MATCH:
                if match.ignored:
                    return "Ignored"
                if match.library_book is None:
                    return "No match – uses embedded tags"
                label = f"{match.library_book.title} – {match.library_book.author}"
                if match.library_book.source:
                    return f"{label} ({match.library_book.source})"
                if match.manual:
                    return f"{label} (manual)"
                return f"{label} ({match.score:.0%})"
            if column == COL_FOLDER:
                if plan and plan.folder_op and not plan.folder_op.is_noop:
                    return plan.folder_op.dst.name
                return ""
            if column == COL_FILES:
                if not plan:
                    return ""
                names = [op.dst.name for op in plan.file_ops]
                names += [
                    f"{created.path.name} (NFO)" for created in plan.created_files
                ]
                if not names:
                    return ""
                if len(names) <= 2:
                    return "\n".join(names)
                return "\n".join(names[:2] + [f"… +{len(names) - 2} more"])
            if column == COL_STATUS:
                if row.error:
                    return row.error
                return plan.status if plan else ""
            return ""

        if role == Qt.ToolTipRole:
            if column == COL_MATCH and match.reason:
                return f"Match reason: {match.reason}"
            if column == COL_STATUS and plan and plan.problems:
                return "\n".join(plan.problems)
            if column == COL_FILES and plan:
                return "\n".join(op.dst.name for op in plan.file_ops)
            return None

        if role == Qt.ForegroundRole:
            if column == COL_STATUS:
                if row.error or (plan and plan.problems):
                    return RED
                if plan and not plan.has_work:
                    return GRAY
                if plan and plan.has_work:
                    return GREEN
            if column == COL_MATCH:
                if match.ignored:
                    return GRAY
                if match.library_book is None:
                    return ORANGE
                if match.manual or match.score >= 0.75:
                    return GREEN
                if match.score >= 0.6:
                    return ORANGE
                return RED
            return None
        return None

    def setData(self, index: QModelIndex, value, role=Qt.EditRole) -> bool:  # noqa: N802
        if role == Qt.CheckStateRole and index.column() == COL_CHECK:
            self._rows[index.row()].selected = Qt.CheckState(value) == Qt.Checked
            self.dataChanged.emit(index, index, [role])
            self.selection_changed.emit()
            return True
        return False
