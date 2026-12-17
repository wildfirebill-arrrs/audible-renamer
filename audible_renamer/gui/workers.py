"""Background workers for long-running operations."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

Job = Callable[[Callable[[object], None]], Any]


class Worker(QThread):
    """Runs *fn* (which receives a progress callback) on a background thread."""

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, fn: Job, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401 - Qt entry point
        try:
            result = self._fn(self.progress.emit)
        except Exception as exc:  # noqa: BLE001 - report everything to the GUI
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.succeeded.emit(result)
