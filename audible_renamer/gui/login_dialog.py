"""Sign-in dialog for Audible / Amazon accounts.

The ``audible`` library asks for OTP / CVF / CAPTCHA / approval interactively
via callbacks.  Those callbacks run on the worker thread, so they are bridged
back to this dialog and block until the user provides an answer.
"""

from __future__ import annotations

import threading
import webbrowser

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..audible_service import MARKETPLACES, AudibleService, LoginCancelled
from .workers import Worker


class LoginBridge(QObject):
    """Thread-safe request/response channel for the login callbacks."""

    prompt_requested = Signal(str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._value = ""
        self.cancelled = False

    def request(self, kind: str, message: str) -> str:
        if self.cancelled:
            raise LoginCancelled()
        with self._lock:
            self._event.clear()
            self._value = ""
        self.prompt_requested.emit(kind, message)
        while not self._event.wait(0.1):
            if self.cancelled:
                raise LoginCancelled()
        if self.cancelled:
            raise LoginCancelled()
        return self._value

    def provide(self, value: str) -> None:
        with self._lock:
            self._value = value
            self._event.set()

    def cancel(self) -> None:
        self.cancelled = True
        self._event.set()


class LoginDialog(QDialog):
    """Collect Amazon credentials and drive ``AudibleService.login``."""

    def __init__(self, service: AudibleService, parent=None) -> None:
        super().__init__(parent)
        self.service = service
        self.auth = None
        self._worker: Worker | None = None
        self._bridge: LoginBridge | None = None
        self._cancel_requested = False
        self._last_prompt_kind = ""
        self.setWindowTitle("Sign in to Audible")
        self.setMinimumWidth(480)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Sign in with your Amazon account. Your credentials go straight to "
            "Amazon; this app only stores the resulting device registration "
            "locally in your app data folder."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.market_combo = QComboBox()
        for label, code in MARKETPLACES.items():
            self.market_combo.addItem(label, code)
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("you@example.com")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        form.addRow("Marketplace", self.market_combo)
        form.addRow("Amazon email", self.email_edit)
        form.addRow("Password", self.password_edit)
        layout.addLayout(form)

        self.legacy_check = QCheckBox("Legacy Audible username (pre-Amazon account)")
        layout.addWidget(self.legacy_check)

        self.prompt_label = QLabel()
        self.prompt_label.setWordWrap(True)
        self.prompt_label.hide()
        layout.addWidget(self.prompt_label)

        prompt_row = QHBoxLayout()
        self.prompt_edit = QLineEdit()
        self.prompt_edit.hide()
        self.prompt_button = QPushButton("Submit")
        self.prompt_button.hide()
        prompt_row.addWidget(self.prompt_edit, 1)
        prompt_row.addWidget(self.prompt_button)
        layout.addLayout(prompt_row)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.sign_in_button = QPushButton("Sign in")
        self.sign_in_button.setDefault(True)
        self.cancel_button = QPushButton("Cancel")
        buttons.addWidget(self.sign_in_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

        self.sign_in_button.clicked.connect(self._start_login)
        self.cancel_button.clicked.connect(self.reject)
        self.prompt_button.clicked.connect(self._submit_prompt)
        self.prompt_edit.returnPressed.connect(self._submit_prompt)

    # -- login flow ------------------------------------------------------

    def _start_login(self) -> None:
        email = self.email_edit.text().strip()
        password = self.password_edit.text()
        if not email or not password:
            self._set_status("Enter your Amazon email and password.", error=True)
            return
        self._cancel_requested = False
        self._set_busy(True)
        self._set_status("Contacting Amazon…")

        bridge = LoginBridge(self)
        bridge.prompt_requested.connect(self._on_prompt)
        self._bridge = bridge
        locale = self.market_combo.currentData()
        with_username = self.legacy_check.isChecked()

        def captcha(url: str) -> str:
            webbrowser.open(url)
            return bridge.request(
                "captcha", "Enter the CAPTCHA answer shown in your browser."
            )

        def job(progress):
            return self.service.login(
                email,
                password,
                locale,
                with_username=with_username,
                otp_callback=lambda: bridge.request(
                    "otp", "Enter the one-time password (OTP) Amazon sent you."
                ),
                cvf_callback=lambda: bridge.request(
                    "cvf", "Enter the verification code Amazon sent you."
                ),
                captcha_callback=captcha,
                approval_callback=lambda: bridge.request(
                    "approval",
                    "Amazon sent an approval request. Approve it, then click Continue.",
                ),
            )

        worker = Worker(job, self)
        self._worker = worker
        worker.succeeded.connect(self._login_ok)
        worker.failed.connect(self._login_failed)
        worker.finished.connect(self._worker_finished)
        worker.start()

    def _login_ok(self, auth) -> None:
        self.auth = auth
        # Let the worker thread fully finish before the dialog can be
        # destroyed with the QThread still running.
        if self._worker is not None:
            self._worker.wait(5000)
        self._set_busy(False)
        self.accept()

    def _login_failed(self, message: str) -> None:
        self._set_busy(False)
        self._hide_prompt()
        if not self._cancel_requested:
            self._set_status(message, error=True)

    def _worker_finished(self) -> None:
        self._worker = None
        self._hide_prompt()
        if self._cancel_requested:
            QDialog.reject(self)
        else:
            self._set_busy(False)

    # -- prompt bridge ---------------------------------------------------

    def _on_prompt(self, kind: str, message: str) -> None:
        self._last_prompt_kind = kind
        self.prompt_label.setText(message)
        self.prompt_label.show()
        if kind == "approval":
            self.prompt_edit.hide()
            self.prompt_button.setText("Continue")
        else:
            self.prompt_edit.clear()
            self.prompt_edit.show()
            self.prompt_edit.setFocus()
            self.prompt_button.setText("Submit")
        self.prompt_button.show()
        self._set_status("")

    def _submit_prompt(self) -> None:
        if self._bridge is None:
            return
        value = "" if self._last_prompt_kind == "approval" else self.prompt_edit.text()
        self._bridge.provide(value)
        self._hide_prompt()
        self._set_status("Waiting for Audible…")

    def _hide_prompt(self) -> None:
        self.prompt_label.hide()
        self.prompt_edit.hide()
        self.prompt_button.hide()

    # -- helpers ---------------------------------------------------------

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: #aa2828;" if error else "")

    def _set_busy(self, busy: bool) -> None:
        for widget in (
            self.market_combo,
            self.email_edit,
            self.password_edit,
            self.legacy_check,
            self.sign_in_button,
        ):
            widget.setEnabled(not busy)
        self.cancel_button.setEnabled(True)

    def reject(self) -> None:  # noqa: D401 - Qt override
        if self._worker is not None and self._worker.isRunning():
            self._cancel_requested = True
            if self._bridge is not None:
                self._bridge.cancel()
            self._set_status("Cancelling…")
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._worker is not None and self._worker.isRunning():
            self._cancel_requested = True
            if self._bridge is not None:
                self._bridge.cancel()
            self._set_status("Cancelling…")
            event.ignore()
            return
        super().closeEvent(event)
