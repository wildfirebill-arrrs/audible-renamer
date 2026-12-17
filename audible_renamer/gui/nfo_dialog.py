"""Read-only preview of a generated NFO file."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class NfoPreviewDialog(QDialog):
    def __init__(self, text: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self._text = text
        self.setWindowTitle(f"NFO preview – {title}")
        self.resize(940, 720)
        layout = QVBoxLayout(self)

        self.edit = QPlainTextEdit(text)
        self.edit.setReadOnly(True)
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        font.setPointSize(9)
        self.edit.setFont(font)
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self.edit)

        row = QHBoxLayout()
        row.addStretch(1)
        self.copy_button = QPushButton("Copy to clipboard")
        self.close_button = QPushButton("Close")
        row.addWidget(self.copy_button)
        row.addWidget(self.close_button)
        layout.addLayout(row)

        self.copy_button.clicked.connect(self._copy)
        self.close_button.clicked.connect(self.accept)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._text)
