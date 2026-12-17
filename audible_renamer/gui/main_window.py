"""Main application window."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..app_paths import load_settings, save_settings
from ..audible_service import AudibleError, AudibleService
from ..executor import execute_plans, latest_journal, undo_journal
from ..matching import best_match
from ..metadata_sources import (
    SourceSettings,
    build_sources,
    gather_external_candidates,
)
from ..models import BookMatch, LibraryBook
from ..planner import (
    CONFLICT_NUMBER,
    CONFLICT_OVERWRITE,
    CONFLICT_SKIP,
    build_plan,
    nfo_text_for_plan,
    plan_batch,
)
from ..scanner import scan_folder
from ..template_engine import (
    DEMO_FIELDS,
    FILE_PRESETS,
    FOLDER_PRESETS,
    TOKEN_HELP,
    TemplateError,
    render,
)
from .login_dialog import LoginDialog
from .match_dialog import MatchDialog
from .nfo_dialog import NfoPreviewDialog
from .sources_dialog import SourcesDialog
from .table_model import COL_MATCH, BookTableModel
from .workers import Worker


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.service = AudibleService()
        self.settings = load_settings()
        self.library: list[LibraryBook] = self.service.load_cache()
        self.source_settings = SourceSettings.from_settings(self.settings.get("sources"))
        self.scan_root: Path | None = None
        self.model = BookTableModel(self)
        self._workers: set[Worker] = set()
        self._busy = False
        self._enriching = False
        self._cancel_event: threading.Event | None = None
        self._online_candidates: dict[str, list[tuple[LibraryBook, float, str]]] = {}
        self._template_timer = QTimer(self)
        self._template_timer.setSingleShot(True)
        self._template_timer.setInterval(250)
        self._template_timer.timeout.connect(self._refresh_plans)

        self.setWindowTitle("Audible Renamer")
        self.resize(1280, 820)
        self._build_ui()
        self._build_menu()
        self._apply_settings()
        self._update_library_label()
        self._update_sample()
        self._update_action_state()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(8)

        library_row = QHBoxLayout()
        self.library_label = QLabel()
        self.sign_in_button = QPushButton("Sign in…")
        self.refresh_library_button = QPushButton("Refresh library")
        self.import_button = QPushButton("Import library JSON…")
        self.sources_button = QPushButton("Sources…")
        library_row.addWidget(self.library_label, 1)
        library_row.addWidget(self.sign_in_button)
        library_row.addWidget(self.refresh_library_button)
        library_row.addWidget(self.import_button)
        library_row.addWidget(self.sources_button)
        layout.addLayout(library_row)

        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Audiobooks folder"))
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText(
            "Pick the folder that contains your audiobook folders…"
        )
        self.browse_button = QPushButton("Browse…")
        self.scan_button = QPushButton("Scan")
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(self.browse_button)
        folder_row.addWidget(self.scan_button)
        layout.addLayout(folder_row)

        layout.addWidget(self._build_naming_group())
        layout.addWidget(self._build_options_group())

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.Interactive)
        header.setSectionResizeMode(3, QHeaderView.Interactive)
        header.setSectionResizeMode(4, QHeaderView.Interactive)
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 240)
        self.table.setColumnWidth(2, 300)
        self.table.setColumnWidth(3, 260)
        self.table.setColumnWidth(4, 260)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.table, 1)

        action_row = QHBoxLayout()
        self.select_all_button = QPushButton("Select all")
        self.select_none_button = QPushButton("Select none")
        self.invert_button = QPushButton("Invert")
        self.rename_button = QPushButton("Rename selected…")
        self.rename_button.setDefault(True)
        self.undo_button = QPushButton("Undo last batch")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.hide()
        action_row.addWidget(self.select_all_button)
        action_row.addWidget(self.select_none_button)
        action_row.addWidget(self.invert_button)
        action_row.addStretch(1)
        action_row.addWidget(self.cancel_button)
        action_row.addWidget(self.undo_button)
        action_row.addWidget(self.rename_button)
        layout.addLayout(action_row)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(150)
        self.log_view.setPlaceholderText("Activity log")
        layout.addWidget(self.log_view)

        self.browse_button.clicked.connect(self._choose_folder)
        self.scan_button.clicked.connect(self._scan)
        self.sign_in_button.clicked.connect(self._sign_in_and_fetch)
        self.refresh_library_button.clicked.connect(self._refresh_library)
        self.import_button.clicked.connect(self._import_library)
        self.sources_button.clicked.connect(self._edit_sources)
        self.select_all_button.clicked.connect(lambda: self.model.set_all_selected(True))
        self.select_none_button.clicked.connect(
            lambda: self.model.set_all_selected(False)
        )
        self.invert_button.clicked.connect(self.model.invert_selection)
        self.rename_button.clicked.connect(self._rename_selected)
        self.undo_button.clicked.connect(self._undo_last)
        self.cancel_button.clicked.connect(self._request_cancel)
        self.model.selection_changed.connect(self._update_action_state)

    def _build_naming_group(self) -> QGroupBox:
        group = QGroupBox("Naming")
        grid = QGridLayout(group)
        grid.addWidget(QLabel("File name"), 0, 0)
        self.file_preset_combo = QComboBox()
        self.file_preset_combo.addItems(list(FILE_PRESETS) + ["Custom"])
        self.file_template_edit = QLineEdit()
        grid.addWidget(self.file_preset_combo, 0, 1)
        grid.addWidget(self.file_template_edit, 0, 2)

        grid.addWidget(QLabel("Folder name"), 1, 0)
        self.folder_preset_combo = QComboBox()
        self.folder_preset_combo.addItems(list(FOLDER_PRESETS) + ["Custom"])
        self.folder_template_edit = QLineEdit()
        grid.addWidget(self.folder_preset_combo, 1, 1)
        grid.addWidget(self.folder_template_edit, 1, 2)

        self.sample_label = QLabel()
        self.sample_label.setWordWrap(True)
        self.sample_label.setStyleSheet("color: #555;")
        grid.addWidget(self.sample_label, 2, 0, 1, 2)
        tokens_button = QPushButton("Tokens…")
        tokens_button.clicked.connect(self._show_tokens)
        grid.addWidget(tokens_button, 2, 2, alignment=Qt.AlignRight)
        grid.setColumnStretch(2, 1)

        self.append_language_check = QCheckBox("Append non-English language")
        self.append_genre_check = QCheckBox("Append genre")
        self.append_explicit_check = QCheckBox("Append explicit marker")
        self.append_series_check = QCheckBox("Append series number")
        grid.addWidget(self.append_language_check, 3, 0)
        grid.addWidget(self.append_genre_check, 3, 1)
        grid.addWidget(self.append_explicit_check, 3, 2)
        grid.addWidget(self.append_series_check, 4, 0)
        self.append_language_check.toggled.connect(self._refresh_plans)
        self.append_genre_check.toggled.connect(self._refresh_plans)
        self.append_explicit_check.toggled.connect(self._refresh_plans)
        self.append_series_check.toggled.connect(self._refresh_plans)

        self.file_preset_combo.activated.connect(
            lambda index: self._apply_preset(
                index, FILE_PRESETS, self.file_template_edit
            )
        )
        self.folder_preset_combo.activated.connect(
            lambda index: self._apply_preset(
                index, FOLDER_PRESETS, self.folder_template_edit
            )
        )
        self.file_template_edit.textChanged.connect(self._on_template_changed)
        self.folder_template_edit.textChanged.connect(self._on_template_changed)
        return group

    def _build_options_group(self) -> QGroupBox:
        group = QGroupBox("Operations")
        row = QHBoxLayout(group)
        self.rename_files_check = QCheckBox("Rename audio files")
        self.rename_folder_check = QCheckBox("Rename containing folder")
        self.rename_supporting_check = QCheckBox("Rename supporting files (cue, cover…)")
        self.delete_junk_check = QCheckBox("Delete desktop.ini / icon.ico")
        self.create_nfo_check = QCheckBox("Create .nfo metadata file")
        self.write_tags_check = QCheckBox("Write metadata tags")
        self.embed_cover_check = QCheckBox("Embed cover art")
        self.conflict_combo = QComboBox()
        self.conflict_combo.addItem("Skip conflicts", CONFLICT_SKIP)
        self.conflict_combo.addItem("Auto-number conflicts", CONFLICT_NUMBER)
        self.conflict_combo.addItem("Overwrite / merge", CONFLICT_OVERWRITE)
        for widget in (
            self.rename_files_check,
            self.rename_folder_check,
            self.rename_supporting_check,
            self.delete_junk_check,
            self.create_nfo_check,
            self.write_tags_check,
            self.embed_cover_check,
        ):
            row.addWidget(widget)
        row.addStretch(1)
        row.addWidget(QLabel("On conflict:"))
        row.addWidget(self.conflict_combo)
        for checkbox in (
            self.rename_files_check,
            self.rename_folder_check,
            self.rename_supporting_check,
            self.delete_junk_check,
            self.create_nfo_check,
            self.write_tags_check,
            self.embed_cover_check,
        ):
            checkbox.toggled.connect(self._refresh_plans)
        self.conflict_combo.currentIndexChanged.connect(self._refresh_plans)
        return group

    def _build_menu(self) -> None:
        menu = self.menuBar()
        file_menu = menu.addMenu("&File")
        choose_action = QAction("Choose audiobook folder…", self)
        choose_action.triggered.connect(self._choose_folder)
        file_menu.addAction(choose_action)
        import_action = QAction("Import library JSON…", self)
        import_action.triggered.connect(self._import_library)
        file_menu.addAction(import_action)
        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        library_menu = menu.addMenu("&Library")
        sign_in_action = QAction("Sign in to Audible…", self)
        sign_in_action.triggered.connect(self._sign_in_and_fetch)
        library_menu.addAction(sign_in_action)
        refresh_action = QAction("Refresh library", self)
        refresh_action.triggered.connect(self._refresh_library)
        library_menu.addAction(refresh_action)
        sources_action = QAction("Metadata sources…", self)
        sources_action.triggered.connect(self._edit_sources)
        library_menu.addAction(sources_action)
        library_menu.addSeparator()
        sign_out_action = QAction("Sign out", self)
        sign_out_action.triggered.connect(self._sign_out)
        library_menu.addAction(sign_out_action)

        help_menu = menu.addMenu("&Help")
        tokens_action = QAction("Template tokens…", self)
        tokens_action.triggered.connect(self._show_tokens)
        help_menu.addAction(tokens_action)
        about_action = QAction("About", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _apply_settings(self) -> None:
        settings = self.settings
        self.folder_edit.setText(str(settings.get("folder", "")))
        file_template = str(settings.get("file_template", FILE_PRESETS["Author - Title"]))
        folder_template = str(
            settings.get("folder_template", FOLDER_PRESETS["Author - Title"])
        )
        self.file_template_edit.setText(file_template)
        self.folder_template_edit.setText(folder_template)
        self.rename_files_check.setChecked(bool(settings.get("rename_files", True)))
        self.rename_folder_check.setChecked(bool(settings.get("rename_folder", True)))
        self.rename_supporting_check.setChecked(
            bool(settings.get("rename_supporting", True))
        )
        self.delete_junk_check.setChecked(bool(settings.get("delete_junk", True)))
        self.create_nfo_check.setChecked(bool(settings.get("create_nfo", True)))
        self.write_tags_check.setChecked(bool(settings.get("write_tags", True)))
        self.embed_cover_check.setChecked(bool(settings.get("embed_cover", False)))
        conflict = str(settings.get("conflict", CONFLICT_SKIP))
        index = self.conflict_combo.findData(conflict)
        self.conflict_combo.setCurrentIndex(index if index >= 0 else 0)
        self.append_language_check.setChecked(
            bool(settings.get("append_language", True))
        )
        self.append_genre_check.setChecked(bool(settings.get("append_genre", True)))
        self.append_explicit_check.setChecked(
            bool(settings.get("append_explicit", True))
        )
        self.append_series_check.setChecked(bool(settings.get("append_series", True)))
        geometry = settings.get("geometry")
        if geometry:
            from PySide6.QtCore import QByteArray

            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))

    def _save_settings(self) -> None:
        settings = {
            "folder": self.folder_edit.text(),
            "file_template": self.file_template_edit.text(),
            "folder_template": self.folder_template_edit.text(),
            "rename_files": self.rename_files_check.isChecked(),
            "rename_folder": self.rename_folder_check.isChecked(),
            "rename_supporting": self.rename_supporting_check.isChecked(),
            "delete_junk": self.delete_junk_check.isChecked(),
            "create_nfo": self.create_nfo_check.isChecked(),
            "write_tags": self.write_tags_check.isChecked(),
            "embed_cover": self.embed_cover_check.isChecked(),
            "conflict": self.conflict_combo.currentData(),
            "append_language": self.append_language_check.isChecked(),
            "append_genre": self.append_genre_check.isChecked(),
            "append_explicit": self.append_explicit_check.isChecked(),
            "append_series": self.append_series_check.isChecked(),
            "sources": self.source_settings.to_settings(),
            "geometry": self.saveGeometry().toBase64().data().decode(),
        }
        save_settings(settings)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._workers:
            self.statusBar().showMessage(
                "An operation is still running – wait for it to finish.", 5000
            )
            event.ignore()
            return
        self._save_settings()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Templates
    # ------------------------------------------------------------------

    def _apply_preset(self, index: int, presets, edit: QLineEdit) -> None:
        name = list(presets)[index] if index < len(presets) else ""
        if name in presets:
            edit.setText(presets[name])

    def _sync_preset_combo(self, combo: QComboBox, presets, text: str) -> None:
        for name, template in presets.items():
            if template == text:
                combo.setCurrentText(name)
                return
        combo.setCurrentText("Custom")

    def _on_template_changed(self) -> None:
        self._sync_preset_combo(
            self.file_preset_combo, FILE_PRESETS, self.file_template_edit.text()
        )
        self._sync_preset_combo(
            self.folder_preset_combo, FOLDER_PRESETS, self.folder_template_edit.text()
        )
        self._update_sample()
        self._template_timer.start()

    def _update_sample(self) -> None:
        try:
            folder = render(self.folder_template_edit.text(), DEMO_FIELDS)
            file_name = render(self.file_template_edit.text(), DEMO_FIELDS)
            self.sample_label.setText(
                f"Sample: <b>{folder}</b> / <b>{file_name}.m4b</b>"
            )
            self.sample_label.setStyleSheet("color: #555;")
        except TemplateError as exc:
            self.sample_label.setText(str(exc))
            self.sample_label.setStyleSheet("color: #aa2828;")

    def _show_tokens(self) -> None:
        lines = [f"<b>{{{name}}}</b> – {description}" for name, description in TOKEN_HELP.items()]
        lines.append(
            "<br>Format specs work too: <code>{series_index:0&gt;2}</code> → <i>03</i>"
        )
        QMessageBox.information(self, "Template tokens", "<br>".join(lines))

    # ------------------------------------------------------------------
    # Scanning
    # ------------------------------------------------------------------

    def _choose_folder(self) -> None:
        start = self.folder_edit.text() or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose audiobook folder", start)
        if folder:
            self.folder_edit.setText(folder)

    def _scan(self, *, silent: bool = False) -> None:
        root_text = self.folder_edit.text().strip()
        root = Path(root_text)
        if not root_text or not root.is_dir():
            if not silent:
                QMessageBox.warning(
                    self, "Scan", "Choose an existing audiobook folder first."
                )
            return
        self.scan_root = root
        self.log(f"Scanning {root} …")

        def job(progress):
            return scan_folder(
                root, progress=lambda count, name: progress((count, name))
            )

        def done(books) -> None:
            matches = [best_match(book, self.library) for book in books]
            self.model.set_matches(matches)
            self._refresh_plans()
            matched = sum(1 for m in matches if m.library_book is not None)
            self.log(
                f"Found {len(books)} book(s); {matched} matched against the Audible library."
            )
            self._auto_enrich()

        self._start_worker(job, done, on_progress=self._on_scan_progress)

    def _on_scan_progress(self, payload) -> None:
        count, name = payload
        self.statusBar().showMessage(f"Scanning · {count} book(s) · {name}", 3000)
        self.progress.setRange(0, 0)

    # ------------------------------------------------------------------
    # Planning
    # ------------------------------------------------------------------

    def _options(self) -> dict:
        return dict(
            file_template=self.file_template_edit.text(),
            folder_template=self.folder_template_edit.text(),
            rename_files=self.rename_files_check.isChecked(),
            rename_folder=self.rename_folder_check.isChecked(),
            rename_supporting=self.rename_supporting_check.isChecked(),
            delete_junk=self.delete_junk_check.isChecked(),
            append_language=self.append_language_check.isChecked(),
            append_genre=self.append_genre_check.isChecked(),
            append_explicit=self.append_explicit_check.isChecked(),
            append_series=self.append_series_check.isChecked(),
            create_nfo=self.create_nfo_check.isChecked(),
            write_tags=self.write_tags_check.isChecked(),
            embed_cover=self.embed_cover_check.isChecked(),
            scan_root=self.scan_root,
            conflict=self.conflict_combo.currentData(),
        )

    def _refresh_plans(self) -> None:
        self.model.refresh_plans(**self._options())

    # ------------------------------------------------------------------
    # Library
    # ------------------------------------------------------------------

    def _update_library_label(self) -> None:
        if self.library:
            saved = self.service.cache_saved_at()
            when = f" · cached {saved[:10]}" if saved else ""
            self.library_label.setText(
                f"Audible library: {len(self.library)} book(s){when}"
            )
        else:
            self.library_label.setText("Audible library: not loaded")
        signed_in = self.service.has_auth()
        self.sign_in_button.setVisible(not signed_in)

    def _set_library(self, books: list[LibraryBook]) -> None:
        self.library = books
        self.model.rematch(books)
        self._refresh_plans()
        self._update_library_label()
        self.log(f"Loaded {len(books)} book(s) from the Audible library.")
        self._auto_enrich()

    def _edit_sources(self) -> None:
        dialog = SourcesDialog(self.source_settings, self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.source_settings = dialog.result_settings()
        self.settings["sources"] = self.source_settings.to_settings()
        save_settings(self.settings)
        enabled = [
            name
            for name, on in (
                ("Libex", self.source_settings.libex_enabled),
                ("Google Books", self.source_settings.google_books_enabled),
                ("Open Library", self.source_settings.openlibrary_enabled),
                ("Apple Books", self.source_settings.itunes_enabled),
            )
            if on
        ]
        self.log(
            "Metadata sources: " + (", ".join(enabled) if enabled else "none")
        )
        self._auto_enrich()

    def _auto_enrich(self) -> None:
        """Look up books that got no Audible match in the external sources."""
        if not self.source_settings.any_enabled() or self.model.row_count() == 0:
            return
        rows = [
            index
            for index in range(self.model.row_count())
            if self.model.row_at(index).match.library_book is None
            and not self.model.row_at(index).match.ignored
        ]
        if rows:
            self._run_enrich(rows)

    def _run_enrich(self, rows: list[int]) -> None:
        if self._enriching:
            return
        sources = build_sources(self.source_settings)
        if not sources or not rows:
            return
        books = [self.model.row_at(index).match.book for index in rows]
        cancel_event = threading.Event()

        def job(progress):
            results = []
            for number, book in enumerate(books, start=1):
                if cancel_event.is_set():
                    break
                progress((number, len(books), book.folder.name))
                candidates = gather_external_candidates(book, sources)
                results.append((str(book.folder), candidates))
            return results

        def done(results) -> None:
            applied = 0
            for folder, candidates in results:
                if candidates:
                    self._online_candidates[folder] = candidates
                row = self.model.find_row_by_folder(folder)
                if row is None or not candidates:
                    continue
                current = self.model.row_at(row).match
                if (
                    current.library_book is not None
                    or current.manual
                    or current.ignored
                ):
                    continue
                library_book, score, reason = candidates[0]
                self.model.apply_external(row, library_book, score, reason)
                applied += 1
            if applied:
                self._refresh_plans()
                self.log(f"Online lookup matched {applied} book(s).")
            else:
                self.log("Online lookup found no new matches.")

        def failed(message: str) -> None:
            self.log(f"Online lookup failed: {message}")

        self._enriching = True
        worker = self._start_worker(
            job,
            done,
            on_error=failed,
            on_progress=self._on_enrich_progress,
            cancel_event=cancel_event,
        )
        worker.finished.connect(lambda: setattr(self, "_enriching", False))

    def _on_enrich_progress(self, payload) -> None:
        done, total, name = payload
        self.progress.setRange(0, max(int(total), 1))
        self.progress.setValue(int(done))
        self.statusBar().showMessage(
            f"Online metadata lookup… {done}/{total} · {name}", 3000
        )

    def _sign_in_and_fetch(self) -> None:
        dialog = LoginDialog(self.service, self)
        if dialog.exec() != QDialog.Accepted:
            return
        self._update_library_label()
        self.log("Signed in to Audible.")
        self._refresh_library()

    def _refresh_library(self) -> None:
        if not self.service.has_auth():
            dialog = LoginDialog(self.service, self)
            if dialog.exec() != QDialog.Accepted:
                return
            self._update_library_label()

        def job(progress):
            return self.service.fetch_library(
                progress=lambda done, total: progress((done, total))
            )

        def done(books) -> None:
            self._set_library(books)

        def failed(message: str) -> None:
            QMessageBox.critical(self, "Audible library", message)
            self.log(f"ERROR {message}")

        self._start_worker(
            job, done, on_error=failed, on_progress=self._on_library_progress
        )

    def _on_library_progress(self, payload) -> None:
        done, total = payload
        self.progress.setRange(0, max(int(total), 1))
        self.progress.setValue(int(done))
        self.statusBar().showMessage(f"Fetching library… {done}/{total}", 3000)

    def _import_library(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Import Audible library JSON",
            self.folder_edit.text() or str(Path.home()),
            "JSON files (*.json);;All files (*)",
        )
        if not filename:
            return
        try:
            books = self.service.import_library_file(Path(filename))
        except AudibleError as exc:
            QMessageBox.critical(self, "Import library", str(exc))
            return
        self._set_library(books)

    def _sign_out(self) -> None:
        answer = QMessageBox.question(
            self,
            "Sign out",
            "Remove the stored Audible sign-in from this computer?",
        )
        if answer != QMessageBox.Yes:
            return
        self.service.sign_out()
        self._update_library_label()
        self.log("Signed out.")

    # ------------------------------------------------------------------
    # Table interactions
    # ------------------------------------------------------------------

    def _on_double_click(self, index) -> None:
        if index.column() == COL_MATCH:
            self._choose_match(index.row())

    def _on_context_menu(self, position) -> None:
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        row = index.row()
        row_data = self.model.row_at(row)
        menu = QMenu(self)
        choose_action = menu.addAction("Choose Audible match…")
        tags_action = menu.addAction("Use embedded tags")
        ignore_label = "Unignore" if row_data.match.ignored else "Ignore"
        ignore_action = menu.addAction(ignore_label)
        menu.addSeparator()
        nfo_action = menu.addAction("Preview NFO…")
        online_action = menu.addAction("Look up online")
        online_action.setEnabled(
            row_data.match.library_book is None
            and self.source_settings.any_enabled()
        )
        open_action = menu.addAction("Open folder")
        chosen = menu.exec(self.table.viewport().mapToGlobal(position))
        if chosen is choose_action:
            self._choose_match(row)
        elif chosen is tags_action:
            self.model.set_match(row, None)
            self.model.set_ignored(row, False)
            self._refresh_plans()
        elif chosen is ignore_action:
            self.model.set_ignored(row, not row_data.match.ignored)
            self._refresh_plans()
        elif chosen is nfo_action:
            self._preview_nfo(row)
        elif chosen is online_action:
            self._run_enrich([row])
        elif chosen is open_action:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(row_data.match.book.folder)))

    def _preview_nfo(self, row: int) -> None:
        row_data = self.model.row_at(row)
        plan = row_data.plan
        if plan is None:
            plan = build_plan(row_data.match, **self._options())
        text = nfo_text_for_plan(plan)
        NfoPreviewDialog(text, row_data.match.book.folder.name, self).exec()

    def _choose_match(self, row: int) -> None:
        match = self.model.row_at(row).match
        dialog = MatchDialog(
            match.book,
            self.library,
            match.library_book,
            self._online_candidates.get(str(match.book.folder), []),
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.use_tags:
            self.model.set_match(row, None)
        else:
            selected = dialog.selected_book()
            if selected is None:
                return
            self.model.set_match(row, selected)
        self.model.set_ignored(row, False)
        self._refresh_plans()

    def _update_action_state(self) -> None:
        count = len(self.model.selected_matches())
        self.rename_button.setText(
            f"Rename {count} selected…" if count else "Rename selected…"
        )
        self.rename_button.setEnabled(count > 0 and not self._busy)
        self.undo_button.setEnabled(not self._busy and latest_journal() is not None)

    # ------------------------------------------------------------------
    # Executing renames
    # ------------------------------------------------------------------

    def _rename_selected(self) -> None:
        matches = self.model.selected_matches()
        if not matches:
            return
        plans = plan_batch(matches, **self._options())
        runnable = [plan for plan in plans if plan.has_work]
        problem_plans = [plan for plan in plans if plan.problems]
        if not runnable:
            QMessageBox.information(
                self,
                "Rename audiobooks",
                "No book needs a change with the current settings.",
            )
            return
        file_count = sum(
            1 for plan in runnable for op in plan.file_ops if not op.is_noop
        )
        folder_count = sum(
            1
            for plan in runnable
            if plan.folder_op is not None and not plan.folder_op.is_noop
        )
        created_folder_count = sum(
            1
            for plan in runnable
            if plan.folder_op is not None
            and not plan.folder_op.is_noop
            and plan.folder_op.kind == "create"
        )
        renamed_folder_count = folder_count - created_folder_count
        tag_count = sum(len(plan.tag_updates) for plan in runnable)
        cue_count = sum(len(plan.content_updates) for plan in runnable)
        nfo_count = sum(len(plan.created_files) for plan in runnable)
        delete_count = sum(len(plan.deleted_files) for plan in runnable)
        lines = [
            f"Apply to {len(runnable)} book(s)?",
            "",
            f"• {renamed_folder_count} folder rename(s)",
        ]
        if created_folder_count:
            lines.append(
                f"• {created_folder_count} folder(s) created for loose audiobooks"
            )
        lines += [
            f"• {file_count} file rename(s)",
            f"• {cue_count} cue/playlist reference update(s)",
            f"• {nfo_count} NFO file(s)",
            f"• {delete_count} junk file(s) to delete",
            f"• {tag_count} metadata update(s)",
        ]
        if problem_plans:
            lines.append("")
            lines.append(f"{len(problem_plans)} book(s) will be skipped:")
            for plan in problem_plans[:8]:
                lines.append(f"  – {plan.match.book.folder.name}: {plan.problems[0]}")
            if len(problem_plans) > 8:
                lines.append("  …")
        answer = QMessageBox.question(
            self,
            "Rename audiobooks",
            "\n".join(lines),
            QMessageBox.Ok | QMessageBox.Cancel,
        )
        if answer != QMessageBox.Ok:
            return
        overwrite = self.conflict_combo.currentData() == CONFLICT_OVERWRITE
        cancel_event = threading.Event()

        def job(progress):
            return execute_plans(
                runnable,
                overwrite=overwrite,
                progress=lambda done, total, message: progress((done, total, message)),
                cancel=cancel_event.is_set,
            )

        def done(result) -> None:
            self.log(
                f"Done: {result.renamed_folders} folder(s), "
                f"{result.created_folders} new folder(s), "
                f"{result.renamed_files} file(s), "
                f"{result.updated_texts} cue/playlist update(s), "
                f"{result.created_files} NFO file(s), "
                f"{result.deleted_files} junk file(s) deleted, "
                f"{result.tagged_files} metadata update(s)."
            )
            for error in result.errors:
                self.log(f"ERROR {error}")
            if result.journal_path is not None:
                self.log(f"Undo available for this batch ({result.journal_path.name}).")
            if result.cancelled:
                self.log("Batch cancelled.")
            self._scan(silent=True)

        def failed(message: str) -> None:
            QMessageBox.critical(self, "Rename failed", message)
            self.log(f"ERROR {message}")

        self._start_worker(
            job,
            done,
            on_error=failed,
            on_progress=self._on_rename_progress,
            cancel_event=cancel_event,
        )

    def _on_rename_progress(self, payload) -> None:
        done, total, message = payload
        self.progress.setRange(0, max(int(total), 1))
        self.progress.setValue(int(done))
        self.statusBar().showMessage(message, 3000)

    def _undo_last(self) -> None:
        journal = latest_journal()
        if journal is None:
            QMessageBox.information(self, "Undo", "There is no batch to undo.")
            return
        answer = QMessageBox.question(
            self,
            "Undo last batch",
            f"Undo every rename and metadata change recorded in\n{journal.name}?",
        )
        if answer != QMessageBox.Yes:
            return
        cancel_event = threading.Event()

        def job(progress):
            return undo_journal(
                journal,
                progress=lambda done, total, message: progress((done, total, message)),
                cancel=cancel_event.is_set,
            )

        def done(result) -> None:
            self.log(
                f"Undo done: {result.renamed_folders} folder(s), "
                f"{result.created_folders} new folder(s) removed, "
                f"{result.renamed_files} file(s), "
                f"{result.updated_texts} cue/playlist restore(s), "
                f"{result.created_files} NFO restore(s), "
                f"{result.deleted_files} junk file(s) restored, "
                f"{result.tagged_files} metadata restore(s)."
            )
            for error in result.errors:
                self.log(f"ERROR {error}")
            self._scan(silent=True)

        def failed(message: str) -> None:
            QMessageBox.critical(self, "Undo failed", message)
            self.log(f"ERROR {message}")

        self._start_worker(
            job,
            done,
            on_error=failed,
            on_progress=self._on_rename_progress,
            cancel_event=cancel_event,
        )

    def _request_cancel(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.log("Cancel requested – finishing the current item…")

    # ------------------------------------------------------------------
    # Worker plumbing
    # ------------------------------------------------------------------

    def _start_worker(
        self,
        job,
        on_success,
        *,
        on_error=None,
        on_progress=None,
        cancel_event: threading.Event | None = None,
    ) -> Worker:
        self._cancel_event = cancel_event
        self._set_busy(True)
        worker = Worker(job, self)
        self._workers.add(worker)
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_error or self._on_worker_error)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        worker.finished.connect(lambda: self._worker_finished(worker))
        worker.start()
        return worker

    def _worker_finished(self, worker: Worker) -> None:
        self._workers.discard(worker)
        self._cancel_event = None
        if not any(w.isRunning() for w in self._workers):
            self._set_busy(False)

    def _on_worker_error(self, message: str) -> None:
        QMessageBox.critical(self, "Operation failed", message)
        self.log(f"ERROR {message}")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for widget in (
            self.browse_button,
            self.scan_button,
            self.refresh_library_button,
            self.sign_in_button,
            self.import_button,
            self.sources_button,
        ):
            widget.setEnabled(not busy)
        self.progress.setVisible(busy)
        if busy:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
        cancellable = busy and self._cancel_event is not None
        self.cancel_button.setVisible(cancellable)
        self.cancel_button.setEnabled(cancellable)
        self._update_action_state()

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------

    def log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{stamp}] {message}")

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "Audible Renamer",
            "Bulk-rename audiobook files and folders using your Audible library.\n\n"
            "Built with mkb79/Audible, mutagen and PySide6.\n"
            "Renames can be undone from the last-batch journal.",
        )
