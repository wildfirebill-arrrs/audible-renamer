"""Tests for the Audible service wrapper (no network)."""

from __future__ import annotations

from pathlib import Path

from audible_renamer.audible_service import AudibleService, normalize_item
from audible_renamer.models import LibraryBook

SAMPLE_ITEM = {
    "asin": "B003ZWFO7E",
    "title": "The Way of Kings",
    "subtitle": "Book One of the Stormlight Archive",
    "authors": [{"asin": "A1", "name": "Brandon Sanderson"}],
    "narrators": [{"name": "Michael Kramer"}, {"name": "Kate Reading"}],
    "series": [{"asin": "S1", "title": "The Stormlight Archive", "sequence": "1"}],
    "publisher_name": "Macmillan Audio",
    "release_date": "2010-08-31",
    "language": "english",
    "runtime_length_min": 2735,
    "product_images": {"500": "https://example.com/cover.jpg"},
    "merchandising_summary": "<p>Epic <b>fantasy</b>.</p>",
    "category_ladders": [
        {"ladder": [{"name": "Science Fiction & Fantasy"}, {"name": "Fantasy"}]}
    ],
}


def test_normalize_item() -> None:
    book = normalize_item(SAMPLE_ITEM)
    assert book.asin == "B003ZWFO7E"
    assert book.title == "The Way of Kings"
    assert book.subtitle == "Book One of the Stormlight Archive"
    assert book.authors == ("Brandon Sanderson",)
    assert book.narrators == ("Michael Kramer", "Kate Reading")
    assert book.series_title == "The Stormlight Archive"
    assert book.series_sequence == "1"
    assert book.publisher == "Macmillan Audio"
    assert book.year == "2010"
    assert book.language == "english"
    assert book.runtime_min == 2735
    assert book.cover_url == "https://example.com/cover.jpg"
    assert book.description == "Epic fantasy."
    assert book.genres == ("Science Fiction & Fantasy", "Fantasy")


def test_normalize_item_is_defensive() -> None:
    book = normalize_item({"asin": "B000000001", "title": "Bare"})
    assert book.authors == ()
    assert book.series_title == ""
    assert book.runtime_min is None
    assert book.cover_url == ""


def test_parse_payload_raw_items() -> None:
    books = AudibleService._parse_payload({"items": [SAMPLE_ITEM]})
    assert len(books) == 1
    assert books[0].title == "The Way of Kings"


def test_parse_payload_bare_list() -> None:
    books = AudibleService._parse_payload([SAMPLE_ITEM])
    assert len(books) == 1


def test_parse_payload_cache_roundtrip() -> None:
    book = normalize_item(SAMPLE_ITEM)
    books = AudibleService._parse_payload({"library": [book.to_dict()]})
    assert books == [book]


def test_parse_payload_garbage() -> None:
    assert AudibleService._parse_payload("nope") == []
    assert AudibleService._parse_payload({"items": ["nope", 42]}) == []


def test_cache_save_and_load(tmp_path: Path) -> None:
    service = AudibleService(
        auth_path=tmp_path / "auth.json", cache_path=tmp_path / "library.json"
    )
    assert service.load_cache() == []
    assert service.cache_saved_at() == ""
    books = [normalize_item(SAMPLE_ITEM)]
    service.save_cache(books)
    assert service.load_cache() == books
    assert service.cache_saved_at()


def test_has_auth_and_sign_out(tmp_path: Path) -> None:
    auth_path = tmp_path / "auth.json"
    service = AudibleService(auth_path=auth_path, cache_path=tmp_path / "lib.json")
    assert not service.has_auth()
    auth_path.write_text("{}")
    assert service.has_auth()
    service.sign_out()
    assert not service.has_auth()
    service.sign_out()  # idempotent


def test_library_book_dict_roundtrip() -> None:
    book = LibraryBook(asin="B1", title="T", authors=("A",), genres=("G",))
    assert LibraryBook.from_dict(book.to_dict()) == book
