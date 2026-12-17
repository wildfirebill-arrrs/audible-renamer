"""Shared data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class LibraryBook:
    """A single audiobook from the user's Audible library."""

    asin: str
    title: str
    subtitle: str = ""
    authors: tuple[str, ...] = ()
    narrators: tuple[str, ...] = ()
    series_title: str = ""
    series_sequence: str = ""
    publisher: str = ""
    year: str = ""
    language: str = ""
    runtime_min: int | None = None
    cover_url: str = ""
    description: str = ""
    genres: tuple[str, ...] = ()
    source: str = ""
    explicit: bool = False

    @property
    def author(self) -> str:
        return ", ".join(self.authors)

    @property
    def narrator(self) -> str:
        return ", ".join(self.narrators)

    @property
    def full_title(self) -> str:
        if self.subtitle:
            return f"{self.title}: {self.subtitle}"
        return self.title

    @property
    def series_index(self) -> str:
        return self.series_sequence

    def to_dict(self) -> dict[str, Any]:
        return {
            "asin": self.asin,
            "title": self.title,
            "subtitle": self.subtitle,
            "authors": list(self.authors),
            "narrators": list(self.narrators),
            "series_title": self.series_title,
            "series_sequence": self.series_sequence,
            "publisher": self.publisher,
            "year": self.year,
            "language": self.language,
            "runtime_min": self.runtime_min,
            "cover_url": self.cover_url,
            "description": self.description,
            "genres": list(self.genres),
            "source": self.source,
            "explicit": self.explicit,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LibraryBook":
        return cls(
            asin=str(data.get("asin") or ""),
            title=str(data.get("title") or ""),
            subtitle=str(data.get("subtitle") or ""),
            authors=tuple(str(a) for a in data.get("authors") or ()),
            narrators=tuple(str(n) for n in data.get("narrators") or ()),
            series_title=str(data.get("series_title") or ""),
            series_sequence=str(data.get("series_sequence") or ""),
            publisher=str(data.get("publisher") or ""),
            year=str(data.get("year") or ""),
            language=str(data.get("language") or ""),
            runtime_min=data.get("runtime_min"),
            cover_url=str(data.get("cover_url") or ""),
            description=str(data.get("description") or ""),
            genres=tuple(str(g) for g in data.get("genres") or ()),
            source=str(data.get("source") or ""),
            explicit=bool(data.get("explicit", False)),
        )


AUDIO_EXTENSIONS = frozenset(
    {
        ".m4b",
        ".m4a",
        ".mp3",
        ".flac",
        ".ogg",
        ".oga",
        ".opus",
        ".aac",
        ".wav",
        ".wma",
    }
)

SUPPORT_EXTENSIONS = frozenset(
    {
        ".cue",
        ".m3u",
        ".m3u8",
        ".json",
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".gif",
        ".bmp",
        ".pdf",
        ".nfo",
        ".txt",
        ".log",
        ".sfv",
        ".opf",
    }
)

#: Windows folder-decoration files that can be safely removed.
JUNK_FILENAMES = frozenset({"desktop.ini", "icon.ico"})

_EXPLICIT_GENRE_WORDS = ("erotica", "erotic", "explicit", "porn", "sexual")


def explicit_from_genres(genres: object) -> bool:
    """Heuristic: does a genre list suggest sexually explicit content?"""
    if isinstance(genres, str):
        genres = (genres,)
    for genre in genres or ():  # type: ignore[union-attr]
        low = str(genre).casefold()
        if any(word in low for word in _EXPLICIT_GENRE_WORDS):
            return True
    return False


@dataclass(slots=True)
class AudioFileInfo:
    """One audio file inside a scanned book folder."""

    path: Path
    tags: dict[str, str] = field(default_factory=dict)
    duration_sec: float | None = None


@dataclass(slots=True)
class ScannedBook:
    """An audiobook on disk, represented by its containing folder."""

    folder: Path
    audio_files: list[AudioFileInfo]
    extra_files: list[Path] = field(default_factory=list)
    junk_files: list[Path] = field(default_factory=list)
    asin: str = ""
    tag_title: str = ""
    tag_author: str = ""
    tag_album: str = ""
    tag_series: str = ""
    tag_series_index: str = ""

    @property
    def display_name(self) -> str:
        return self.folder.name

    @property
    def primary_file(self) -> AudioFileInfo | None:
        return self.audio_files[0] if self.audio_files else None

    @property
    def best_title_hint(self) -> str:
        return self.tag_title or self.tag_album or self.folder.name

    @property
    def best_author_hint(self) -> str:
        return self.tag_author


@dataclass(slots=True)
class BookMatch:
    """A scanned book paired with an Audible library entry (or not)."""

    book: ScannedBook
    library_book: LibraryBook | None = None
    score: float = 0.0
    reason: str = ""
    manual: bool = False
    ignored: bool = False

    @property
    def confidence_label(self) -> str:
        if self.library_book is None:
            return ""
        if self.manual:
            return "manual"
        if self.score >= 0.9:
            return "excellent"
        if self.score >= 0.75:
            return "good"
        if self.score >= 0.6:
            return "fair"
        return "poor"


@dataclass(slots=True)
class RenameOp:
    """A single file/folder rename."""

    kind: str  # "file" | "folder"
    src: Path
    dst: Path

    @property
    def is_noop(self) -> bool:
        return str(self.src) == str(self.dst)


@dataclass(slots=True)
class TagUpdate:
    """Metadata that will be written to one audio file."""

    path: Path
    fields: dict[str, str]
    cover_url: str = ""
    cover_file: Path | None = None


@dataclass(slots=True)
class ContentUpdate:
    """A text file (cue/playlist) whose contents need rewriting."""

    path: Path
    old_text: str
    new_text: str
    encoding: str = "utf-8"


@dataclass(slots=True)
class FileCreate:
    """A text file (NFO) that will be created during a batch.

    ``old_text`` is set when an existing file will be overwritten, so undo can
    restore it instead of deleting the file.
    """

    path: Path
    text: str
    old_text: str | None = None
    encoding: str = "utf-8"


@dataclass(slots=True)
class FileDelete:
    """A junk file (desktop.ini / icon.ico) that will be removed."""

    path: Path


@dataclass(slots=True)
class PlannedBook:
    """Everything that will happen for one selected book."""

    match: BookMatch
    fields: dict[str, str]
    folder_op: RenameOp | None = None
    file_ops: list[RenameOp] = field(default_factory=list)
    tag_updates: list[TagUpdate] = field(default_factory=list)
    content_updates: list[ContentUpdate] = field(default_factory=list)
    created_files: list[FileCreate] = field(default_factory=list)
    deleted_files: list[FileDelete] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def has_work(self) -> bool:
        if self.problems:
            return False
        if self.folder_op and not self.folder_op.is_noop:
            return True
        if any(not op.is_noop for op in self.file_ops):
            return True
        return (
            bool(self.tag_updates)
            or bool(self.content_updates)
            or bool(self.created_files)
            or bool(self.deleted_files)
        )

    @property
    def status(self) -> str:
        if self.problems:
            return "; ".join(self.problems)
        if not self.has_work:
            return "No change"
        parts = []
        if any(not op.is_noop for op in self.file_ops):
            parts.append("rename files")
        if self.folder_op and not self.folder_op.is_noop:
            parts.append(
                "create folder & move files"
                if self.folder_op.kind == "create"
                else "rename folder"
            )
        if self.content_updates:
            parts.append("update cue/playlist refs")
        if self.created_files:
            parts.append("create NFO")
        if self.deleted_files:
            parts.append("delete junk files")
        if self.tag_updates:
            parts.append("write tags")
        return "Ready: " + ", ".join(parts)
