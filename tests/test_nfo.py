"""Tests for NFO generation."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from audible_renamer.models import AudioFileInfo, LibraryBook, ScannedBook
from audible_renamer.nfo import (
    NfoFileInfo,
    build_nfo,
    format_duration,
    human_size,
    runtime_from_minutes,
)


def make_library_book() -> LibraryBook:
    return LibraryBook(
        asin="B003ZWFO7E",
        title="The Way of Kings",
        subtitle="Book One",
        authors=("Brandon Sanderson",),
        narrators=("Michael Kramer", "Kate Reading"),
        series_title="The Stormlight Archive",
        series_sequence="1",
        publisher="Macmillan Audio",
        year="2010",
        language="english",
        genres=("Fantasy",),
        description="Epic fantasy.",
    )


def make_scanned(folder: Path) -> ScannedBook:
    return ScannedBook(
        folder=folder,
        audio_files=[AudioFileInfo(path=folder / "book.m4b")],
    )


def sample_fields() -> dict[str, str]:
    return {
        "title": "The Way of Kings",
        "subtitle": "Book One",
        "author": "Brandon Sanderson",
        "series": "The Stormlight Archive",
        "series_index": "1",
        "narrator": "Michael Kramer, Kate Reading",
        "runtime": "2735",
        "publisher": "Macmillan Audio",
        "year": "2010",
        "language": "english",
        "genre": "Fantasy",
        "asin": "B003ZWFO7E",
    }


def sample_files() -> list[NfoFileInfo]:
    return [
        NfoFileInfo(
            name="Brandon Sanderson - The Way of Kings.m4b",
            size_bytes=1_073_741_824,
            duration_sec=164112.0,
            codec="MP4",
            bitrate=128000,
            sample_rate=44100,
            channels=2,
        )
    ]


def sample_nfo() -> str:
    return build_nfo(
        make_library_book(),
        make_scanned(Path("G:/audiobooks/The Way of Kings")),
        sample_fields(),
        sample_files(),
        generated_at=datetime(2026, 12, 14, 12, 0),
    )


def lines_starting_with(text: str, prefix: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(prefix)]


def test_header_present() -> None:
    text = sample_nfo()
    assert "AUDIOBOOK NFO" in text
    assert "Audible Renamer" in text
    assert "End of NFO" in text


def test_general_metadata_present() -> None:
    text = sample_nfo()
    checks = {
        "Title": "The Way of Kings",
        "Subtitle": "Book One",
        "Author": "Brandon Sanderson",
        "Narrator": "Michael Kramer, Kate Reading",
        "Series": "The Stormlight Archive",
        "Position": "1",
        "Publisher": "Macmillan Audio",
        "Year": "2010",
        "Runtime": "45h 35m",
        "Genre": "Fantasy",
        "ASIN": "B003ZWFO7E",
        "Source": "Audible library",
    }
    for label, value in checks.items():
        matches = lines_starting_with(text, f"  {label}")
        assert matches, f"missing field {label}"
        assert matches[0].endswith(f": {value}"), matches[0]


def test_media_details_present() -> None:
    text = sample_nfo()
    assert "1.00 GiB" in text
    assert "128 kbps" in text
    assert "44100 Hz" in text
    assert "MP4" in text
    assert "Stereo" in text


def test_description_and_files_listed() -> None:
    text = sample_nfo()
    assert "Epic fantasy." in text
    assert "» Brandon Sanderson - The Way of Kings.m4b" in text


def test_multiple_genres_listed() -> None:
    fields = sample_fields()
    fields["genres"] = "Fiction, Science Fiction, Dystopian, Post-Apocalyptic"
    text = build_nfo(
        make_library_book(),
        make_scanned(Path("G:/audiobooks/x")),
        fields,
        sample_files(),
        generated_at=datetime(2026, 12, 14),
    )
    matches = lines_starting_with(text, "  Genre")
    assert matches
    assert matches[0].endswith(
        ": Fiction, Science Fiction, Dystopian, Post-Apocalyptic"
    )


def test_empty_values_are_omitted() -> None:
    text = build_nfo(
        None,
        make_scanned(Path("G:/audiobooks/unknown")),
        {},
        [],
        generated_at=datetime(2026, 12, 14),
    )
    assert not lines_starting_with(text, "  Narrator")
    assert not lines_starting_with(text, "  ASIN")
    assert "Source" in text
    assert "Embedded tags" in text


def test_format_duration() -> None:
    assert format_duration(None) == ""
    assert format_duration(0) == ""
    assert format_duration(61) == "1m 01s"
    assert format_duration(3661) == "1h 01m 01s"


def test_human_size() -> None:
    assert human_size(0) == "0 B"
    assert human_size(512) == "512 B"
    assert human_size(1024) == "1.00 KiB"
    assert human_size(1_073_741_824) == "1.00 GiB"


def test_runtime_from_minutes() -> None:
    assert runtime_from_minutes(None) == ""
    assert runtime_from_minutes("") == ""
    assert runtime_from_minutes("90") == "1h 30m"
    assert runtime_from_minutes("45") == "45m"
    assert runtime_from_minutes("2735") == "45h 35m"


def test_nfo_is_cp437_encodable() -> None:
    # NFO viewers decode CP437; every glyph we emit must survive it.
    data = sample_nfo().encode("cp437")
    decoded = data.decode("cp437")
    assert "█" in decoded
    assert "AUDIOBOOK NFO" in decoded


def test_smart_quotes_transliterated() -> None:
    lib = make_library_book()
    lib.description = "Humanity\u2019s \u201cfuture\u201d \u2013 now\u2026"
    text = build_nfo(
        lib,
        make_scanned(Path("G:/audiobooks/x")),
        sample_fields(),
        sample_files(),
        generated_at=datetime(2026, 12, 14),
    )
    assert "Humanity's \"future\" - now..." in text
    assert "\u2019" not in text and "\u201c" not in text
    text.encode("cp437")  # must not raise
