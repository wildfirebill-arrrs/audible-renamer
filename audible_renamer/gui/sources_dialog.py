"""Dialog for configuring external metadata fallback sources."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from ..audible_service import MARKETPLACES
from ..metadata_sources import SourceSettings


class SourcesDialog(QDialog):
    def __init__(self, settings: SourceSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Metadata sources")
        self.setMinimumWidth(660)
        self._build_ui(settings)

    def _build_ui(self, settings: SourceSettings) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Used only when a book has no match in your Audible library. The "
            "book's title and author are sent to each enabled service, tried "
            "in this order: Audible mirrors, audiobook databases, Audiobookshelf "
            "providers, then the other catalogs."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # -- Audible mirrors -------------------------------------------
        mirrors = QGroupBox("Audible mirrors")
        mirror_form = QFormLayout(mirrors)
        self.libex_check = QCheckBox("Libex")
        self.libex_check.setChecked(settings.libex_enabled)
        self.libex_url = QLineEdit(settings.libex_url)
        mirror_form.addRow(self.libex_check)
        mirror_form.addRow("Libex URL", self.libex_url)

        self.audnexus_check = QCheckBox("Audnexus")
        self.audnexus_check.setChecked(settings.audnexus_enabled)
        self.audnexus_url = QLineEdit(settings.audnexus_url)
        mirror_form.addRow(self.audnexus_check)
        mirror_form.addRow("Audnexus URL", self.audnexus_url)

        self.region_combo = QComboBox()
        for label, code in MARKETPLACES.items():
            self.region_combo.addItem(label, code)
        index = self.region_combo.findData(settings.region)
        self.region_combo.setCurrentIndex(max(index, 0))
        mirror_form.addRow("Marketplace", self.region_combo)
        layout.addWidget(mirrors)

        # -- Audiobook databases ---------------------------------------
        databases = QGroupBox("Audiobook databases")
        db_form = QFormLayout(databases)
        self.audiosilo_check = QCheckBox("AudioSilo")
        self.audiosilo_check.setChecked(settings.audiosilo_enabled)
        self.audiosilo_url = QLineEdit(settings.audiosilo_url)
        db_form.addRow(self.audiosilo_check)
        db_form.addRow("AudioSilo URL", self.audiosilo_url)

        self.audiobookdb_check = QCheckBox("AudiobookDB")
        self.audiobookdb_check.setChecked(settings.audiobookdb_enabled)
        self.audiobookdb_url = QLineEdit(settings.audiobookdb_url)
        self.audiobookdb_key = QLineEdit(settings.audiobookdb_api_key)
        self.audiobookdb_key.setPlaceholderText("API key (optional)")
        db_form.addRow(self.audiobookdb_check)
        db_form.addRow("AudiobookDB URL", self.audiobookdb_url)
        db_form.addRow("AudiobookDB API key", self.audiobookdb_key)
        layout.addWidget(databases)

        # -- Audiobookshelf providers ----------------------------------
        abs_group = QGroupBox("Audiobookshelf providers")
        abs_form = QFormLayout(abs_group)
        self.abs_edit = QPlainTextEdit()
        self.abs_edit.setPlaceholderText(
            "One provider per line, e.g.\n"
            "http://localhost:5555/goodreads\n"
            "Storytel = http://localhost:3000/de/audiobook\n"
            "http://localhost:3000/audible"
        )
        self.abs_edit.setPlainText("\n".join(settings.abs_providers))
        self.abs_edit.setFixedHeight(96)
        abs_form.addRow(self.abs_edit)
        self.abs_auth = QLineEdit(settings.abs_auth)
        self.abs_auth.setPlaceholderText("Authorization header value (optional)")
        abs_form.addRow("Auth token", self.abs_auth)
        abs_hint = QLabel(
            "abs-tract, abs-agg, abs-storytel-provider, abs-metadata-podium and "
            "similar providers all speak this protocol. Self-host them and add "
            "their base URLs here."
        )
        abs_hint.setWordWrap(True)
        abs_hint.setStyleSheet("color: #666;")
        abs_form.addRow(abs_hint)
        layout.addWidget(abs_group)

        # -- Other sources ---------------------------------------------
        others = QGroupBox("Other sources")
        other_form = QFormLayout(others)
        self.google_check = QCheckBox("Google Books")
        self.google_check.setChecked(settings.google_books_enabled)
        self.google_key = QLineEdit(settings.google_books_api_key)
        self.google_key.setPlaceholderText("API key (optional – raises the quota)")
        other_form.addRow(self.google_check)
        other_form.addRow("Google Books API key", self.google_key)

        self.openlibrary_check = QCheckBox("Open Library (no key needed)")
        self.openlibrary_check.setChecked(settings.openlibrary_enabled)
        other_form.addRow(self.openlibrary_check)

        self.itunes_check = QCheckBox("Apple Books / iTunes (no key needed)")
        self.itunes_check.setChecked(settings.itunes_enabled)
        other_form.addRow(self.itunes_check)

        self.spotify_check = QCheckBox("Spotify (needs a developer app)")
        self.spotify_check.setChecked(settings.spotify_enabled)
        self.spotify_id = QLineEdit(settings.spotify_client_id)
        self.spotify_id.setPlaceholderText("Client ID")
        self.spotify_secret = QLineEdit(settings.spotify_client_secret)
        self.spotify_secret.setEchoMode(QLineEdit.Password)
        self.spotify_secret.setPlaceholderText("Client secret")
        other_form.addRow(self.spotify_check)
        other_form.addRow("Spotify client ID", self.spotify_id)
        other_form.addRow("Spotify client secret", self.spotify_secret)
        layout.addWidget(others)

        note = QLabel(
            "Keys and tokens are stored locally in settings.json and are only "
            "sent to the service they belong to."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #666;")
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_settings(self) -> SourceSettings:
        return SourceSettings(
            libex_enabled=self.libex_check.isChecked(),
            libex_url=self.libex_url.text().strip() or "https://libexdb.com",
            audnexus_enabled=self.audnexus_check.isChecked(),
            audnexus_url=self.audnexus_url.text().strip()
            or "https://api.audnex.us",
            region=self.region_combo.currentData() or "us",
            audiobookdb_enabled=self.audiobookdb_check.isChecked(),
            audiobookdb_url=self.audiobookdb_url.text().strip()
            or "https://api.audiobookdb.org/api",
            audiobookdb_api_key=self.audiobookdb_key.text().strip(),
            audiosilo_enabled=self.audiosilo_check.isChecked(),
            audiosilo_url=self.audiosilo_url.text().strip()
            or "https://meta.audiosilo.app",
            abs_providers=tuple(
                line.strip()
                for line in self.abs_edit.toPlainText().splitlines()
                if line.strip()
            ),
            abs_auth=self.abs_auth.text().strip(),
            google_books_enabled=self.google_check.isChecked(),
            google_books_api_key=self.google_key.text().strip(),
            openlibrary_enabled=self.openlibrary_check.isChecked(),
            itunes_enabled=self.itunes_check.isChecked(),
            spotify_enabled=self.spotify_check.isChecked(),
            spotify_client_id=self.spotify_id.text().strip(),
            spotify_client_secret=self.spotify_secret.text().strip(),
        )
