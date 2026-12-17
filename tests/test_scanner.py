"""Tests for the folder scanner."""

from __future__ import annotations

from pathlib import Path

from audible_renamer.models import AUDIO_EXTENSIONS
from audible_renamer.scanner import asin_from_text, scan_folder
from audible_renamer.tag_io import TagError


def fake_tags(path: Path) -> dict[str, str]:
    return {"title": path.stem, "author": "Some Author"}


def fake_duration(path: Path) -> float:
    return 42.0


def make_tree(root: Path) -> None:
    (root / "Book One").mkdir(parents=True)
    (root / "Book One" / "part1.m4b").write_text("x")
    (root / "Book One" / "part2.mp3").write_text("x")
    (root / "Book One" / "cover.jpg").write_text("x")
    (root / "Book One" / "book.cue").write_text("x")
    (root / "Book One" / "metadata.json").write_text("{}")
    (root / "Book One" / "desktop.ini").write_text("x")
    (root / "Book One" / "icon.ico").write_text("x")
    (root / "Book One" / "Thumbs.db").write_text("x")
    (root / "Author" / "Book Two").mkdir(parents=True)
    (root / "Author" / "Book Two" / "book.m4b").write_text("x")
    (root / ".hidden").mkdir()
    (root / ".hidden" / "nope.m4b").write_text("x")


def test_scan_finds_book_folders(tmp_path: Path) -> None:
    make_tree(tmp_path)
    books = scan_folder(
        tmp_path, tag_reader=fake_tags, duration_reader=fake_duration
    )
    names = [b.folder.name for b in books]
    assert names == ["Book Two", "Book One"]
    assert len(books[1].audio_files) == 2
    assert books[1].audio_files[0].duration_sec == 42.0
    assert books[1].tag_title == "part1"


def test_scan_collects_supporting_files(tmp_path: Path) -> None:
    make_tree(tmp_path)
    books = scan_folder(tmp_path, tag_reader=fake_tags, duration_reader=fake_duration)
    book_one = next(b for b in books if b.folder.name == "Book One")
    assert [p.name for p in book_one.extra_files] == [
        "book.cue",
        "cover.jpg",
        "metadata.json",
    ]
    book_two = next(b for b in books if b.folder.name == "Book Two")
    assert book_two.extra_files == []


def test_scan_collects_junk_files(tmp_path: Path) -> None:
    make_tree(tmp_path)
    books = scan_folder(tmp_path, tag_reader=fake_tags, duration_reader=fake_duration)
    book_one = next(b for b in books if b.folder.name == "Book One")
    assert [p.name for p in book_one.junk_files] == ["desktop.ini", "icon.ico"]


def test_scan_skips_non_audio_and_hidden(tmp_path: Path) -> None:
    make_tree(tmp_path)
    books = scan_folder(tmp_path, tag_reader=fake_tags, duration_reader=fake_duration)
    assert all(b.folder.name != ".hidden" for b in books)
    assert all(
        f.path.suffix.lower() in AUDIO_EXTENSIONS
        for b in books
        for f in b.audio_files
    )


def test_scan_asin_from_folder_name(tmp_path: Path) -> None:
    folder = tmp_path / "Great Book [B0TEST1234]"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    books = scan_folder(tmp_path, tag_reader=fake_tags, duration_reader=fake_duration)
    assert books[0].asin == "B0TEST1234"


def test_scan_survives_bad_tags(tmp_path: Path) -> None:
    folder = tmp_path / "Broken"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")

    def broken(path: Path) -> dict[str, str]:
        raise TagError("nope")

    books = scan_folder(tmp_path, tag_reader=broken, duration_reader=fake_duration)
    assert len(books) == 1
    assert books[0].tag_title == ""


def test_scan_requires_directory(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(NotADirectoryError):
        scan_folder(tmp_path / "missing")


def test_scan_progress_callback(tmp_path: Path) -> None:
    make_tree(tmp_path)
    seen: list[tuple[int, str]] = []
    scan_folder(
        tmp_path,
        tag_reader=fake_tags,
        duration_reader=fake_duration,
        progress=lambda count, name: seen.append((count, name)),
    )
    assert [c for c, _ in seen] == [1, 2]


def test_asin_from_text() -> None:
    assert asin_from_text("nothing here") == ""
    assert asin_from_text("x", "Title [b0abcdefgh]") == "B0ABCDEFGH"
