"""Turn matched books into concrete rename / tag plans."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .models import (
    AudioFileInfo,
    BookMatch,
    ContentUpdate,
    FileCreate,
    FileDelete,
    LibraryBook,
    PlannedBook,
    RenameOp,
    ScannedBook,
    TagUpdate,
)
from .nfo import NFO_ENCODING, NfoFileInfo, build_nfo
from .tag_io import media_info
from .template_engine import (
    TemplateError,
    pad_series_number,
    render,
    sanitize_filename,
    split_series_index,
)

CONFLICT_SKIP = "skip"
CONFLICT_NUMBER = "number"
CONFLICT_OVERWRITE = "overwrite"
CONFLICT_CHOICES = (CONFLICT_SKIP, CONFLICT_NUMBER, CONFLICT_OVERWRITE)


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _natural_key(name: str) -> list[object]:
    return [
        int(part) if part.isdigit() else part.casefold()
        for part in re.split(r"(\d+)", name)
    ]


def author_sort(authors: tuple[str, ...]) -> str:
    parts: list[str] = []
    for name in authors:
        tokens = name.split()
        if len(tokens) > 1:
            parts.append(f"{tokens[-1]}, {' '.join(tokens[:-1])}")
        else:
            parts.append(name)
    return " & ".join(parts)


def fields_from_library(lib: LibraryBook) -> dict[str, str]:
    index, padded = series_index_for(lib)
    genre = lib.genres[0] if lib.genres else ""
    return {
        "author": lib.author,
        "author_sort": author_sort(lib.authors),
        "title": lib.title,
        "subtitle": lib.subtitle,
        "full_title": lib.full_title,
        "series": lib.series_title,
        "series_index": index,
        "series_pad": padded,
        "narrator": lib.narrator,
        "year": lib.year,
        "publisher": lib.publisher,
        "language": lib.language,
        "runtime": str(lib.runtime_min or ""),
        "genre": genre,
        "genres": ", ".join(lib.genres),
        "explicit": "Explicit" if lib.explicit else "",
        "asin": lib.asin,
        "part": "",
        "ext": "",
    }


def fields_from_book(book: ScannedBook) -> dict[str, str]:
    tags = book.primary_file.tags if book.primary_file else {}
    title = tags.get("title") or book.tag_album or book.folder.name
    author = tags.get("author") or tags.get("album_artist") or book.tag_author
    index, padded = split_series_index(tags.get("series_index") or book.tag_series_index)
    return {
        "author": author,
        "author_sort": author_sort((author,)) if author else "",
        "title": title,
        "subtitle": tags.get("subtitle", ""),
        "full_title": title,
        "series": tags.get("series") or book.tag_series,
        "series_index": index,
        "series_pad": padded,
        "narrator": tags.get("narrator", ""),
        "year": tags.get("year", ""),
        "publisher": tags.get("publisher", ""),
        "language": tags.get("language", ""),
        "runtime": "",
        "genre": tags.get("genre", ""),
        "genres": tags.get("genre", ""),
        "explicit": "Explicit" if tags.get("explicit") else "",
        "asin": tags.get("asin") or book.asin,
        "part": "",
        "ext": "",
    }


def build_fields(match: BookMatch) -> dict[str, str]:
    if match.library_book is not None:
        fields = fields_from_library(match.library_book)
    else:
        fields = fields_from_book(match.book)
    # A file's own advisory tag is newer than any library guess.
    primary = match.book.primary_file
    if primary is not None and primary.tags.get("explicit") and not fields.get("explicit"):
        fields["explicit"] = "Explicit"
    return fields


_NON_ENGLISH = {"english", "en", "eng"}

_TITLE_RANGE_RE = re.compile(
    r"\b(?:books?|vol(?:ume)?s?|parts?)\s*#?\s*(\d+(?:\.\d+)?)\s*"
    r"(?:-|–|—|to)\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def series_index_for(lib: LibraryBook) -> tuple[str, str]:
    """Series index/pad for a library book, keeping omnibus ranges.

    Falls back to a range mentioned in the title ("Books 1-5") when the
    metadata only carries a single position.
    """
    index, padded = split_series_index(lib.series_sequence)
    if lib.series_title and "-" not in index:
        match = _TITLE_RANGE_RE.search(f"{lib.title} {lib.subtitle}")
        if match:
            start, end = match.group(1), match.group(2)
            return (
                f"{start}-{end}",
                f"{pad_series_number(start)}-{pad_series_number(end)}",
            )
    return index, padded


def auto_suffix(
    fields: dict[str, str],
    template: str,
    *,
    append_series: bool = True,
    append_language: bool = True,
    append_genre: bool = True,
    append_explicit: bool = True,
) -> str:
    """Decorations appended to a rendered name.

    `` - 01`` for the series position, ``[German]``, ``[Fantasy]`` and
    ``[Explicit]`` markers.  Nothing is added when the template already places
    the token itself; standalone books get no series suffix at all.
    """
    suffix = ""
    series_pad = fields.get("series_pad", "").strip()
    if (
        append_series
        and series_pad
        and "{series_pad" not in template
        and "{series_index" not in template
    ):
        suffix += f" - {series_pad}"
    language = fields.get("language", "").strip()
    if (
        append_language
        and language
        and language.casefold() not in _NON_ENGLISH
        and "{language" not in template
    ):
        suffix += f" [{language.title()}]"
    genre = fields.get("genre", "").strip()
    if append_genre and genre and "{genre" not in template:
        suffix += f" [{genre}]"
    if append_explicit and fields.get("explicit") and "{explicit" not in template:
        suffix += " [Explicit]"
    return suffix


def tag_fields(fields: dict[str, str], library_book: LibraryBook | None) -> dict[str, str]:
    """Map rendered name fields to the normalised tag vocabulary."""
    album = fields.get("series") or fields.get("title", "")
    result = {
        "title": fields.get("title", ""),
        "subtitle": fields.get("subtitle", ""),
        "author": fields.get("author", ""),
        "album_artist": fields.get("author", ""),
        "album": album,
        "narrator": fields.get("narrator", ""),
        "series": fields.get("series", ""),
        "series_index": fields.get("series_index", ""),
        "year": fields.get("year", ""),
        "genre": fields.get("genres") or fields.get("genre", ""),
        "asin": fields.get("asin", ""),
        "publisher": fields.get("publisher", ""),
        "language": fields.get("language", ""),
    }
    if fields.get("explicit"):
        result["explicit"] = "1"
    if library_book is not None and library_book.description:
        result["description"] = library_book.description
    return result


def _numbered(path: Path, is_folder: bool, reserved: set[str]) -> Path:
    counter = 2
    while True:
        if is_folder:
            candidate = path.with_name(f"{path.name} ({counter})")
        else:
            candidate = path.with_name(f"{path.stem} ({counter}){path.suffix}")
        if not candidate.exists() and _norm(candidate) not in reserved:
            return candidate
        counter += 1


def _finalize_destination(
    src: Path | None,
    dst: Path,
    *,
    conflict: str,
    reserved: set[str],
    is_folder: bool,
    problem_sink: list[str],
    what: str,
) -> Path | None:
    if src is not None and _norm(dst) == _norm(src):
        reserved.add(_norm(dst))
        return dst
    taken = _norm(dst) in reserved
    exists = dst.exists()
    if not taken and not exists:
        reserved.add(_norm(dst))
        return dst
    if conflict == CONFLICT_NUMBER:
        dst = _numbered(dst, is_folder, reserved)
        reserved.add(_norm(dst))
        return dst
    if conflict == CONFLICT_OVERWRITE:
        reserved.add(_norm(dst))
        return dst
    reason = "already planned for another book" if taken else "already exists on disk"
    problem_sink.append(f"{what} target {reason}: {dst.name}")
    return None


IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"})
PLAYLIST_EXTENSIONS = frozenset({".cue", ".m3u", ".m3u8"})
COVER_STEMS = frozenset({"cover", "folder", "front", "album", "albumart", "artwork"})

_CUE_FILE_RE = re.compile(
    r"^(\s*FILE\s+)([\"']?)([^\"'\r\n]+)(\2)(.*)$", re.IGNORECASE | re.MULTILINE
)


def pick_cover_image(extra_files: list[Path]) -> Path | None:
    """The image most likely to be the front cover."""
    images = [p for p in extra_files if p.suffix.lower() in IMAGE_EXTENSIONS]
    if not images:
        return None
    for image in images:
        if image.stem.casefold() in COVER_STEMS:
            return image
    return images[0]


def read_text_with_encoding(path: Path) -> tuple[str, str]:
    """Read a text file, trying utf-8 then cp1252; returns (text, encoding)."""
    data = Path(path).read_bytes()
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace"), "utf-8"


def _map_audio_name(name: str, audio_map: dict[str, str]) -> str | None:
    name = name.strip()
    if not name:
        return None
    if name in audio_map:
        return audio_map[name]
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return audio_map.get(base)


def rewrite_cue(text: str, audio_map: dict[str, str]) -> str:
    """Point FILE commands in a cue sheet at the renamed audio files."""

    def replace(match: re.Match[str]) -> str:
        new_name = _map_audio_name(match.group(3), audio_map)
        if new_name is None:
            return match.group(0)
        return f'{match.group(1)}"{new_name}"{match.group(5)}'

    return _CUE_FILE_RE.sub(replace, text)


def rewrite_m3u(text: str, audio_map: dict[str, str]) -> str:
    """Point playlist entries at the renamed audio files."""
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        ending = line[len(content):]
        stripped = content.strip()
        if stripped and not stripped.startswith("#"):
            new_name = _map_audio_name(stripped, audio_map)
            if new_name is not None:
                indent = content[: len(content) - len(content.lstrip())]
                lines.append(f"{indent}{new_name}{ending}")
                continue
        lines.append(line)
    return "".join(lines)


def _plan_support_files(
    plan: PlannedBook,
    book: ScannedBook,
    final_folder: Path,
    base_name: str,
    reserved: set[str],
    conflict: str,
) -> dict[Path, Path]:
    """Plan companion files (cue/playlists/images/…) and return old->final paths."""
    planned: dict[Path, Path] = {}
    extras = sorted(book.extra_files, key=lambda p: _natural_key(p.name))
    if not extras:
        return planned
    audio_map = {
        op.src.name: op.dst.name
        for op in plan.file_ops
        if op.kind == "file" and op.src.name != op.dst.name
    }
    cover = pick_cover_image(extras)
    playlists = [p for p in extras if p.suffix.lower() in PLAYLIST_EXTENSIONS]
    first_playlist = playlists[0] if playlists else None
    metadata_json = next(
        (p for p in extras if p.suffix.lower() == ".json" and p.stem.casefold() == "metadata"),
        None,
    )

    for extra in extras:
        desired = extra.name
        if extra == first_playlist and base_name:
            desired = f"{base_name}{extra.suffix}"
        elif extra == metadata_json and base_name:
            desired = f"{base_name}.json"
        elif extra == cover and extra.stem.casefold() not in COVER_STEMS:
            desired = f"cover{extra.suffix}"
        destination = _finalize_destination(
            extra,
            final_folder / desired,
            conflict=conflict,
            reserved=reserved,
            is_folder=False,
            problem_sink=plan.problems,
            what=f"Support file '{extra.name}'",
        )
        if destination is None:
            continue
        planned[extra] = destination
        if _norm(destination) != _norm(extra):
            plan.file_ops.append(
                RenameOp(kind="support", src=extra, dst=destination)
            )

    if audio_map:
        for playlist in playlists:
            final_path = planned.get(playlist)
            if final_path is None:
                final_path = final_folder / playlist.name
            try:
                old_text, encoding = read_text_with_encoding(playlist)
            except OSError:
                continue
            if playlist.suffix.lower() == ".cue":
                new_text = rewrite_cue(old_text, audio_map)
            else:
                new_text = rewrite_m3u(old_text, audio_map)
            if new_text != old_text:
                plan.content_updates.append(
                    ContentUpdate(
                        path=final_path,
                        old_text=old_text,
                        new_text=new_text,
                        encoding=encoding,
                    )
                )
    return planned


def nfo_text_for_plan(plan: PlannedBook) -> str:
    """Render the NFO document for an already-built plan."""
    audio_files = sorted(
        plan.match.book.audio_files, key=lambda a: _natural_key(a.path.name)
    )
    file_ops = [op for op in plan.file_ops if op.kind == "file"]
    infos: list[NfoFileInfo] = []
    for audio, op in zip(audio_files, file_ops):
        media = media_info(audio.path)
        try:
            size = audio.path.stat().st_size
        except OSError:
            size = 0
        infos.append(
            NfoFileInfo(
                name=op.dst.name,
                size_bytes=size,
                duration_sec=media["duration"],
                codec=media["codec"],
                bitrate=media["bitrate"],
                sample_rate=media["sample_rate"],
                channels=media["channels"],
            )
        )
    return build_nfo(plan.match.library_book, plan.match.book, plan.fields, infos)


def build_plan(
    match: BookMatch,
    *,
    file_template: str,
    folder_template: str,
    rename_files: bool = True,
    rename_folder: bool = True,
    rename_supporting: bool = True,
    delete_junk: bool = True,
    append_series: bool = True,
    append_language: bool = True,
    append_genre: bool = True,
    append_explicit: bool = True,
    create_nfo: bool = False,
    write_tags: bool = False,
    embed_cover: bool = False,
    scan_root: Path | None = None,
    conflict: str = CONFLICT_SKIP,
    reserved: set[str] | None = None,
) -> PlannedBook:
    book = match.book
    fields = build_fields(match)
    plan = PlannedBook(match=match, fields=fields)
    reserved = reserved if reserved is not None else set()

    is_scan_root = scan_root is not None and _norm(book.folder) == _norm(scan_root)

    folder_name = ""
    if rename_folder and folder_template.strip():
        try:
            folder_name = sanitize_filename(
                render(folder_template, fields)
                + auto_suffix(
                    fields,
                    folder_template,
                    append_series=append_series,
                    append_language=append_language,
                    append_genre=append_genre,
                    append_explicit=append_explicit,
                )
            )
        except TemplateError as exc:
            plan.problems.append(str(exc))
            return plan

    final_folder = book.folder
    if folder_name and is_scan_root:
        # Loose audiobook files at the library root: create a folder for the
        # book and move the files into it.
        candidate = _finalize_destination(
            None,
            book.folder / folder_name,
            conflict=conflict,
            reserved=reserved,
            is_folder=True,
            problem_sink=plan.problems,
            what="Folder",
        )
        if candidate is not None:
            plan.folder_op = RenameOp(kind="create", src=book.folder, dst=candidate)
            final_folder = candidate
    elif folder_name and folder_name != book.folder.name:
        candidate = _finalize_destination(
            book.folder,
            book.folder.parent / folder_name,
            conflict=conflict,
            reserved=reserved,
            is_folder=True,
            problem_sink=plan.problems,
            what="Folder",
        )
        if candidate is not None:
            plan.folder_op = RenameOp(kind="folder", src=book.folder, dst=candidate)
            final_folder = candidate

    if delete_junk:
        for junk in book.junk_files:
            plan.deleted_files.append(FileDelete(path=junk))

    files = sorted(book.audio_files, key=lambda f: _natural_key(f.path.name))
    multi = len(files) > 1
    file_tpl = file_template.strip() or "{title}"
    if multi and "{part" not in file_tpl:
        file_tpl += " - Part {part}"

    tag_targets: list[tuple[AudioFileInfo, Path]] = []
    for part_number, audio in enumerate(files, start=1):
        per_file = dict(fields)
        per_file["part"] = str(part_number)
        per_file["ext"] = audio.path.suffix.lower()
        try:
            rendered = render(file_tpl, per_file)
        except TemplateError as exc:
            plan.problems.append(str(exc))
            break
        rendered += auto_suffix(
            fields,
            file_tpl,
            append_series=append_series,
            append_language=append_language,
            append_genre=append_genre,
            append_explicit=append_explicit,
        )
        if "{ext" not in file_tpl:
            rendered += audio.path.suffix.lower()
        file_name = sanitize_filename(rendered)
        destination = final_folder / file_name
        if rename_files:
            destination = _finalize_destination(
                audio.path,
                destination,
                conflict=conflict,
                reserved=reserved,
                is_folder=False,
                problem_sink=plan.problems,
                what=f"File '{audio.path.name}'",
            )
            if destination is None:
                continue
        else:
            destination = final_folder / audio.path.name
        plan.file_ops.append(RenameOp(kind="file", src=audio.path, dst=destination))
        tag_targets.append((audio, destination))

    planned_support: dict[Path, Path] = {}
    if rename_supporting and not plan.problems:
        first_audio = next((op.dst for op in plan.file_ops if op.kind == "file"), None)
        base_name = (
            first_audio.stem
            if first_audio is not None
            else sanitize_filename(fields.get("title", ""))
        )
        planned_support = _plan_support_files(
            plan, book, final_folder, base_name, reserved, conflict
        )

    if create_nfo and not plan.problems:
        first_audio = next((op.dst for op in plan.file_ops if op.kind == "file"), None)
        stays_in_root = is_scan_root and _norm(final_folder) == _norm(book.folder)
        if stays_in_root and first_audio is not None:
            nfo_base = first_audio.stem
        else:
            nfo_base = final_folder.name
        existing_nfo = next(
            (p for p in book.extra_files if p.suffix.lower() == ".nfo"), None
        )
        if existing_nfo is not None:
            target = planned_support.get(existing_nfo)
            if target is None:
                target = final_folder / existing_nfo.name
        else:
            target = final_folder / sanitize_filename(f"{nfo_base}.nfo")
        nfo_problems: list[str] = []
        destination = _finalize_destination(
            None,
            target,
            conflict=conflict,
            reserved=reserved,
            is_folder=False,
            problem_sink=nfo_problems,
            what="NFO",
        )
        if destination is not None:
            old_text: str | None = None
            if destination.is_file():
                try:
                    # NFO viewers expect CP437; CP437 decodes any byte sequence.
                    old_text = destination.read_bytes().decode("cp437")
                except OSError:
                    old_text = None
            plan.created_files.append(
                FileCreate(
                    path=destination,
                    text=nfo_text_for_plan(plan),
                    old_text=old_text,
                    encoding=NFO_ENCODING,
                )
            )

    if write_tags and not plan.problems:
        cover_url = match.library_book.cover_url if match.library_book else ""
        cover_candidate = pick_cover_image(book.extra_files)
        cover_file: Path | None = None
        if cover_candidate is not None:
            cover_file = planned_support.get(cover_candidate)
            if cover_file is None:
                cover_file = final_folder / cover_candidate.name
        for audio, destination in tag_targets:
            desired = tag_fields(fields, match.library_book)
            existing = audio.tags
            changed = {
                key: value
                for key, value in desired.items()
                if existing.get(key, "") != value
            }
            has_cover_target = bool(embed_cover and (cover_url or cover_file))
            if changed or has_cover_target:
                plan.tag_updates.append(
                    TagUpdate(
                        path=destination,
                        fields=changed,
                        cover_url=cover_url if has_cover_target else "",
                        cover_file=(
                            cover_file
                            if has_cover_target and not cover_url
                            else None
                        ),
                    )
                )
    return plan


def plan_batch(
    matches: list[BookMatch],
    *,
    file_template: str,
    folder_template: str,
    rename_files: bool = True,
    rename_folder: bool = True,
    rename_supporting: bool = True,
    delete_junk: bool = True,
    append_series: bool = True,
    append_language: bool = True,
    append_genre: bool = True,
    append_explicit: bool = True,
    create_nfo: bool = False,
    write_tags: bool = False,
    embed_cover: bool = False,
    scan_root: Path | None = None,
    conflict: str = CONFLICT_SKIP,
) -> list[PlannedBook]:
    """Plan every non-ignored match, sharing conflict reservations."""
    reserved: set[str] = set()
    plans: list[PlannedBook] = []
    for match in matches:
        if match.ignored:
            continue
        plans.append(
            build_plan(
                match,
                file_template=file_template,
                folder_template=folder_template,
                rename_files=rename_files,
                rename_folder=rename_folder,
                rename_supporting=rename_supporting,
                delete_junk=delete_junk,
                append_series=append_series,
                append_language=append_language,
                append_genre=append_genre,
                append_explicit=append_explicit,
                create_nfo=create_nfo,
                write_tags=write_tags,
                embed_cover=embed_cover,
                scan_root=scan_root,
                conflict=conflict,
                reserved=reserved,
            )
        )
    return plans
