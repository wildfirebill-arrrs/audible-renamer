"""Tests for the template engine."""

from __future__ import annotations

import pytest

from audible_renamer.template_engine import (
    DEMO_FIELDS,
    TemplateError,
    cleanup_name,
    render,
    sanitize_filename,
    split_series_index,
)


def test_render_basic_tokens() -> None:
    assert render("{author} - {title}", DEMO_FIELDS) == (
        "Brandon Sanderson - The Way of Kings"
    )


def test_render_all_genres() -> None:
    assert (
        render("{genres}", DEMO_FIELDS)
        == "Science Fiction & Fantasy, Fantasy, Epic"
    )
    assert render("{genre}", DEMO_FIELDS) == "Science Fiction & Fantasy"


def test_render_format_spec_on_string() -> None:
    fields = {"series_index": "3"}
    assert render("{series_index:0>2}", fields) == "03"


def test_render_format_spec_on_int() -> None:
    assert render("{runtime:02d}", {"runtime": 5}) == "05"


def test_empty_token_collapses_separators() -> None:
    assert render("{author} - {series} - {title}", {"author": "A", "series": "", "title": "T"}) == "A - T"


def test_empty_brackets_removed() -> None:
    assert render("{title} ({series})", {"title": "T", "series": ""}) == "T"


def test_unknown_token_raises() -> None:
    with pytest.raises(TemplateError, match="bogus"):
        render("{bogus}", {"title": "T"})


def test_unknown_token_non_strict_left_alone() -> None:
    assert render("{bogus}", {}, strict=False) == "{bogus}"


def test_escaped_braces() -> None:
    assert render("{{literal}} {title}", {"title": "T"}) == "{literal} T"


def test_cleanup_name() -> None:
    assert cleanup_name(" A --  B _ _ C ") == "A - B_C"


def test_sanitize_removes_invalid_chars() -> None:
    assert sanitize_filename('AC/DC: "Live" <1992> | ?*') == "ACDC Live 1992"


def test_sanitize_strips_trailing_dot_and_space() -> None:
    assert sanitize_filename("Book name. ") == "Book name"


def test_sanitize_reserved_name() -> None:
    assert sanitize_filename("CON") == "_CON"
    assert sanitize_filename("lpt1.m4b") == "_lpt1.m4b"


def test_sanitize_empty_falls_back() -> None:
    assert sanitize_filename(" ... ") == "Unknown"


def test_sanitize_truncates_but_keeps_extension() -> None:
    result = sanitize_filename("x" * 400 + ".m4b", max_length=180)
    assert len(result) == 180
    assert result.endswith(".m4b")


def test_split_series_index() -> None:
    assert split_series_index("2") == ("2", "02")
    assert split_series_index("2.5") == ("2.5", "02.5")
    assert split_series_index("Book 11") == ("11", "11")
    assert split_series_index("") == ("", "")


def test_split_series_index_omnibus_range() -> None:
    assert split_series_index("1-5") == ("1-5", "01-05")
    assert split_series_index("1 - 3") == ("1-3", "01-03")
    assert split_series_index("2 to 4") == ("2-4", "02-04")
    assert split_series_index("1.5-2.5") == ("1.5-2.5", "01.5-02.5")


def test_split_series_index_half_numbers() -> None:
    assert split_series_index("2.5") == ("2.5", "02.5")
    assert split_series_index(".5") == ("0.5", "00.5")
    assert split_series_index("0.5") == ("0.5", "00.5")
    assert split_series_index("10.5") == ("10.5", "10.5")
    assert split_series_index("0.5-1.5") == ("0.5-1.5", "00.5-01.5")
