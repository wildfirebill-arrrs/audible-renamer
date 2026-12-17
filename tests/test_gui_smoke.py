"""Headless smoke tests for the Qt layer (offscreen platform)."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402

from audible_renamer.models import (  # noqa: E402
    AudioFileInfo,
    BookMatch,
    LibraryBook,
    ScannedBook,
)


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


def make_match(tmp_path: Path) -> BookMatch:
    folder = tmp_path / "old folder"
    folder.mkdir()
    audio = folder / "track.m4b"
    audio.write_text("x")
    book = ScannedBook(
        folder=folder,
        audio_files=[AudioFileInfo(path=audio, tags={"title": "Old"})],
    )
    lib = LibraryBook(
        asin="B003ZWFO7E",
        title="The Way of Kings",
        authors=("Brandon Sanderson",),
        series_title="The Stormlight Archive",
        series_sequence="1",
    )
    return BookMatch(book=book, library_book=lib, score=0.9, reason="test")


def test_main_window_constructs(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "audible_renamer.audible_service.auth_file", lambda: tmp_path / "auth.json"
    )
    monkeypatch.setattr(
        "audible_renamer.audible_service.library_cache_file",
        lambda: tmp_path / "library.json",
    )
    monkeypatch.setattr(
        "audible_renamer.gui.main_window.load_settings", lambda: {}
    )
    monkeypatch.setattr(
        "audible_renamer.gui.main_window.save_settings", lambda settings: None
    )
    from audible_renamer.gui.main_window import MainWindow

    window = MainWindow()
    assert window.windowTitle() == "Audible Renamer"
    assert window.model.row_count() == 0
    window.close()


def test_table_model_preview(qapp, tmp_path) -> None:
    from audible_renamer.gui.table_model import BookTableModel

    model = BookTableModel()
    model.set_matches([make_match(tmp_path)])
    model.refresh_plans(
        file_template="{author} - {title}",
        folder_template="{series} #{series_index} - {title}",
        rename_files=True,
        rename_folder=True,
        write_tags=False,
        embed_cover=False,
        scan_root=tmp_path,
        conflict="skip",
        append_series=False,
    )
    status = model.data(model.index(0, 5))
    assert status.startswith("Ready")
    folder = model.data(model.index(0, 3))
    assert folder == "The Stormlight Archive #1 - The Way of Kings"
    files = model.data(model.index(0, 4))
    assert files == "Brandon Sanderson - The Way of Kings.m4b"

    # checkbox toggling through the model
    assert model.selected_matches()
    model.setData(model.index(0, 0), Qt.CheckState.Unchecked, Qt.CheckStateRole)
    assert model.selected_matches() == []


def test_nfo_preview_dialog(qapp) -> None:
    from audible_renamer.gui.nfo_dialog import NfoPreviewDialog

    dialog = NfoPreviewDialog("hello", "book")
    assert dialog.edit.toPlainText() == "hello"


def test_sources_dialog(qapp) -> None:
    from audible_renamer.gui.sources_dialog import SourcesDialog
    from audible_renamer.metadata_sources import SourceSettings

    dialog = SourcesDialog(SourceSettings(google_books_api_key="KEY"))
    dialog.abs_edit.setPlainText(
        "Storytel = http://localhost:3000/de/audiobook\n\n"
        "http://localhost:5555/goodreads"
    )
    result = dialog.result_settings()
    assert result.google_books_api_key == "KEY"
    assert result.libex_url == "https://libexdb.com"
    assert result.itunes_enabled
    assert result.abs_providers == (
        "Storytel = http://localhost:3000/de/audiobook",
        "http://localhost:5555/goodreads",
    )


def test_match_dialog(qapp, tmp_path) -> None:
    from audible_renamer.gui.match_dialog import MatchDialog
    from audible_renamer.models import LibraryBook, ScannedBook

    book = ScannedBook(folder=tmp_path / "x", audio_files=[])
    library = [
        LibraryBook(asin="B1", title="A Book", authors=("An Author",)),
        LibraryBook(asin="B2", title="Other Book", authors=("Someone",)),
    ]
    dialog = MatchDialog(book, library)
    dialog.list_widget.setCurrentRow(0)
    selected = dialog.selected_book()
    assert selected is not None
    assert selected.asin == "B1"


def test_match_dialog_source_selector(qapp, tmp_path) -> None:
    from audible_renamer.gui.match_dialog import MatchDialog
    from audible_renamer.models import LibraryBook, ScannedBook

    book = ScannedBook(folder=tmp_path / "x", audio_files=[])
    library = [LibraryBook(asin="B1", title="A Book", authors=("An Author",))]
    online = [
        (
            LibraryBook(
                asin="GB:1",
                title="Online Book",
                authors=("Other Author",),
                source="Google Books",
            ),
            0.8,
            "Google Books: title 80%",
        ),
        (
            LibraryBook(
                asin="LX:1",
                title="Libex Book",
                authors=("Third Author",),
                source="Libex",
            ),
            0.7,
            "Libex: title 70%",
        ),
    ]
    dialog = MatchDialog(book, library, online_candidates=online)
    labels = [
        dialog.source_combo.itemData(index)
        for index in range(dialog.source_combo.count())
    ]
    assert labels == [None, "Audible library", "Google Books", "Libex"]

    dialog.source_combo.setCurrentIndex(dialog.source_combo.findData("Libex"))
    dialog.list_widget.setCurrentRow(0)
    selected = dialog.selected_book()
    assert selected is not None
    assert selected.source == "Libex"
    assert selected.title == "Libex Book"
