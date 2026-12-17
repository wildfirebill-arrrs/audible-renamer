"""Walk a folder tree and group audio files into books."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable

from .models import (
    AUDIO_EXTENSIONS,
    JUNK_FILENAMES,
    SUPPORT_EXTENSIONS,
    AudioFileInfo,
    ScannedBook,
)
from .tag_io import TagError, get_duration, read_tags

TagReader = Callable[[Path], dict[str, str]]
DurationReader = Callable[[Path], float | None]
ProgressCallback = Callable[[int, str], None]

_ASIN_RE = re.compile(r"\b(B0[0-9A-Z]{8})\b", re.IGNORECASE)
_SKIP_DIRS = {"__MACOSX", "$RECYCLE.BIN", "System Volume Information"}
_JUNK_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}


def asin_from_text(*texts: str) -> str:
    for text in texts:
        match = _ASIN_RE.search(text or "")
        if match:
            return match.group(1).upper()
    return ""


def _is_audio(name: str) -> bool:
    return Path(name).suffix.lower() in AUDIO_EXTENSIONS


def scan_folder(
    root: Path,
    *,
    tag_reader: TagReader = read_tags,
    duration_reader: DurationReader = get_duration,
    progress: ProgressCallback | None = None,
) -> list[ScannedBook]:
    """Return every book folder under *root* (one folder with audio = one book)."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"Not a folder: {root}")

    books: list[ScannedBook] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not d.startswith(".") and d not in _SKIP_DIRS
        )
        audio_names = sorted(
            (
                name
                for name in filenames
                if _is_audio(name) and not name.startswith(".")
            ),
            key=lambda n: n.casefold(),
        )
        if not audio_names:
            continue
        folder = Path(dirpath)
        files: list[AudioFileInfo] = []
        for name in audio_names:
            path = folder / name
            try:
                tags = tag_reader(path)
            except TagError:
                tags = {}
            files.append(
                AudioFileInfo(path=path, tags=tags, duration_sec=duration_reader(path))
            )
        primary = files[0]
        tags = primary.tags
        extra_files = sorted(
            (
                folder / name
                for name in filenames
                if Path(name).suffix.lower() in SUPPORT_EXTENSIONS
                and name.casefold() not in _JUNK_FILES
                and not name.startswith(".")
            ),
            key=lambda p: p.name.casefold(),
        )
        junk_files = sorted(
            (
                folder / name
                for name in filenames
                if name.casefold() in JUNK_FILENAMES
            ),
            key=lambda p: p.name.casefold(),
        )
        book = ScannedBook(
            folder=folder,
            audio_files=files,
            extra_files=extra_files,
            junk_files=junk_files,
            asin=tags.get("asin", "") or asin_from_text(folder.name, *audio_names),
            tag_title=tags.get("title", ""),
            tag_author=tags.get("author", "") or tags.get("album_artist", ""),
            tag_album=tags.get("album", ""),
            tag_series=tags.get("series", ""),
            tag_series_index=tags.get("series_index", ""),
        )
        books.append(book)
        if progress is not None:
            progress(len(books), str(folder))

    books.sort(key=lambda b: str(b.folder).casefold())
    return books
