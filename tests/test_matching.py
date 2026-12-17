"""Tests for matching scanned books against the Audible library."""

from __future__ import annotations

from pathlib import Path

from audible_renamer.matching import (
    best_match,
    clean_folder_hint,
    normalize_text,
    score_match,
    search_library,
    similarity,
)
from audible_renamer.models import LibraryBook, ScannedBook


def make_book(
    folder: str = "Some Book",
    *,
    title: str = "",
    author: str = "",
    album: str = "",
    asin: str = "",
) -> ScannedBook:
    return ScannedBook(
        folder=Path("G:/audiobooks") / folder,
        audio_files=[],
        asin=asin,
        tag_title=title,
        tag_author=author,
        tag_album=album,
    )


def make_lib(
    title: str,
    *,
    asin: str = "B000000001",
    authors: tuple[str, ...] = (),
    series: str = "",
) -> LibraryBook:
    return LibraryBook(
        asin=asin,
        title=title,
        authors=authors,
        series_title=series,
    )


def test_normalize_text() -> None:
    assert normalize_text("The Way of Kings & Stormlight!") == "the way of kings and stormlight"
    assert normalize_text("Café") == "cafe"
    assert normalize_text("") == ""


def test_clean_folder_hint_strips_noise() -> None:
    hint = clean_folder_hint("Brandon Sanderson - The Way of Kings (2008) [B003ZWFO7E]")
    assert hint == "brandon sanderson the way of kings"


def test_similarity_exact() -> None:
    assert similarity("Hello World", "hello world") == 1.0


def test_asin_match_wins() -> None:
    book = make_book(asin="B003ZWFO7E")
    lib = make_lib("Completely Different", asin="B003ZWFO7E")
    score, reason = score_match(book, lib)
    assert score == 1.0
    assert reason == "ASIN match"


def test_title_and_author_score() -> None:
    book = make_book(title="The Way of Kings", author="Brandon Sanderson")
    lib = make_lib("The Way of Kings", authors=("Brandon Sanderson",))
    score, reason = score_match(book, lib)
    assert score > 0.85
    assert "title" in reason


def test_best_match_picks_best() -> None:
    book = make_book(title="The Way of Kings", author="Brandon Sanderson")
    library = [
        make_lib("Elantris", authors=("Brandon Sanderson",)),
        make_lib("The Way of Kings", authors=("Brandon Sanderson",)),
        make_lib("Mistborn", authors=("Brandon Sanderson",)),
    ]
    match = best_match(book, library)
    assert match.library_book is not None
    assert match.library_book.title == "The Way of Kings"
    assert match.score > 0.8


def test_best_match_respects_min_score() -> None:
    book = make_book(title="Completely Unrelated Name")
    library = [make_lib("Another Book Entirely", authors=("Nobody",))]
    assert best_match(book, library).library_book is None


def test_best_match_empty_library() -> None:
    assert best_match(make_book(), []).library_book is None


def test_search_library_by_author() -> None:
    library = [
        make_lib("Elantris", authors=("Brandon Sanderson",)),
        make_lib("The Hobbit", authors=("J. R. R. Tolkien",)),
    ]
    results = search_library("sanderson", library)
    assert results and results[0].title == "Elantris"


def test_search_library_by_asin() -> None:
    library = [make_lib("A", asin="B00AAAAAAA"), make_lib("B", asin="B00BBBBBBB")]
    results = search_library("B00BBBBBBB", library)
    assert [b.title for b in results] == ["B"]


def test_search_library_empty_query_returns_all() -> None:
    library = [make_lib("A"), make_lib("B")]
    assert len(search_library("", library)) == 2
