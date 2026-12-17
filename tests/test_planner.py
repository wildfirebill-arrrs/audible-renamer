"""Tests for the rename planner."""

from __future__ import annotations

from pathlib import Path

from audible_renamer.models import AudioFileInfo, BookMatch, LibraryBook, ScannedBook
from audible_renamer.planner import (
    CONFLICT_NUMBER,
    CONFLICT_OVERWRITE,
    CONFLICT_SKIP,
    build_plan,
    plan_batch,
)


def make_scanned(folder: Path, names: list[str], tags: dict[str, str] | None = None) -> ScannedBook:
    tags = tags or {}
    files = [
        AudioFileInfo(path=folder / name, tags=dict(tags), duration_sec=60.0)
        for name in names
    ]
    return ScannedBook(
        folder=folder,
        audio_files=files,
        tag_title=tags.get("title", ""),
        tag_author=tags.get("author", ""),
        tag_series=tags.get("series", ""),
    )


def make_lib(**kwargs) -> LibraryBook:
    defaults = dict(
        asin="B003ZWFO7E",
        title="The Way of Kings",
        subtitle="Book One of the Stormlight Archive",
        authors=("Brandon Sanderson",),
        narrators=("Michael Kramer", "Kate Reading"),
        publisher="Macmillan Audio",
        year="2010",
        language="english",
        runtime_min=2735,
        description="Epic fantasy.",
    )
    defaults.update(kwargs)
    return LibraryBook(**defaults)


def matched(folder: Path, names: list[str], lib: LibraryBook | None = None) -> BookMatch:
    book = make_scanned(folder, names)
    return BookMatch(book=book, library_book=lib or make_lib(), score=0.95, reason="test")


def test_plan_renames_folder_and_file(tmp_path: Path) -> None:
    folder = tmp_path / "old folder"
    folder.mkdir()
    (folder / "track1.m4b").write_text("x")
    match = matched(
        folder,
        ["track1.m4b"],
        make_lib(series_title="The Stormlight Archive", series_sequence="1"),
    )
    plan = build_plan(
        match,
        file_template="{author} - {title}",
        folder_template="{series} #{series_index} - {title}",
        append_series=False,
    )
    assert plan.folder_op is not None
    assert plan.folder_op.dst == tmp_path / "The Stormlight Archive #1 - The Way of Kings"
    assert plan.file_ops[0].dst == (
        plan.folder_op.dst / "Brandon Sanderson - The Way of Kings.m4b"
    )
    assert plan.has_work
    assert plan.status.startswith("Ready")


def test_plan_case_only_folder_rename(tmp_path: Path) -> None:
    folder = tmp_path / "the way of kings"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.folder_op is not None
    assert plan.folder_op.dst == tmp_path / "The Way of Kings"


def test_plan_folder_conflict_skip(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (tmp_path / "The Way of Kings").mkdir()
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.folder_op is None
    assert plan.problems
    assert "already exists" in plan.problems[0]
    assert not plan.has_work


def test_plan_folder_conflict_number(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (tmp_path / "The Way of Kings").mkdir()
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
        conflict=CONFLICT_NUMBER,
    )
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "The Way of Kings (2)"


def test_plan_multipart_gets_part_numbers(tmp_path: Path) -> None:
    folder = tmp_path / "book"
    folder.mkdir()
    (folder / "a.mp3").write_text("x")
    (folder / "b.mp3").write_text("x")
    plan = build_plan(
        matched(folder, ["a.mp3", "b.mp3"]),
        file_template="{title}",
        folder_template="{title}",
    )
    names = [op.dst.name for op in plan.file_ops]
    assert names == ["The Way of Kings - Part 1.mp3", "The Way of Kings - Part 2.mp3"]


def test_plan_no_folder_rename_at_scan_root(tmp_path: Path) -> None:
    (tmp_path / "loose.m4b").write_text("x")
    plan = build_plan(
        matched(tmp_path, ["loose.m4b"]),
        file_template="{title}",
        folder_template="{title}",
        scan_root=tmp_path,
        rename_folder=False,
    )
    assert plan.folder_op is None


def test_plan_loose_book_creates_folder(tmp_path: Path) -> None:
    (tmp_path / "loose.m4b").write_text("x")
    plan = build_plan(
        matched(tmp_path, ["loose.m4b"]),
        file_template="{author} - {title}",
        folder_template="{author} - {title}",
        scan_root=tmp_path,
        create_nfo=True,
    )
    assert plan.folder_op is not None
    assert plan.folder_op.kind == "create"
    target = tmp_path / "Brandon Sanderson - The Way of Kings"
    assert plan.folder_op.dst == target
    assert plan.file_ops[0].dst == target / "Brandon Sanderson - The Way of Kings.m4b"
    assert "create folder & move files" in plan.status
    assert plan.created_files[0].path == target / "Brandon Sanderson - The Way of Kings.nfo"


def test_plan_no_change(tmp_path: Path) -> None:
    folder = tmp_path / "The Way of Kings"
    folder.mkdir()
    (folder / "The Way of Kings.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["The Way of Kings.m4b"]),
        file_template="{title}",
        folder_template="{title}",
    )
    assert not plan.has_work
    assert plan.status == "No change"


def test_plan_tag_updates_use_final_paths(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    match = matched(
        folder,
        ["a.m4b"],
        make_lib(series_title="The Stormlight Archive", series_sequence="1"),
    )
    plan = build_plan(
        match,
        file_template="{author} - {title}",
        folder_template="{title}",
        write_tags=True,
    )
    assert plan.tag_updates
    update = plan.tag_updates[0]
    assert update.path == plan.file_ops[0].dst
    assert update.fields["title"] == "The Way of Kings"
    assert update.fields["author"] == "Brandon Sanderson"
    assert update.fields["series"] == "The Stormlight Archive"


def test_plan_unmatched_uses_embedded_tags(tmp_path: Path) -> None:
    folder = tmp_path / "Whatever"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    book = make_scanned(
        folder, ["a.m4b"], tags={"title": "Tag Title", "author": "Tag Author"}
    )
    plan = build_plan(
        BookMatch(book=book),
        file_template="{author} - {title}",
        folder_template="{title}",
    )
    assert plan.fields["title"] == "Tag Title"
    assert plan.fields["author"] == "Tag Author"
    assert plan.file_ops[0].dst.name == "Tag Author - Tag Title.m4b"


def test_plan_unknown_token_recorded(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{nope}",
        folder_template="{title}",
    )
    assert plan.problems
    assert "nope" in plan.problems[0]


def test_plan_ext_token_not_doubled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}{ext}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings.m4b"


def test_plan_batch_reserves_paths(tmp_path: Path) -> None:
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "a.m4b").write_text("x")
    matches = [matched(tmp_path / "one", ["a.m4b"]), matched(tmp_path / "two", ["a.m4b"])]
    plans = plan_batch(
        matches,
        file_template="{title}",
        folder_template="{title}",
        conflict=CONFLICT_NUMBER,
    )
    assert plans[0].folder_op is not None
    assert plans[1].folder_op is not None
    assert plans[0].folder_op.dst.name == "The Way of Kings"
    assert plans[1].folder_op.dst.name == "The Way of Kings (2)"


def test_plan_ignored_matches_skipped(tmp_path: Path) -> None:
    folder = tmp_path / "one"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    match = matched(folder, ["a.m4b"])
    match.ignored = True
    plans = plan_batch([match], file_template="{title}", folder_template="{title}")
    assert plans == []


def test_plan_support_files_cue_and_cover(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "track01.mp3").write_text("x")
    (folder / "track01.cue").write_text(
        'FILE "track01.mp3" MP3\n  TRACK 01 AUDIO\n    TITLE "One"\n',
        encoding="utf-8",
        newline="",
    )
    (folder / "51abc.jpg").write_bytes(b"img")
    book = make_scanned(folder, ["track01.mp3"])
    book.extra_files = [folder / "track01.cue", folder / "51abc.jpg"]
    match = BookMatch(book=book, library_book=make_lib(), score=0.95)

    plan = build_plan(
        match, file_template="{author} - {title}", folder_template="{title}"
    )
    support = {
        op.src.name: op.dst.name for op in plan.file_ops if op.kind == "support"
    }
    assert support["track01.cue"] == "Brandon Sanderson - The Way of Kings.cue"
    assert support["51abc.jpg"] == "cover.jpg"
    assert plan.content_updates
    update = plan.content_updates[0]
    assert update.path.name == "Brandon Sanderson - The Way of Kings.cue"
    assert 'FILE "Brandon Sanderson - The Way of Kings.mp3"' in update.new_text
    assert "update cue/playlist refs" in plan.status


def test_plan_support_files_cover_already_standard(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "cover.png").write_bytes(b"img")
    book = make_scanned(folder, ["a.m4b"])
    book.extra_files = [folder / "cover.png"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib()),
        file_template="{title}",
        folder_template="{title}",
    )
    support_ops = [op for op in plan.file_ops if op.kind == "support"]
    # a standard cover keeps its name; any op is only the folder move
    assert all(op.dst.name == op.src.name for op in support_ops)


def test_plan_support_files_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.mp3").write_text("x")
    (folder / "a.cue").write_text('FILE "a.mp3" MP3\n', encoding="utf-8")
    book = make_scanned(folder, ["a.mp3"])
    book.extra_files = [folder / "a.cue"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib()),
        file_template="{title}",
        folder_template="{title}",
        rename_supporting=False,
    )
    assert [op for op in plan.file_ops if op.kind == "support"] == []
    assert plan.content_updates == []


def test_plan_m3u_rewritten(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "part1.mp3").write_text("x")
    (folder / "part2.mp3").write_text("x")
    (folder / "book.m3u").write_text("part1.mp3\npart2.mp3\n", encoding="utf-8")
    book = make_scanned(folder, ["part1.mp3", "part2.mp3"])
    book.extra_files = [folder / "book.m3u"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib()),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.content_updates
    new_text = plan.content_updates[0].new_text
    assert "The Way of Kings - Part 1.mp3" in new_text
    assert "The Way of Kings - Part 2.mp3" in new_text


def test_plan_local_cover_used_for_tags(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "cover.jpg").write_bytes(b"img")
    book = make_scanned(folder, ["a.m4b"])
    book.extra_files = [folder / "cover.jpg"]
    plan = build_plan(
        BookMatch(book=book),
        file_template="{title}",
        folder_template="{title}",
        write_tags=True,
        embed_cover=True,
    )
    assert plan.tag_updates
    assert plan.tag_updates[0].cover_file == folder / "cover.jpg"


def test_plan_metadata_json_renamed(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "metadata.json").write_text("{}")
    book = make_scanned(folder, ["a.m4b"])
    book.extra_files = [folder / "metadata.json"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib(), score=0.9),
        file_template="{author} - {title}",
        folder_template="{title}",
    )
    support = {
        op.src.name: op.dst.name for op in plan.file_ops if op.kind == "support"
    }
    assert support["metadata.json"] == "Brandon Sanderson - The Way of Kings.json"


def test_plan_other_json_kept(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "chapters.json").write_text("{}")
    book = make_scanned(folder, ["a.m4b"])
    book.extra_files = [folder / "chapters.json"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib(), score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    support = {
        op.src.name: op.dst.name for op in plan.file_ops if op.kind == "support"
    }
    assert support["chapters.json"] == "chapters.json"


def test_plan_deletes_junk_files(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "desktop.ini").write_text("[.ShellClassInfo]")
    (folder / "icon.ico").write_bytes(b"ico")
    book = make_scanned(folder, ["a.m4b"])
    book.junk_files = [folder / "desktop.ini", folder / "icon.ico"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib()),
        file_template="{title}",
        folder_template="{title}",
    )
    assert [entry.path.name for entry in plan.deleted_files] == [
        "desktop.ini",
        "icon.ico",
    ]
    assert "delete junk files" in plan.status


def test_plan_delete_junk_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "desktop.ini").write_text("x")
    book = make_scanned(folder, ["a.m4b"])
    book.junk_files = [folder / "desktop.ini"]
    plan = build_plan(
        BookMatch(book=book, library_book=make_lib()),
        file_template="{title}",
        folder_template="{title}",
        delete_junk=False,
    )
    assert plan.deleted_files == []


def test_plan_multiple_genres(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(genres=("Science Fiction", "Post-Apocalyptic", "Adventure"))
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
        write_tags=True,
    )
    assert plan.fields["genre"] == "Science Fiction"
    assert plan.fields["genres"] == "Science Fiction, Post-Apocalyptic, Adventure"
    assert (
        plan.tag_updates[0].fields["genre"]
        == "Science Fiction, Post-Apocalyptic, Adventure"
    )


def test_plan_appends_non_english_language(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(language="german")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings [German].m4b"
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "The Way of Kings [German]"


def test_plan_english_gets_no_language_suffix(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings.m4b"
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "The Way of Kings"


def test_plan_language_token_not_duplicated(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(language="german")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title} ({language})",
        folder_template="{title}",
    )
    name = plan.file_ops[0].dst.name
    assert name == "The Way of Kings (german).m4b"
    assert "[German]" not in name


def test_plan_appends_explicit(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(explicit=True)
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings [Explicit].m4b"
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "The Way of Kings [Explicit]"


def test_plan_explicit_token_not_duplicated(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(explicit=True)
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title} ({explicit})",
        folder_template="{title}",
    )
    name = plan.file_ops[0].dst.name
    assert name == "The Way of Kings (Explicit).m4b"
    assert "[Explicit]" not in name


def test_plan_append_markers_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(language="german", explicit=True)
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
        append_language=False,
        append_explicit=False,
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings.m4b"


def test_plan_explicit_from_tags_when_unmatched(tmp_path: Path) -> None:
    folder = tmp_path / "Some Book"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    book = make_scanned(folder, ["a.m4b"], tags={"explicit": "1"})
    plan = build_plan(
        BookMatch(book=book),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "Some Book [Explicit].m4b"


def test_plan_explicit_written_to_tags(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(explicit=True)
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
        write_tags=True,
    )
    assert plan.tag_updates[0].fields.get("explicit") == "1"


def test_plan_appends_first_genre_only(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(genres=("Science Fiction", "Post-Apocalyptic", "Adventure"))
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings [Science Fiction].m4b"
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "The Way of Kings [Science Fiction]"


def test_plan_genre_token_not_duplicated(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(genres=("Science Fiction", "Adventure"))
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title} ({genre})",
        folder_template="{title}",
    )
    name = plan.file_ops[0].dst.name
    assert name == "The Way of Kings (Science Fiction).m4b"
    assert "[Science Fiction]" not in name


def test_plan_genre_append_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(genres=("Science Fiction",))
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
        append_genre=False,
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings.m4b"


def test_plan_appends_series_pad(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(series_title="The Stormlight Archive", series_sequence="1")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{author} - {series} - {title}",
        folder_template="{title}",
    )
    assert (
        plan.file_ops[0].dst.name
        == "Brandon Sanderson - The Stormlight Archive - The Way of Kings - 01.m4b"
    )


def test_plan_series_pad_not_duplicated(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(series_title="The Stormlight Archive", series_sequence="2")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title} - {series_pad}",
        folder_template="{title}",
    )
    name = plan.file_ops[0].dst.name
    assert name == "The Way of Kings - 02.m4b"
    assert name.count(" - 02") == 1


def test_plan_standalone_book_has_no_series_segment(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"], make_lib(title="The Yacht", authors=("Kayte Nunn",))),
        file_template="{author} - {series} - {title} - {series_pad}",
        folder_template="{author} - {series} - {title} - {series_pad}",
    )
    assert plan.file_ops[0].dst.name == "Kayte Nunn - The Yacht.m4b"
    assert plan.folder_op is not None
    assert plan.folder_op.dst.name == "Kayte Nunn - The Yacht"


def test_plan_series_pad_disabled(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(series_title="The Stormlight Archive", series_sequence="1")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
        append_series=False,
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings.m4b"


def test_plan_omnibus_series_range(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(series_title="Cole's Saga", series_sequence="1-5")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings - 01-05.m4b"


def test_plan_half_series_number(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(series_title="Cole's Saga", series_sequence="2.5")
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "The Way of Kings - 02.5.m4b"


def test_plan_omnibus_range_from_title(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(
        title="Cole's Saga Books 1-5",
        series_title="Cole's Saga",
        series_sequence="1",
    )
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "Cole's Saga Books 1-5 - 01-05.m4b"


def test_plan_series_range_wins_over_title(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    lib = make_lib(
        title="Omnibus Books 1-5",
        series_title="Cole's Saga",
        series_sequence="2-4",
    )
    plan = build_plan(
        BookMatch(book=make_scanned(folder, ["a.m4b"]), library_book=lib, score=0.9),
        file_template="{title}",
        folder_template="{title}",
    )
    assert plan.file_ops[0].dst.name == "Omnibus Books 1-5 - 02-04.m4b"


def test_plan_creates_nfo(tmp_path: Path) -> None:
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{author} - {title}",
        folder_template="{title}",
        create_nfo=True,
    )
    assert plan.created_files
    created = plan.created_files[0]
    assert created.path == tmp_path / "The Way of Kings" / "The Way of Kings.nfo"
    assert "AUDIOBOOK NFO" in created.text
    assert "The Way of Kings" in created.text
    assert created.encoding == "cp437"
    assert "create NFO" in plan.status


def test_plan_nfo_conflict_skip(tmp_path: Path) -> None:
    folder = tmp_path / "The Way of Kings"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "The Way of Kings.nfo").write_text("old", encoding="utf-8")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
        create_nfo=True,
    )
    assert plan.created_files == []
    assert not plan.problems


def test_plan_nfo_overwrite_keeps_old_text(tmp_path: Path) -> None:
    folder = tmp_path / "The Way of Kings"
    folder.mkdir()
    (folder / "a.m4b").write_text("x")
    (folder / "The Way of Kings.nfo").write_text("old", encoding="utf-8")
    plan = build_plan(
        matched(folder, ["a.m4b"]),
        file_template="{title}",
        folder_template="{title}",
        create_nfo=True,
        conflict=CONFLICT_OVERWRITE,
    )
    assert plan.created_files
    assert plan.created_files[0].old_text == "old"
