"""Thin wrapper around mkb79/Audible: login, library fetch, cache, import."""

from __future__ import annotations

import html
import json
import re
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import audible

from .app_paths import auth_file, library_cache_file
from .models import LibraryBook, explicit_from_genres

MARKETPLACES: "OrderedDict[str, str]" = OrderedDict(
    [
        ("US - United States", "us"),
        ("UK - United Kingdom", "uk"),
        ("CA - Canada", "ca"),
        ("AU - Australia", "au"),
        ("DE - Germany", "de"),
        ("FR - France", "fr"),
        ("IT - Italy", "it"),
        ("ES - Spain", "es"),
        ("IN - India", "in"),
        ("JP - Japan", "jp"),
        ("BR - Brazil", "br"),
    ]
)

LIBRARY_RESPONSE_GROUPS = "product_desc, product_attrs, media, series, category_ladders"
CACHE_VERSION = 1

Progress = Callable[[int, int], None]


class AudibleError(RuntimeError):
    """Raised for Audible API problems."""


class LoginCancelled(Exception):
    """Raised from a login callback when the user aborts the dialog."""


_HTML_RE = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = _HTML_RE.sub("", text)
    return html.unescape(text).strip()


def _first_image(images: dict[str, Any] | None) -> str:
    if not images:
        return ""
    for key in ("500", "1000", "landscape"):
        if key in images and images[key]:
            return str(images[key])
    for value in images.values():
        if value:
            return str(value)
    return ""


def _genres_from_item(item: dict[str, Any]) -> tuple[str, ...]:
    names: list[str] = []
    for ladder in item.get("category_ladders") or []:
        for node in ladder.get("ladder") or []:
            name = node.get("name")
            if name and name not in names:
                names.append(name)
    if not names:
        for category in item.get("thesaurus_subject_keywords") or []:
            if isinstance(category, str):
                names.append(category.replace("_", " ").title())
    return tuple(names)


def _year_from_item(item: dict[str, Any]) -> str:
    for key in ("release_date", "publication_datetime", "issue_date"):
        value = item.get(key)
        if value:
            match = re.search(r"\d{4}", str(value))
            if match:
                return match.group(0)
    return ""


def normalize_item(item: dict[str, Any]) -> LibraryBook:
    """Convert a raw Audible API library item into a :class:`LibraryBook`."""
    authors: list[str] = []
    for contributor in item.get("authors") or []:
        name = contributor.get("name") if isinstance(contributor, dict) else contributor
        if name and str(name) not in authors:
            authors.append(str(name))
    narrators: list[str] = []
    for contributor in item.get("narrators") or []:
        name = contributor.get("name") if isinstance(contributor, dict) else contributor
        if name and str(name) not in narrators:
            narrators.append(str(name))
    series_entries = item.get("series") or []
    series_title = ""
    series_sequence = ""
    if series_entries and isinstance(series_entries[0], dict):
        series_title = str(series_entries[0].get("title") or "")
        series_sequence = str(series_entries[0].get("sequence") or "")
    description = strip_html(
        str(
            item.get("merchandising_summary")
            or item.get("publisher_summary")
            or item.get("product_description")
            or ""
        )
    )
    runtime = item.get("runtime_length_min")
    try:
        runtime_min = int(runtime) if runtime is not None else None
    except (TypeError, ValueError):
        runtime_min = None
    genres = _genres_from_item(item)
    return LibraryBook(
        asin=str(item.get("asin") or ""),
        title=str(item.get("title") or "").strip(),
        subtitle=str(item.get("subtitle") or "").strip(),
        authors=tuple(authors),
        narrators=tuple(narrators),
        series_title=series_title,
        series_sequence=series_sequence,
        publisher=str(item.get("publisher_name") or "").strip(),
        year=_year_from_item(item),
        language=str(item.get("language") or "").strip(),
        runtime_min=runtime_min,
        cover_url=_first_image(item.get("product_images")),
        description=description,
        genres=genres,
        explicit=explicit_from_genres(genres),
    )


class AudibleService:
    """Login + library access, with the auth file and library cache on disk."""

    def __init__(
        self,
        auth_path: Path | None = None,
        cache_path: Path | None = None,
    ) -> None:
        self.auth_path = Path(auth_path) if auth_path else auth_file()
        self.cache_path = Path(cache_path) if cache_path else library_cache_file()

    # -- authentication -------------------------------------------------

    def has_auth(self) -> bool:
        return self.auth_path.is_file()

    def load_auth(self) -> audible.Authenticator:
        if not self.has_auth():
            raise AudibleError("Not signed in. Sign in to Audible first.")
        return audible.Authenticator.from_file(str(self.auth_path))

    def _prepare_auth(self) -> audible.Authenticator:
        auth = self.load_auth()
        try:
            if auth.access_token_expired:
                auth.refresh_access_token()
                auth.to_file(str(self.auth_path), encryption=False)
        except Exception:  # noqa: BLE001 - the client also refreshes on demand
            pass
        return auth

    def login(
        self,
        username: str,
        password: str,
        locale: str,
        *,
        with_username: bool = False,
        otp_callback: Callable[[], str] | None = None,
        cvf_callback: Callable[[], str] | None = None,
        captcha_callback: Callable[[str], str] | None = None,
        approval_callback: Callable[[], Any] | None = None,
    ) -> audible.Authenticator:
        try:
            auth = audible.Authenticator.from_login(
                username,
                password,
                locale,
                with_username=with_username,
                otp_callback=otp_callback,
                cvf_callback=cvf_callback,
                captcha_callback=captcha_callback,
                approval_callback=approval_callback,
            )
        except Exception as exc:  # noqa: BLE001 - surface a readable message
            raise AudibleError(f"Sign in failed: {exc}") from exc
        self.auth_path.parent.mkdir(parents=True, exist_ok=True)
        auth.to_file(str(self.auth_path), encryption=False)
        return auth

    def sign_out(self) -> None:
        try:
            self.auth_path.unlink()
        except FileNotFoundError:
            pass

    # -- library ---------------------------------------------------------

    def fetch_library(self, progress: Progress | None = None) -> list[LibraryBook]:
        """Download the whole library from Audible and refresh the cache."""
        auth = self._prepare_auth()
        items: list[dict[str, Any]] = []
        try:
            with audible.Client(auth=auth) as client:
                page = 1
                while True:
                    data = client.get(
                        "1.0/library",
                        num_results=1000,
                        page=page,
                        response_groups=LIBRARY_RESPONSE_GROUPS,
                        sort_by="-PurchaseDate",
                    )
                    batch = data.get("items") or []
                    items.extend(batch)
                    total = data.get("total_results") or len(items)
                    if progress is not None:
                        progress(len(items), int(total))
                    if not batch or len(items) >= int(total):
                        break
                    page += 1
        except AudibleError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AudibleError(f"Could not fetch your Audible library: {exc}") from exc

        books = [
            book
            for book in (normalize_item(item) for item in items)
            if book.asin and book.title
        ]
        self.save_cache(books)
        return books

    def save_cache(self, books: list[LibraryBook]) -> None:
        payload = {
            "version": CACHE_VERSION,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "library": [book.to_dict() for book in books],
        }
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def load_cache(self) -> list[LibraryBook]:
        if not self.cache_path.is_file():
            return []
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return self._parse_payload(data)

    def cache_saved_at(self) -> str:
        if not self.cache_path.is_file():
            return ""
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return str(data.get("saved_at") or "")
        except (OSError, ValueError):
            return ""

    def import_library_file(self, path: Path) -> list[LibraryBook]:
        """Import a raw Audible response, an audible-cli export or our cache."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AudibleError(f"Cannot read {path.name}: {exc}") from exc
        books = self._parse_payload(data)
        if not books:
            raise AudibleError(
                "No books found in that file. Expected an Audible library export "
                "(JSON with an 'items' list) or a library.json cache."
            )
        self.save_cache(books)
        return books

    @staticmethod
    def _parse_payload(data: Any) -> list[LibraryBook]:
        if isinstance(data, list):
            items: list[Any] = data
        elif isinstance(data, dict):
            items = data.get("library") or data.get("items") or []
        else:
            return []
        books: list[LibraryBook] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            authors = item.get("authors") or []
            is_raw = bool(authors) and isinstance(authors[0], dict)
            if is_raw:
                book = normalize_item(item)
            else:
                book = LibraryBook.from_dict(item)
            if book.asin and book.title:
                books.append(book)
        return books
