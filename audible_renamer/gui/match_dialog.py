"""Dialog to pick the right match for one scanned folder, across sources."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..matching import search_library
from ..models import LibraryBook, ScannedBook

AUDIBLE_LABEL = "Audible library"


class MatchDialog(QDialog):
    """Search and choose a match from Audible, Libex, Google Books, …"""

    def __init__(
        self,
        book: ScannedBook,
        library: list[LibraryBook],
        current: LibraryBook | None = None,
        online_candidates: list[tuple[LibraryBook, float, str]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._library = library
        self._online = online_candidates or []
        self._filtered: list[LibraryBook] = []
        self._current_asin = current.asin if current is not None else ""
        self.use_tags = False
        self.setWindowTitle("Choose match")
        self.resize(700, 540)
        self._build_ui(book)
        self._populate_sources()
        self._populate("")

    def _build_ui(self, book: ScannedBook) -> None:
        layout = QVBoxLayout(self)
        label = QLabel(f"Choose the match for:\n<b>{book.folder.name}</b>")
        label.setWordWrap(True)
        layout.addWidget(label)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by title, author, series or ASIN…")
        layout.addWidget(self.search_edit)

        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("Source"))
        self.source_combo = QComboBox()
        source_row.addWidget(self.source_combo, 1)
        layout.addLayout(source_row)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget, 1)

        self.empty_label = QLabel(
            "No matches found. Fetch or import your Audible library, enable "
            "online sources under Sources…, or use the embedded tags."
        )
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)

        buttons = QHBoxLayout()
        self.tags_button = QPushButton("Use embedded tags")
        self.ok_button = QPushButton("Use selected match")
        self.ok_button.setDefault(True)
        self.cancel_button = QPushButton("Cancel")
        buttons.addWidget(self.tags_button)
        buttons.addStretch(1)
        buttons.addWidget(self.ok_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

        self.search_edit.textChanged.connect(self._populate)
        self.source_combo.currentIndexChanged.connect(
            lambda _index: self._populate(self.search_edit.text())
        )
        self.list_widget.itemDoubleClicked.connect(lambda _item: self.accept())
        self.tags_button.clicked.connect(self._use_tags)
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)

    def _populate_sources(self) -> None:
        self.source_combo.addItem("All sources", None)
        if self._library:
            self.source_combo.addItem(
                f"{AUDIBLE_LABEL} ({len(self._library)})", AUDIBLE_LABEL
            )
        counts: dict[str, int] = {}
        for candidate, _score, _reason in self._online:
            name = candidate.source or AUDIBLE_LABEL
            counts[name] = counts.get(name, 0) + 1
        for name, count in counts.items():
            self.source_combo.addItem(f"{name} ({count})", name)

    def _pool(self) -> list[LibraryBook]:
        chosen = self.source_combo.currentData()
        pool = list(self._library)
        pool.extend(candidate for candidate, _score, _reason in self._online)
        if chosen:
            pool = [entry for entry in pool if (entry.source or AUDIBLE_LABEL) == chosen]
        return pool

    def _populate(self, query: str) -> None:
        self._filtered = search_library(query, self._pool(), limit=300)
        self.list_widget.clear()
        for entry in self._filtered:
            text = entry.title
            if entry.subtitle:
                text += f": {entry.subtitle}"
            if entry.author:
                text += f"  –  {entry.author}"
            if entry.series_title:
                text += f"  [{entry.series_title}"
                if entry.series_sequence:
                    text += f" #{entry.series_sequence}"
                text += "]"
            label = entry.source or AUDIBLE_LABEL
            item = QListWidgetItem(f"[{label}]  {text}")
            item.setToolTip(f"ASIN: {entry.asin}\nNarrator: {entry.narrator}")
            self.list_widget.addItem(item)
            if entry.asin and entry.asin == self._current_asin:
                item.setSelected(True)
                self.list_widget.setCurrentItem(item)
        self.empty_label.setVisible(not self._filtered)

    def _use_tags(self) -> None:
        self.use_tags = True
        self.accept()

    def selected_book(self) -> LibraryBook | None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._filtered):
            return self._filtered[row]
        return None
