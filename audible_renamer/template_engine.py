"""Template rendering, name cleanup and filesystem-safe sanitising.

Templates are plain strings with ``{token}`` placeholders, e.g.::

    {author} - {series} #{series_index} - {title}

Tokens may use a format spec understood by :func:`format`, e.g.
``{series_index:0>2}`` or ``{runtime:02d}``.  Unknown tokens raise
:class:`TemplateError` so the GUI can point at the typo instead of silently
producing broken names.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Mapping

TOKEN_HELP: "OrderedDict[str, str]" = OrderedDict(
    [
        ("author", "Author(s), comma separated"),
        ("author_sort", "Author(s) in 'Last, First' style"),
        ("title", "Book title"),
        ("subtitle", "Subtitle, if any"),
        ("full_title", "Title: Subtitle"),
        ("series", "Series name, if any"),
        ("series_index", "Position in the series (e.g. 2 or 2.5)"),
        ("series_pad", "Position padded to two digits (e.g. 02)"),
        ("narrator", "Narrator(s), comma separated"),
        ("year", "Release year"),
        ("publisher", "Publisher"),
        ("language", "Language"),
        ("runtime", "Runtime in minutes"),
        ("genre", "First genre / category"),
        ("genres", "All genres, comma separated"),
        ("explicit", "'Explicit' when the book is flagged explicit, else empty"),
        ("asin", "Audible ASIN"),
        ("part", "Part number for multi-file books"),
        ("ext", "Original file extension (files only)"),
    ]
)

FILE_PRESETS: "OrderedDict[str, str]" = OrderedDict(
    [
        ("Author - Title", "{author} - {title}"),
        ("Author - Series - Title", "{author} - {series} - {title}"),
        ("Series #N - Title - Author", "{series} #{series_index} - {title} - {author}"),
        ("Title (Author)", "{title} ({author})"),
        ("Title [ASIN]", "{title} [{asin}]"),
        ("Title - Part", "{title} - Part {part}"),
    ]
)

FOLDER_PRESETS: "OrderedDict[str, str]" = OrderedDict(
    [
        ("Author - Title", "{author} - {title}"),
        ("Author - Series - Title", "{author} - {series} - {title}"),
        ("Series #N - Title", "{series} #{series_index} - {title}"),
        ("Title (Author)", "{title} ({author})"),
        ("Author - Series", "{author} - {series}"),
    ]
)

DEMO_FIELDS: dict[str, str | int] = {
    "author": "Brandon Sanderson",
    "author_sort": "Sanderson, Brandon",
    "title": "The Way of Kings",
    "subtitle": "Book One of the Stormlight Archive",
    "full_title": "The Way of Kings: Book One of the Stormlight Archive",
    "series": "The Stormlight Archive",
    "series_index": "1",
    "series_pad": "01",
    "narrator": "Michael Kramer, Kate Reading",
    "year": "2010",
    "publisher": "Macmillan Audio",
    "language": "english",
    "runtime": 2735,
    "genre": "Science Fiction & Fantasy",
    "genres": "Science Fiction & Fantasy, Fantasy, Epic",
    "explicit": "Explicit",
    "asin": "B003ZWFO7E",
    "part": "1",
    "ext": ".m4b",
}


class TemplateError(ValueError):
    """Raised when a template references an unknown token."""


_TOKEN_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::([^{}]*))?\}")
_ESCAPE_OPEN = "\x00{\x00"
_ESCAPE_CLOSE = "\x00}\x00"


def extract_tokens(template: str) -> list[str]:
    """Return the token names used by *template* (in order, deduplicated)."""
    seen: list[str] = []
    for match in _TOKEN_RE.finditer(template):
        name = match.group(1)
        if name not in seen:
            seen.append(name)
    return seen


def render(template: str, fields: Mapping[str, object], *, strict: bool = True) -> str:
    """Render *template* with *fields*.

    Missing/empty values render as an empty string.  With ``strict=True`` an
    unknown token raises :class:`TemplateError`.
    """
    protected = template.replace("{{", _ESCAPE_OPEN).replace("}}", _ESCAPE_CLOSE)
    unknown: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        name, spec = match.group(1), match.group(2)
        if name not in fields:
            unknown.append(name)
            return match.group(0)
        value = fields[name]
        if value is None or value == "":
            return ""
        if spec:
            try:
                if isinstance(value, (int, float)):
                    return format(value, spec)
                if spec[-1] in "df" and str(value).replace(".", "", 1).isdigit():
                    return format(float(value), spec)
                return format(value, spec)
            except (ValueError, TypeError):
                return str(value)
        return str(value)

    rendered = _TOKEN_RE.sub(_replace, protected)
    if unknown and strict:
        names = ", ".join(sorted(set(unknown)))
        raise TemplateError(f"Unknown template token(s): {names}")
    rendered = rendered.replace(_ESCAPE_OPEN, "{").replace(_ESCAPE_CLOSE, "}")
    return cleanup_name(rendered)


def cleanup_name(name: str) -> str:
    """Tidy a rendered name: drop empty brackets and doubled separators."""
    name = re.sub(r"\(\s*\)|\[\s*\]|\{\s*\}", "", name)
    name = re.sub(r"(?:\s*[-–—]\s*){2,}", " - ", name)
    name = re.sub(r"(?:\s*_\s*){2,}", "_", name)
    name = re.sub(r"\s+", " ", name)
    name = re.sub(r"^[\s\-–—_.]+|[\s\-–—_.]+$", "", name)
    return name.strip()


_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"COM{i}" for i in range(1, 10)
} | {f"LPT{i}" for i in range(1, 10)}


def sanitize_filename(name: str, replacement: str = "", max_length: int = 180) -> str:
    """Make *name* safe on Windows/macOS/Linux filesystems."""
    name = _INVALID_CHARS.sub(replacement, name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    if not name:
        name = "Unknown"
    stem = name.split(".")[0].strip().upper()
    if stem in _WINDOWS_RESERVED:
        name = f"_{name}"
    if len(name) > max_length:
        head, dot, tail = name.rpartition(".")
        if dot and 0 < len(tail) <= 5:
            name = head[: max_length - len(tail) - 1].rstrip() + "." + tail
        else:
            name = name[:max_length].rstrip()
    return name


_NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"


def normalize_series_number(number: str) -> str:
    """Make a series number well formed ('.5' -> '0.5')."""
    number = str(number).strip()
    if number.startswith("."):
        number = "0" + number
    return number


def pad_series_number(number: str) -> str:
    """Zero-pad a series number to two digits ('1' -> '01', '2.5' -> '02.5')."""
    number = normalize_series_number(number)
    if "." in number:
        whole, _, frac = number.partition(".")
        return f"{int(whole):02d}.{frac}"
    return f"{int(number):02d}"


_RANGE_RE = re.compile(
    rf"({_NUMBER})\s*(?:-|–|—|to)\s*({_NUMBER})", re.IGNORECASE
)


def split_series_index(value: str) -> tuple[str, str]:
    """Return (display index, padded index) from a series sequence.

    Half-book positions and omnibus ranges are preserved:
    ``2.5`` -> ``('2.5', '02.5')`` and ``1-5`` -> ``('1-5', '01-05')``.
    """
    value = (value or "").strip()
    if not value:
        return "", ""
    match = _RANGE_RE.search(value)
    if match:
        start = normalize_series_number(match.group(1))
        end = normalize_series_number(match.group(2))
        return (
            f"{start}-{end}",
            f"{pad_series_number(start)}-{pad_series_number(end)}",
        )
    number_match = re.search(_NUMBER, value)
    if not number_match:
        return value, value
    number = normalize_series_number(number_match.group(0))
    return number, pad_series_number(number)
