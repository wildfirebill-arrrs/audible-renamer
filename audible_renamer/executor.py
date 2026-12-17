"""Execute planned renames/tag writes and keep an undo journal.

Every completed operation is appended to a JSONL journal in the app data
folder, so a crash mid-batch still leaves a partially undoable trail.
"""

from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .app_paths import history_dir
from .covers import fetch_cover
from .models import PlannedBook
from .tag_io import TagError, read_tags, write_tags

Progress = Callable[[int, int, str], None]
Cancel = Callable[[], bool]


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


@dataclass
class ExecutionResult:
    renamed_files: int = 0
    renamed_folders: int = 0
    created_folders: int = 0
    tagged_files: int = 0
    updated_texts: int = 0
    created_files: int = 0
    deleted_files: int = 0
    errors: list[str] = field(default_factory=list)
    journal_path: Path | None = None
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


class Journal:
    """Append-only JSONL log of everything a batch changed."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or history_dir() / time.strftime("batch-%Y%m%d-%H%M%S.jsonl")
        self._file = None

    def record(self, op: str, **data: object) -> None:
        if self._file is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = self.path.open("a", encoding="utf-8")
        payload = {"op": op, "time": time.time(), **data}
        self._file.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._file.flush()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    def exists(self) -> bool:
        return self.path.exists() and self.path.stat().st_size > 0


def latest_journal() -> Path | None:
    """Most recent batch that has not been undone yet."""
    files = sorted(
        history_dir().glob("batch-*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


def _safe_rename(src: Path, dst: Path) -> None:
    """Rename, handling case-only changes on case-insensitive filesystems."""
    if str(src) == str(dst):
        return
    if _norm(src) == _norm(dst):
        counter = 0
        tmp = src.with_name(src.name + ".renamer-tmp")
        while tmp.exists():
            counter += 1
            tmp = src.with_name(f"{src.name}.renamer-tmp{counter}")
        os.rename(src, tmp)
        try:
            os.rename(tmp, dst)
        except OSError:
            os.rename(tmp, src)
            raise
    else:
        os.rename(src, dst)


def execute_plans(
    plans: list[PlannedBook],
    *,
    journal_path: Path | None = None,
    overwrite: bool = False,
    progress: Progress | None = None,
    cancel: Cancel | None = None,
) -> ExecutionResult:
    """Perform all renames and tag writes in *plans*."""
    result = ExecutionResult()
    journal = Journal(journal_path)
    cover_cache: dict[str, tuple[bytes, str] | None] = {}

    total_ops = 0
    for plan in plans:
        if plan.problems:
            continue
        if plan.folder_op and not plan.folder_op.is_noop:
            total_ops += 1
        total_ops += sum(1 for op in plan.file_ops if not op.is_noop)
        total_ops += len(plan.content_updates)
        total_ops += len(plan.created_files)
        total_ops += len(plan.deleted_files)
        total_ops += len(plan.tag_updates)
    done = 0

    def step(message: str) -> None:
        nonlocal done
        done += 1
        if progress is not None:
            progress(done, total_ops, message)

    def cancelled() -> bool:
        return bool(cancel and cancel())

    try:
        # Deepest folders first, so renaming a parent folder never invalidates
        # the paths of a nested book that is also being processed.
        for plan in sorted(
            plans, key=lambda p: len(p.match.book.folder.parts), reverse=True
        ):
            if cancelled():
                result.cancelled = True
                break
            if plan.problems:
                continue

            folder_op = plan.folder_op
            folder_renamed = False
            folder_merged = False
            if folder_op is not None and not folder_op.is_noop:
                if folder_op.kind == "create":
                    existed = folder_op.dst.exists()
                    try:
                        folder_op.dst.mkdir(parents=True, exist_ok=True)
                        if not existed:
                            journal.record("mkdir", path=str(folder_op.dst))
                            result.created_folders += 1
                    except OSError as exc:
                        result.errors.append(
                            f"Folder '{folder_op.dst.name}': {exc}"
                        )
                    step(f"Folder: {folder_op.dst.name}")
                else:
                    same = _norm(folder_op.src) == _norm(folder_op.dst)
                    try:
                        if folder_op.dst.exists() and not same:
                            if not overwrite:
                                raise FileExistsError(
                                    f"Folder already exists: {folder_op.dst}"
                                )
                            folder_merged = True
                        else:
                            _safe_rename(folder_op.src, folder_op.dst)
                            journal.record(
                                "rename_folder",
                                src=str(folder_op.src),
                                dst=str(folder_op.dst),
                            )
                            folder_renamed = True
                            result.renamed_folders += 1
                    except OSError as exc:
                        result.errors.append(f"Folder '{folder_op.src.name}': {exc}")
                    step(f"Folder: {folder_op.dst.name}")

            for op in plan.file_ops:
                if cancelled():
                    result.cancelled = True
                    break
                actual_src = op.src
                if folder_renamed and folder_op is not None:
                    actual_src = folder_op.dst / op.src.name
                if _norm(actual_src) == _norm(op.dst) and str(actual_src) == str(op.dst):
                    continue
                try:
                    if op.dst.exists() and _norm(op.dst) != _norm(actual_src):
                        if not overwrite:
                            raise FileExistsError(f"File already exists: {op.dst.name}")
                        op.dst.unlink()
                    _safe_rename(actual_src, op.dst)
                    journal.record(
                        "rename_file", src=str(actual_src), dst=str(op.dst)
                    )
                    result.renamed_files += 1
                except OSError as exc:
                    result.errors.append(f"File '{op.src.name}': {exc}")
                step(f"File: {op.dst.name}")

            for junk in plan.deleted_files:
                if cancelled():
                    result.cancelled = True
                    break
                path = junk.path
                if folder_renamed and folder_op is not None:
                    path = folder_op.dst / junk.path.name
                try:
                    if path.is_file():
                        backup = base64.b64encode(path.read_bytes()).decode("ascii")
                        journal.record("delete", path=str(path), data=backup)
                        path.unlink()
                        result.deleted_files += 1
                except OSError as exc:
                    result.errors.append(f"Delete '{path.name}': {exc}")
                step(f"Delete: {path.name}")

            for update in plan.content_updates:
                if cancelled():
                    result.cancelled = True
                    break
                try:
                    path = update.path
                    if not path.is_file():
                        raise FileNotFoundError(
                            f"Missing text file for update: {path}"
                        )
                    journal.record(
                        "content",
                        path=str(path),
                        old_text=update.old_text,
                        encoding=update.encoding,
                    )
                    # newline="" keeps the file's existing line endings intact
                    path.write_text(
                        update.new_text, encoding=update.encoding, newline=""
                    )
                    result.updated_texts += 1
                except OSError as exc:
                    result.errors.append(f"Text update '{update.path.name}': {exc}")
                step(f"References: {update.path.name}")

            for created in plan.created_files:
                if cancelled():
                    result.cancelled = True
                    break
                try:
                    path = created.path
                    path.parent.mkdir(parents=True, exist_ok=True)
                    journal.record(
                        "create",
                        path=str(path),
                        old_text=created.old_text,
                        encoding=created.encoding,
                    )
                    path.write_text(
                        created.text,
                        encoding=created.encoding,
                        newline="",
                        errors="replace",
                    )
                    result.created_files += 1
                except OSError as exc:
                    result.errors.append(f"NFO '{created.path.name}': {exc}")
                step(f"NFO: {created.path.name}")

            for update in plan.tag_updates:
                if cancelled():
                    result.cancelled = True
                    break
                path = update.path
                try:
                    if not path.is_file():
                        raise FileNotFoundError(f"Missing file for tag update: {path}")
                    old_tags = read_tags(path)
                    cover = None
                    if update.cover_url:
                        if update.cover_url not in cover_cache:
                            cover_cache[update.cover_url] = fetch_cover(update.cover_url)
                        cover = cover_cache[update.cover_url]
                    elif update.cover_file is not None and update.cover_file.is_file():
                        cover_data = update.cover_file.read_bytes()
                        cover_mime = (
                            "image/png"
                            if update.cover_file.suffix.lower() == ".png"
                            else "image/jpeg"
                        )
                        cover = (cover_data, cover_mime)
                    journal.record("tags", path=str(path), old=old_tags)
                    write_tags(
                        path,
                        update.fields,
                        cover_data=cover[0] if cover else None,
                        cover_mime=cover[1] if cover else "image/jpeg",
                    )
                    result.tagged_files += 1
                except (OSError, TagError) as exc:
                    result.errors.append(f"Tags '{path.name}': {exc}")
                step(f"Metadata: {path.name}")

            if folder_merged and folder_op is not None:
                try:
                    folder_op.src.rmdir()
                    journal.record("rmdir", path=str(folder_op.src))
                except OSError:
                    pass
    finally:
        journal.close()

    result.journal_path = journal.path if journal.exists() else None
    return result


def undo_journal(
    journal_path: Path,
    *,
    progress: Progress | None = None,
    cancel: Cancel | None = None,
) -> ExecutionResult:
    """Reverse every operation recorded in *journal_path*."""
    result = ExecutionResult()
    journal_path = Path(journal_path)
    entries: list[dict] = []
    for line in journal_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue

    total = len(entries)
    done = 0
    for entry in reversed(entries):
        if cancel and cancel():
            result.cancelled = True
            break
        op = entry.get("op")
        try:
            if op == "tags":
                path = Path(entry["path"])
                if path.is_file():
                    write_tags(path, entry.get("old", {}))
                    result.tagged_files += 1
            elif op == "content":
                path = Path(entry["path"])
                if path.is_file():
                    path.write_text(
                        entry.get("old_text", ""),
                        encoding=entry.get("encoding", "utf-8"),
                        newline="",
                    )
                    result.updated_texts += 1
            elif op == "create":
                path = Path(entry["path"])
                old_text = entry.get("old_text")
                if old_text is None:
                    if path.is_file():
                        path.unlink()
                        result.created_files += 1
                else:
                    path.write_text(
                        old_text,
                        encoding=entry.get("encoding", "utf-8"),
                        newline="",
                        errors="replace",
                    )
                    result.created_files += 1
            elif op in ("rename_file", "rename_folder"):
                src, dst = Path(entry["src"]), Path(entry["dst"])
                if dst.exists() and not src.exists():
                    _safe_rename(dst, src)
                    if op == "rename_file":
                        result.renamed_files += 1
                    else:
                        result.renamed_folders += 1
                elif not dst.exists():
                    result.errors.append(f"Undo: missing {dst}")
                elif src.exists():
                    result.errors.append(f"Undo: target already exists {src}")
            elif op == "mkdir":
                path = Path(entry["path"])
                if path.is_dir():
                    try:
                        path.rmdir()
                    except OSError as exc:
                        result.errors.append(f"Undo: folder not empty {path}: {exc}")
            elif op == "delete":
                path = Path(entry["path"])
                if not path.exists():
                    data = base64.b64decode(entry.get("data", ""))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    result.deleted_files += 1
            elif op == "rmdir":
                Path(entry["path"]).mkdir(parents=True, exist_ok=True)
        except (OSError, TagError) as exc:
            result.errors.append(f"Undo failed ({op}): {exc}")
        done += 1
        if progress is not None:
            progress(done, total, f"Undo {op}")

    if not result.errors and not result.cancelled:
        target = journal_path.with_name(journal_path.name + ".undone")
        try:
            os.replace(journal_path, target)
        except OSError:
            pass
    return result
