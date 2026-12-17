"""Fuzzy matching of scanned audiobooks against the Audible library."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .models import BookMatch, LibraryBook, ScannedBook

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_BRACKET_RE = re.compile(r"[\[(][^)\]]*[\])]")
_ASIN_RE = re.compile(r"\b(B0[0-9A-Z]{8})\b", re.IGNORECASE)
_NOISE_WORDS = {
    "audiobook",
    "audio book",
    "unabridged",
    "abridged",
    "a novel",
    "mp3",
    "m4b",
    "m4a",
}


def normalize_text(text: str) -> str:
    """Lowercase, strip accents/punctuation and collapse whitespace."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def clean_folder_hint(folder_name: str) -> str:
    """Strip typical release noise from a folder name before matching."""
    name = _BRACKET_RE.sub(" ", folder_name)
    name = _YEAR_RE.sub(" ", name)
    name = _ASIN_RE.sub(" ", name)
    norm = normalize_text(name)
    words = [w for w in norm.split() if w not in _NOISE_WORDS]
    return " ".join(words)


def similarity(a: str, b: str) -> float:
    """Blend sequence similarity with token overlap, 0..1."""
    a, b = normalize_text(a), normalize_text(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    ta, tb = set(a.split()), set(b.split())
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(ratio, jaccard)


def _title_similarity(book: ScannedBook, lib: LibraryBook) -> float:
    candidates = [lib.title]
    if lib.subtitle:
        candidates.append(f"{lib.title} {lib.subtitle}")
    hints = [h for h in (book.tag_title, book.tag_album, book.folder.name) if h]
    best = 0.0
    for hint in hints:
        hint_clean = clean_folder_hint(hint)
        for candidate in candidates:
            best = max(best, similarity(hint_clean, candidate))
    return best


def _author_similarity(book: ScannedBook, lib: LibraryBook) -> float | None:
    hint = normalize_text(book.tag_author)
    if not hint or not lib.authors:
        return None
    best = 0.0
    for author in lib.authors:
        best = max(best, similarity(hint, author))
        # "Sanderson, Brandon" style hints
        last_first = " ".join(reversed(normalize_text(author).split(", ")))
        best = max(best, similarity(hint, last_first))
    return best


def _series_bonus(book: ScannedBook, lib: LibraryBook) -> float:
    if not lib.series_title:
        return 0.0
    haystack = normalize_text(f"{book.folder.name} {book.tag_series}")
    if normalize_text(lib.series_title) in haystack:
        return 1.0
    return 0.0


def score_match(book: ScannedBook, lib: LibraryBook) -> tuple[float, str]:
    """Return (score 0..1, human readable reason)."""
    if book.asin and lib.asin and book.asin.upper() == lib.asin.upper():
        return 1.0, "ASIN match"

    title = _title_similarity(book, lib)
    author = _author_similarity(book, lib)
    series = _series_bonus(book, lib)

    if author is not None:
        total = 0.62 * title + 0.28 * author + 0.10 * series
        reason = f"title {title:.0%}, author {author:.0%}"
    else:
        total = 0.85 * title + 0.15 * series
        reason = f"title {title:.0%}"
    if series:
        reason += ", series"
    return min(total, 0.99), reason


def best_match(
    book: ScannedBook,
    library: list[LibraryBook],
    *,
    min_score: float = 0.55,
) -> BookMatch:
    """Return the best library match for *book* (or an empty match)."""
    best: LibraryBook | None = None
    best_score = 0.0
    best_reason = ""
    for candidate in library:
        score, reason = score_match(book, candidate)
        if score > best_score:
            best, best_score, best_reason = candidate, score, reason
    if best is None or best_score < min_score:
        return BookMatch(book=book)
    return BookMatch(book=book, library_book=best, score=best_score, reason=best_reason)


def search_library(
    query: str, library: list[LibraryBook], *, limit: int = 50
) -> list[LibraryBook]:
    """Rank the library against a free-text query (title/author/series/ASIN)."""
    query = query.strip()
    if not query:
        return library[:limit]
    if _ASIN_RE.fullmatch(query.replace(" ", "")):
        asin = query.replace(" ", "").upper()
        return [b for b in library if b.asin.upper() == asin][:limit]
    scored: list[tuple[float, LibraryBook]] = []
    for lib in library:
        hay_stack = " ".join(
            [lib.title, lib.subtitle, lib.author, lib.series_title, lib.asin]
        )
        score = max(
            similarity(query, lib.title),
            similarity(query, hay_stack) * 0.9,
        )
        if normalize_text(query) in normalize_text(hay_stack):
            score = max(score, 0.8)
        if score > 0.2:
            scored.append((score, lib))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [lib for _, lib in scored[:limit]]
