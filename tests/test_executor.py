"""Tests for batch execution and undo."""

from __future__ import annotations

import json
from pathlib import Path

import audible_renamer.executor as executor_module
from audible_renamer.executor import execute_plans, latest_journal, undo_journal
from audible_renamer.models import (
    BookMatch,
    ContentUpdate,
    FileCreate,
    FileDelete,
    PlannedBook,
    RenameOp,
    ScannedBook,
    TagUpdate,
)


def dummy_match(folder: Path) -> BookMatch:
    return BookMatch(book=ScannedBook(folder=folder, audio_files=[]))


def make_plan(
    *,
    folder_op: RenameOp | None = None,
    file_ops: list[RenameOp] | None = None,
    tag_updates: list[TagUpdate] | None = None,
    content_updates: list[ContentUpdate] | None = None,
    created_files: list[FileCreate] | None = None,
    deleted_files: list[FileDelete] | None = None,
    match_folder: Path | None = None,
) -> PlannedBook:
    folder = match_folder or Path("G:/audiobooks/whatever")
    return PlannedBook(
        match=dummy_match(folder),
        fields={},
        folder_op=folder_op,
        file_ops=file_ops or [],
        tag_updates=tag_updates or [],
        content_updates=content_updates or [],
        created_files=created_files or [],
        deleted_files=deleted_files or [],
    )


def journal_entries(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_execute_and_undo_renames(tmp_path: Path) -> None:
    old = tmp_path / "Old Folder"
    old.mkdir()
    (old / "old.m4b").write_text("audio")
    new = tmp_path / "New Folder"
    plan = make_plan(
        folder_op=RenameOp("folder", old, new),
        file_ops=[RenameOp("file", old / "old.m4b", new / "new.m4b")],
    )
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert result.renamed_folders == 1
    assert result.renamed_files == 1
    assert (new / "new.m4b").read_text() == "audio"

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert (old / "old.m4b").read_text() == "audio"
    assert not journal.exists()
    assert (tmp_path / "journal.jsonl.undone").exists()


def test_execute_creates_folder_and_undo_removes_it(tmp_path: Path) -> None:
    src = tmp_path / "loose.m4b"
    src.write_text("audio")
    target = tmp_path / "Book Folder"
    plan = make_plan(
        folder_op=RenameOp("create", tmp_path, target),
        file_ops=[RenameOp("file", src, target / "loose.m4b")],
    )
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert result.created_folders == 1
    assert (target / "loose.m4b").read_text() == "audio"
    assert not src.exists()

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert (tmp_path / "loose.m4b").read_text() == "audio"
    assert not target.exists()


def test_execute_merges_existing_folder(tmp_path: Path) -> None:
    old = tmp_path / "Old"
    old.mkdir()
    (old / "a.m4b").write_text("a")
    new = tmp_path / "New"
    new.mkdir()
    (new / "keep.txt").write_text("keep")
    plan = make_plan(
        folder_op=RenameOp("folder", old, new),
        file_ops=[RenameOp("file", old / "a.m4b", new / "a.m4b")],
    )
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal, overwrite=True)
    assert result.ok, result.errors
    assert not old.exists()
    assert (new / "a.m4b").exists()
    assert (new / "keep.txt").exists()

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert (old / "a.m4b").exists()
    assert (new / "keep.txt").exists()


def test_execute_skips_conflicting_file(tmp_path: Path) -> None:
    src = tmp_path / "src.m4b"
    src.write_text("s")
    dst = tmp_path / "dst.m4b"
    dst.write_text("d")
    plan = make_plan(file_ops=[RenameOp("file", src, dst)])
    result = execute_plans([plan], journal_path=tmp_path / "journal.jsonl")
    assert result.errors
    assert "already exists" in result.errors[0]
    assert dst.read_text() == "d"
    assert result.journal_path is None


def test_execute_overwrites_when_allowed(tmp_path: Path) -> None:
    src = tmp_path / "src.m4b"
    src.write_text("s")
    dst = tmp_path / "dst.m4b"
    dst.write_text("d")
    plan = make_plan(file_ops=[RenameOp("file", src, dst)])
    result = execute_plans(
        [plan], journal_path=tmp_path / "journal.jsonl", overwrite=True
    )
    assert result.ok, result.errors
    assert dst.read_text() == "s"


def test_tags_written_and_restored(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "book.m4b"
    path.write_text("x")
    old_tags = {"title": "Old", "author": "Old Author"}
    written: dict[str, str] = {}

    def fake_read(p: Path) -> dict[str, str]:
        return dict(old_tags)

    def fake_write(p: Path, fields: dict[str, str], **kwargs) -> None:
        written.clear()
        written.update(fields)

    monkeypatch.setattr(executor_module, "read_tags", fake_read)
    monkeypatch.setattr(executor_module, "write_tags", fake_write)

    plan = make_plan(tag_updates=[TagUpdate(path=path, fields={"title": "New"})])
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert written == {"title": "New"}
    entry = journal_entries(journal)[0]
    assert entry["op"] == "tags"
    assert entry["old"] == old_tags

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert written == old_tags


def test_nothing_to_do_creates_no_journal(tmp_path: Path) -> None:
    result = execute_plans([], journal_path=tmp_path / "journal.jsonl")
    assert result.journal_path is None
    assert not (tmp_path / "journal.jsonl").exists()


def test_content_update_applied_and_undone(tmp_path: Path) -> None:
    path = tmp_path / "book.cue"
    old = 'FILE "old.mp3" MP3\r\n'
    new = 'FILE "new.mp3" MP3\r\n'
    path.write_bytes(old.encode("utf-8"))
    plan = make_plan(
        content_updates=[
            ContentUpdate(path=path, old_text=old, new_text=new, encoding="utf-8")
        ]
    )
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert result.updated_texts == 1
    assert path.read_bytes() == new.encode("utf-8")  # line endings preserved

    entry = journal_entries(journal)[0]
    assert entry["op"] == "content"
    assert entry["old_text"] == old

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert undo.updated_texts == 1
    assert path.read_bytes() == old.encode("utf-8")


def test_cover_file_passed_to_writer(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "book.m4b"
    path.write_text("x")
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"img")
    captured: dict = {}

    monkeypatch.setattr(executor_module, "read_tags", lambda p: {})

    def fake_write(p: Path, fields: dict, **kwargs) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(executor_module, "write_tags", fake_write)
    plan = make_plan(
        tag_updates=[TagUpdate(path=path, fields={"title": "X"}, cover_file=cover)]
    )
    result = execute_plans([plan], journal_path=tmp_path / "journal.jsonl")
    assert result.ok, result.errors
    assert captured["cover_data"] == b"img"
    assert captured["cover_mime"] == "image/jpeg"


def test_nfo_created_and_undo_deletes(tmp_path: Path) -> None:
    path = tmp_path / "out" / "book.nfo"
    plan = make_plan(created_files=[FileCreate(path=path, text="hello\n")])
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert result.created_files == 1
    assert path.read_text(encoding="utf-8") == "hello\n"

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert undo.created_files == 1
    assert not path.exists()


def test_nfo_overwrite_and_undo_restores(tmp_path: Path) -> None:
    path = tmp_path / "book.nfo"
    path.write_text("old", encoding="utf-8")
    plan = make_plan(
        created_files=[FileCreate(path=path, text="new", old_text="old")]
    )
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert path.read_text(encoding="utf-8") == "new"

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert path.read_text(encoding="utf-8") == "old"


def test_nfo_written_as_cp437(tmp_path: Path) -> None:
    path = tmp_path / "book.nfo"
    text = "███ AUDIOBOOK NFO ███\n  ░▒▓█ GENERAL ────"
    plan = make_plan(
        created_files=[FileCreate(path=path, text=text, encoding="cp437")]
    )
    result = execute_plans([plan], journal_path=tmp_path / "journal.jsonl")
    assert result.ok, result.errors
    assert path.read_bytes().decode("cp437") == text


def test_junk_deleted_and_undo_restores(tmp_path: Path) -> None:
    path = tmp_path / "desktop.ini"
    path.write_text("[.ShellClassInfo]", encoding="utf-8")
    plan = make_plan(deleted_files=[FileDelete(path=path)])
    journal = tmp_path / "journal.jsonl"
    result = execute_plans([plan], journal_path=journal)
    assert result.ok, result.errors
    assert result.deleted_files == 1
    assert not path.exists()
    entry = journal_entries(journal)[0]
    assert entry["op"] == "delete"

    undo = undo_journal(journal)
    assert undo.ok, undo.errors
    assert undo.deleted_files == 1
    assert path.read_text(encoding="utf-8") == "[.ShellClassInfo]"


def test_plans_with_problems_are_skipped(tmp_path: Path) -> None:
    src = tmp_path / "a.m4b"
    src.write_text("x")
    plan = make_plan(file_ops=[RenameOp("file", src, tmp_path / "b.m4b")])
    plan.problems.append("broken")
    result = execute_plans([plan], journal_path=tmp_path / "journal.jsonl")
    assert result.journal_path is None
    assert src.exists()


def test_latest_journal(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(executor_module, "history_dir", lambda: tmp_path)
    assert latest_journal() is None
    older = tmp_path / "batch-1.jsonl"
    newer = tmp_path / "batch-2.jsonl"
    older.write_text("{}\n")
    newer.write_text("{}\n")
    import os

    os.utime(older, (1, 1))
    os.utime(newer, (2, 2))
    assert latest_journal() == newer
    newer.rename(newer.with_name(newer.name + ".undone"))
    assert latest_journal() == older
