"""Reading and writing audiobook metadata with mutagen.

All functions speak a single normalised vocabulary of tag fields so the rest
of the app never has to care whether a book is m4b, mp3 or flac::

    title, subtitle, author, album_artist, album, narrator, series,
    series_index, year, genre, comment, asin, description, publisher, language

Empty strings mean "remove this field" when writing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC,
    COMM,
    GRP1,
    ID3,
    TALB,
    TCOM,
    TCON,
    TDRC,
    TIT1,
    TIT2,
    TIT3,
    TLAN,
    TPE1,
    TPE2,
    TPUB,
    TXXX,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

TAG_FIELDS = (
    "title",
    "subtitle",
    "author",
    "album_artist",
    "album",
    "narrator",
    "series",
    "series_index",
    "year",
    "genre",
    "comment",
    "asin",
    "description",
    "publisher",
    "language",
    "explicit",
)

_ASIN_RE = re.compile(r"\b(B0[0-9A-Z]{8})\b", re.IGNORECASE)

_MP4_TEXT = {
    "title": "\xa9nam",
    "author": "\xa9ART",
    "album_artist": "aART",
    "album": "\xa9alb",
    "narrator": "\xa9wrt",
    "year": "\xa9day",
    "genre": "\xa9gen",
    "comment": "\xa9cmt",
    "description": "desc",
}
_MP4_FREEFORM = {
    "subtitle": "SUBTITLE",
    "series": "SERIES",
    "series_index": "SERIES-PART",
    "asin": "ASIN",
    "publisher": "PUBLISHER",
    "language": "LANGUAGE",
}

_ID3_TEXT = {
    "title": TIT2,
    "subtitle": TIT3,
    "author": TPE1,
    "album_artist": TPE2,
    "album": TALB,
    "narrator": TCOM,
    "year": TDRC,
    "genre": TCON,
    "publisher": TPUB,
    "language": TLAN,
    "series": TIT1,
}
_ID3_TXXX = {
    "series": "SERIES",
    "series_index": "SERIES-PART",
    "asin": "ASIN",
    "subtitle": "SUBTITLE",
    "narrator": "NARRATOR",
    "description": "DESCRIPTION",
    "language": "LANGUAGE",
    "publisher": "PUBLISHER",
}
_VORBIS_KEYS = {
    "title": "TITLE",
    "subtitle": "SUBTITLE",
    "author": "ARTIST",
    "album_artist": "ALBUMARTIST",
    "album": "ALBUM",
    "narrator": "NARRATOR",
    "series": "SERIES",
    "series_index": "SERIES-PART",
    "year": "DATE",
    "genre": "GENRE",
    "comment": "COMMENT",
    "asin": "ASIN",
    "description": "DESCRIPTION",
    "publisher": "PUBLISHER",
    "language": "LANGUAGE",
}


class TagError(RuntimeError):
    """Raised when a file's tags cannot be read or written."""


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def _text(value: Any) -> str:
    value = _first(value)
    if value is None:
        return ""
    if isinstance(value, MP4FreeForm):
        try:
            return value.decode("utf-8", "replace")
        except Exception:  # pragma: no cover - defensive
            return ""
    return str(value).strip()


def _asin_from_text(text: str) -> str:
    match = _ASIN_RE.search(text or "")
    return match.group(1).upper() if match else ""


def read_tags(path: Path) -> dict[str, str]:
    """Return the normalised tag fields for one audio file."""
    path = Path(path)
    try:
        audio = mutagen.File(path, easy=False)
    except Exception as exc:  # noqa: BLE001 - mutagen raises many types
        raise TagError(f"Cannot read tags from {path.name}: {exc}") from exc
    if audio is None:
        raise TagError(f"Unsupported or unreadable audio file: {path.name}")

    result = {field: "" for field in TAG_FIELDS}

    if isinstance(audio, MP4):
        tags = audio.tags or {}
        for field, key in _MP4_TEXT.items():
            result[field] = _text(tags.get(key))
        for field, name in _MP4_FREEFORM.items():
            result[field] = _text(tags.get(f"----:com.apple.iTunes:{name}"))
        movement_name = _text(tags.get("\xa9mvn"))
        if movement_name and not result["series"]:
            result["series"] = movement_name
        movement_index = _first(tags.get("\xa9mvi"))
        if movement_index is not None and not result["series_index"]:
            result["series_index"] = str(movement_index)
        advisory = _first(tags.get("rtng"))
        if advisory is not None and str(advisory) == "1":
            result["explicit"] = "1"
    elif isinstance(audio, ID3) or (hasattr(audio, "tags") and isinstance(audio.tags, ID3)):
        tags = audio.tags
        for field, frame_cls in _ID3_TEXT.items():
            frame = tags.get(frame_cls.__name__)
            if frame is not None:
                result[field] = str(frame.text[0]).strip() if frame.text else ""
        for field, desc in _ID3_TXXX.items():
            frame = tags.get(f"TXXX:{desc}")
            if frame is not None and frame.text:
                result[field] = str(frame.text[0]).strip()
        comm = tags.get("COMM::eng") or next(
            (t for k, t in tags.items() if k.startswith("COMM")), None
        )
        if comm is not None and comm.text:
            result["comment"] = str(comm.text[0]).strip()
        advisory = tags.get("TXXX:ITUNESADVISORY")
        if advisory is not None and advisory.text and str(advisory.text[0]) == "1":
            result["explicit"] = "1"
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        tags = audio.tags or {}
        for field, key in _VORBIS_KEYS.items():
            result[field] = _text(tags.get(key))
        if not result["album"]:
            result["album"] = _text(tags.get("ALBUM"))
        if _text(tags.get("ITUNESADVISORY")) == "1":
            result["explicit"] = "1"
    else:  # pragma: no cover - rare formats
        tags = getattr(audio, "tags", None) or {}
        for field in ("title", "artist", "album"):
            try:
                result[field] = _text(tags.get(field))
            except Exception:
                pass

    if not result["asin"]:
        result["asin"] = _asin_from_text(result["comment"])
    if result["asin"]:
        result["asin"] = result["asin"].upper()

    # Convenience fallbacks so matching has something to work with.
    if not result["author"] and result["album_artist"]:
        result["author"] = result["album_artist"]
    if not result["album"] and result["title"]:
        result["album"] = result["title"]
    return result


def get_duration(path: Path) -> float | None:
    try:
        audio = mutagen.File(path)
        if audio is not None and audio.info is not None:
            return float(audio.info.length)
    except Exception:  # noqa: BLE001 - duration is best effort
        pass
    return None


_MEDIA_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}


def media_info(path: Path) -> dict[str, Any]:
    """Technical info for one file: duration, codec, bitrate, sample rate, channels.

    Cached by (path, mtime, size) so repeated rename previews stay fast.
    """
    path = Path(path)
    empty: dict[str, Any] = {
        "duration": None,
        "codec": "",
        "bitrate": None,
        "sample_rate": None,
        "channels": None,
    }
    try:
        stat = path.stat()
    except OSError:
        return empty
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _MEDIA_CACHE.get(key)
    if cached is not None:
        return dict(cached)
    result = dict(empty)
    try:
        audio = mutagen.File(path)
        if audio is not None and audio.info is not None:
            info = audio.info
            result["duration"] = getattr(info, "length", None)
            result["bitrate"] = getattr(info, "bitrate", None)
            result["sample_rate"] = getattr(info, "sample_rate", None)
            result["channels"] = getattr(info, "channels", None)
            result["codec"] = type(audio).__name__
    except Exception:  # noqa: BLE001 - media info is best effort
        pass
    if len(_MEDIA_CACHE) > 4096:
        _MEDIA_CACHE.clear()
    _MEDIA_CACHE[key] = result
    return dict(result)


def write_tags(
    path: Path,
    fields: dict[str, str],
    *,
    cover_data: bytes | None = None,
    cover_mime: str = "image/jpeg",
    dry_run: bool = False,
) -> None:
    """Write the provided normalised *fields* to one audio file.

    Only keys present in *fields* are touched; an empty value removes the tag.
    The file is saved even when all values are empty, so removals stick.
    """
    if dry_run:
        return
    path = Path(path)
    try:
        audio = mutagen.File(path, easy=False)
    except Exception as exc:  # noqa: BLE001
        raise TagError(f"Cannot open {path.name}: {exc}") from exc
    if audio is None:
        raise TagError(f"Unsupported audio file: {path.name}")

    if isinstance(audio, MP4):
        _write_mp4(audio, fields, cover_data, cover_mime)
    elif isinstance(audio, ID3) or isinstance(getattr(audio, "tags", None), ID3):
        _write_id3(audio, fields, cover_data, cover_mime)
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        _write_vorbis(audio, fields, cover_data, cover_mime)
    else:  # pragma: no cover - rare formats
        raise TagError(f"Writing tags is not supported for {path.name}")
    audio.save()


def _write_mp4(
    audio: MP4,
    fields: dict[str, str],
    cover_data: bytes | None,
    cover_mime: str,
) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    assert tags is not None
    for field, key in _MP4_TEXT.items():
        if field not in fields:
            continue
        value = fields[field]
        if value:
            tags[key] = [value]
        elif key in tags:
            del tags[key]
    for field, name in _MP4_FREEFORM.items():
        if field not in fields:
            continue
        key = f"----:com.apple.iTunes:{name}"
        value = fields[field]
        if value:
            tags[key] = [MP4FreeForm(value.encode("utf-8"))]
        elif key in tags:
            del tags[key]
    series = fields.get("series", "")
    if series:
        tags["\xa9mvn"] = [series]
    elif "\xa9mvn" in tags:
        del tags["\xa9mvn"]
    index = fields.get("series_index", "")
    if index:
        try:
            numeric = float(index)
        except ValueError:
            numeric = None
        if numeric is not None and numeric.is_integer():
            tags["\xa9mvi"] = [int(numeric)]
        elif "\xa9mvi" in tags:
            # Half-book positions have no integer movement atom; the exact
            # value still lives in the freeform SERIES-PART tag.
            del tags["\xa9mvi"]
    elif "\xa9mvi" in tags:
        del tags["\xa9mvi"]
    if "explicit" in fields:
        if fields["explicit"]:
            tags["rtng"] = [1]
        elif "rtng" in tags:
            del tags["rtng"]
    if cover_data:
        fmt = (
            MP4Cover.FORMAT_PNG
            if cover_mime == "image/png"
            else MP4Cover.FORMAT_JPEG
        )
        tags["covr"] = [MP4Cover(cover_data, imageformat=fmt)]


def _write_id3(
    audio: Any,
    fields: dict[str, str],
    cover_data: bytes | None,
    cover_mime: str,
) -> None:
    tags = audio.tags
    if tags is None:
        audio.add_tags()
        tags = audio.tags
    for field, frame_cls in _ID3_TEXT.items():
        if field not in fields:
            continue
        frame_id = frame_cls.__name__
        value = fields[field]
        if value:
            tags.setall(frame_id, [frame_cls(encoding=3, text=[value])])
        else:
            tags.delall(frame_id)
    for field, desc in _ID3_TXXX.items():
        if field not in fields:
            continue
        value = fields[field]
        if value:
            tags.setall(f"TXXX:{desc}", [TXXX(encoding=3, desc=desc, text=[value])])
        else:
            tags.delall(f"TXXX:{desc}")
    if "comment" in fields:
        value = fields["comment"]
        if value:
            tags.setall("COMM::eng", [COMM(encoding=3, lang="eng", desc="", text=[value])])
        else:
            tags.delall("COMM::eng")
    series = fields.get("series", "")
    if series:
        tags.setall("GRP1", [GRP1(encoding=3, text=[series])])
    elif "GRP1" in tags:
        del tags["GRP1"]
    if "explicit" in fields:
        if fields["explicit"]:
            tags.setall(
                "TXXX:ITUNESADVISORY",
                [
                    TXXX(
                        encoding=3, desc="ITUNESADVISORY", text=["1"]
                    )
                ],
            )
        else:
            tags.delall("TXXX:ITUNESADVISORY")
    if cover_data:
        tags.setall(
            "APIC:",
            [APIC(encoding=3, mime=cover_mime, type=3, desc="Cover", data=cover_data)],
        )


def _write_vorbis(
    audio: Any,
    fields: dict[str, str],
    cover_data: bytes | None,
    cover_mime: str,
) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    for field, key in _VORBIS_KEYS.items():
        if field not in fields:
            continue
        value = fields[field]
        if value:
            tags[key] = [value]
        elif key in tags:
            del tags[key]
    if fields.get("narrator"):
        tags["COMPOSER"] = [fields["narrator"]]
    if "explicit" in fields:
        if fields["explicit"]:
            tags["ITUNESADVISORY"] = ["1"]
        elif "ITUNESADVISORY" in tags:
            del tags["ITUNESADVISORY"]
    if cover_data and isinstance(audio, FLAC):
        picture = Picture()
        picture.type = 3
        picture.mime = cover_mime
        picture.desc = "Cover"
        picture.data = cover_data
        audio.clear_pictures()
        audio.add_picture(picture)
