"""External metadata fallback sources.

When the Audible library has no match for a book, these sources are queried
in order of preference:

1. Libex - open Audible metadata mirror (https://libexdb.com, no key needed)
2. Google Books - optional API key for a higher quota
3. Open Library - no key needed
4. Apple Books / iTunes catalog - no key needed

Every source normalises to :class:`LibraryBook` so the rest of the app
(templates, tags, NFO) works unchanged. Network failures in one source never
stop the chain.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable

from .matching import clean_folder_hint, score_match
from .models import LibraryBook, ScannedBook, explicit_from_genres

USER_AGENT = "AudibleRenamer/0.1"
TIMEOUT_SECONDS = 15.0
MIN_MATCH_SCORE = 0.6
EARLY_EXIT_SCORE = 0.8

_HTML_RE = re.compile(r"<[^>]+>")


class SourceError(RuntimeError):
    """Raised when a metadata source cannot be queried."""


@dataclass(slots=True)
class SourceSettings:
    """Which fallback sources are enabled and their credentials."""

    libex_enabled: bool = True
    libex_url: str = "https://libexdb.com"
    audnexus_enabled: bool = True
    audnexus_url: str = "https://api.audnex.us"
    region: str = "us"
    audiobookdb_enabled: bool = True
    audiobookdb_url: str = "https://api.audiobookdb.org/api"
    audiobookdb_api_key: str = ""
    audiosilo_enabled: bool = True
    audiosilo_url: str = "https://meta.audiosilo.app"
    abs_providers: tuple[str, ...] = ()
    abs_auth: str = ""
    google_books_enabled: bool = True
    google_books_api_key: str = ""
    openlibrary_enabled: bool = True
    itunes_enabled: bool = True
    spotify_enabled: bool = False
    spotify_client_id: str = ""
    spotify_client_secret: str = ""

    @classmethod
    def from_settings(cls, data: dict[str, Any] | None) -> "SourceSettings":
        data = data or {}
        defaults = cls()
        return cls(
            libex_enabled=bool(data.get("libex_enabled", defaults.libex_enabled)),
            libex_url=str(data.get("libex_url") or defaults.libex_url),
            audnexus_enabled=bool(
                data.get("audnexus_enabled", defaults.audnexus_enabled)
            ),
            audnexus_url=str(data.get("audnexus_url") or defaults.audnexus_url),
            region=str(data.get("region") or data.get("libex_region") or defaults.region),
            audiobookdb_enabled=bool(
                data.get("audiobookdb_enabled", defaults.audiobookdb_enabled)
            ),
            audiobookdb_url=str(
                data.get("audiobookdb_url") or defaults.audiobookdb_url
            ),
            audiobookdb_api_key=str(data.get("audiobookdb_api_key") or ""),
            audiosilo_enabled=bool(
                data.get("audiosilo_enabled", defaults.audiosilo_enabled)
            ),
            audiosilo_url=str(data.get("audiosilo_url") or defaults.audiosilo_url),
            abs_providers=tuple(
                str(line) for line in data.get("abs_providers") or () if str(line).strip()
            ),
            abs_auth=str(data.get("abs_auth") or ""),
            google_books_enabled=bool(
                data.get("google_books_enabled", defaults.google_books_enabled)
            ),
            google_books_api_key=str(data.get("google_books_api_key") or ""),
            openlibrary_enabled=bool(
                data.get("openlibrary_enabled", defaults.openlibrary_enabled)
            ),
            itunes_enabled=bool(data.get("itunes_enabled", defaults.itunes_enabled)),
            spotify_enabled=bool(
                data.get("spotify_enabled", defaults.spotify_enabled)
            ),
            spotify_client_id=str(data.get("spotify_client_id") or ""),
            spotify_client_secret=str(data.get("spotify_client_secret") or ""),
        )

    def to_settings(self) -> dict[str, Any]:
        return {
            "libex_enabled": self.libex_enabled,
            "libex_url": self.libex_url,
            "audnexus_enabled": self.audnexus_enabled,
            "audnexus_url": self.audnexus_url,
            "region": self.region,
            "audiobookdb_enabled": self.audiobookdb_enabled,
            "audiobookdb_url": self.audiobookdb_url,
            "audiobookdb_api_key": self.audiobookdb_api_key,
            "audiosilo_enabled": self.audiosilo_enabled,
            "audiosilo_url": self.audiosilo_url,
            "abs_providers": list(self.abs_providers),
            "abs_auth": self.abs_auth,
            "google_books_enabled": self.google_books_enabled,
            "google_books_api_key": self.google_books_api_key,
            "openlibrary_enabled": self.openlibrary_enabled,
            "itunes_enabled": self.itunes_enabled,
            "spotify_enabled": self.spotify_enabled,
            "spotify_client_id": self.spotify_client_id,
            "spotify_client_secret": self.spotify_client_secret,
        }

    def any_enabled(self) -> bool:
        return (
            self.libex_enabled
            or self.audnexus_enabled
            or self.audiobookdb_enabled
            or self.audiosilo_enabled
            or bool(self.abs_providers)
            or self.google_books_enabled
            or self.openlibrary_enabled
            or self.itunes_enabled
            or self.spotify_enabled
        )


def _get_json(
    url: str,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    request_headers.update(headers or {})
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = response.read()
    except Exception as exc:  # noqa: BLE001 - network errors vary by platform
        raise SourceError(f"Request failed: {exc}") from exc
    try:
        return json.loads(payload.decode("utf-8", "replace"))
    except ValueError as exc:
        raise SourceError("Invalid JSON response") from exc


def _post_form_json(
    url: str,
    data: dict[str, str],
    headers: dict[str, str] | None = None,
) -> Any:
    body = urllib.parse.urlencode(data).encode()
    request_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    request_headers.update(headers or {})
    request = urllib.request.Request(
        url, data=body, headers=request_headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = response.read()
    except Exception as exc:  # noqa: BLE001
        raise SourceError(f"Request failed: {exc}") from exc
    try:
        return json.loads(payload.decode("utf-8", "replace"))
    except ValueError as exc:
        raise SourceError("Invalid JSON response") from exc


def strip_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    return html.unescape(_HTML_RE.sub("", text)).strip()


def _as_names(value: Any) -> tuple[str, ...]:
    names: list[str] = []

    def add(item: Any) -> None:
        if isinstance(item, str) and item.strip():
            names.append(item.strip())
        elif isinstance(item, dict):
            for key in ("name", "title"):
                if item.get(key):
                    names.append(str(item[key]).strip())
                    return

    if isinstance(value, (str, dict)):
        add(value)
    elif isinstance(value, Iterable):
        for item in value:
            add(item)
    seen: list[str] = []
    for name in names:
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def _first_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)) and value:
        return _first_text(value[0])
    if isinstance(value, dict):
        for key in ("name", "title", "text"):
            if value.get(key):
                return str(value[key])
    return ""


def _cover_from_images(images: Any) -> str:
    if isinstance(images, str):
        return images
    if isinstance(images, dict):
        for key in ("500", "large", "original", "medium", "small", "thumbnail", "url"):
            if images.get(key):
                return str(images[key])
        for value in images.values():
            if value:
                return str(value)
    if isinstance(images, list):
        for entry in images:
            if isinstance(entry, dict):
                url = entry.get("url") or entry.get("src")
                if url:
                    return str(url)
            elif isinstance(entry, str):
                return entry
    return ""


def _extract_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("items", "results", "books", "data", "docs"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if any(key in data for key in ("asin", "title")):
            return [data]
    return []


def _year_from(value: Any) -> str:
    match = re.search(r"\d{4}", str(value or ""))
    return match.group(0) if match else ""


def _audible_like_book(item: dict[str, Any], source: str) -> LibraryBook:
    """Normalise an AudiMeta/Libex/Audnexus/generic book record."""
    series_title = ""
    series_sequence = ""
    series = item.get("series") or item.get("seriesPrimary")
    if isinstance(series, list) and series:
        first = series[0]
        if isinstance(first, dict):
            series_title = str(
                first.get("title") or first.get("name") or first.get("series") or ""
            )
            series_sequence = str(
                first.get("sequence") or first.get("position") or ""
            )
        elif isinstance(first, str):
            series_title = first
    elif isinstance(series, str):
        series_title = series
    elif isinstance(series, dict):
        series_title = str(series.get("title") or series.get("name") or "")
        series_sequence = str(series.get("sequence") or series.get("position") or "")

    year = ""
    for key in (
        "release_date",
        "releaseDate",
        "publication_datetime",
        "issue_date",
        "publishedYear",
        "published_at",
        "datePublished",
        "publishedDate",
    ):
        year = _year_from(item.get(key))
        if year:
            break

    runtime = item.get("runtime_length_min") or item.get("runtimeLengthMin")
    if runtime is None and item.get("duration") is not None:
        try:
            runtime = round(float(item["duration"]) / 60)
        except (TypeError, ValueError):
            runtime = None
    try:
        runtime_min = int(runtime) if runtime is not None else None
    except (TypeError, ValueError):
        runtime_min = None

    genres: list[str] = []
    for ladder in item.get("category_ladders") or []:
        for node in ladder.get("ladder") or []:
            name = node.get("name") if isinstance(node, dict) else None
            if name and str(name) not in genres:
                genres.append(str(name))
    for category in item.get("genres") or []:
        name = category.get("name") if isinstance(category, dict) else category
        if name and str(name) not in genres:
            genres.append(str(name))
    for tag in item.get("tags") or []:
        name = tag.get("name") if isinstance(tag, dict) else tag
        if name and str(name) not in genres:
            genres.append(str(name))

    return LibraryBook(
        asin=str(item.get("asin") or ""),
        title=str(item.get("title") or item.get("name") or "").strip(),
        subtitle=str(item.get("subtitle") or "").strip(),
        authors=_as_names(item.get("authors") or item.get("author")),
        narrators=_as_names(item.get("narrators") or item.get("narrator")),
        series_title=series_title,
        series_sequence=series_sequence,
        publisher=str(
            item.get("publisher")
            or item.get("publisher_name")
            or item.get("publisherName")
            or ""
        ),
        year=year,
        language=_first_text(item.get("language")),
        runtime_min=runtime_min,
        cover_url=_cover_from_images(
            item.get("product_images")
            or item.get("images")
            or item.get("image")
            or item.get("coverImage")
            or item.get("cover")
        ),
        description=strip_html(
            str(item.get("description") or item.get("summary") or "")
        ),
        genres=tuple(genres[:6]),
        source=source,
        explicit=bool(item.get("isAdult")) or explicit_from_genres(genres),
    )


def _book_from_abs(item: dict[str, Any], source: str) -> LibraryBook:
    """Normalise one Audiobookshelf custom-metadata-provider match."""
    series_title = ""
    series_sequence = ""
    series = item.get("series")
    if isinstance(series, list) and series:
        first = series[0]
        if isinstance(first, dict):
            series_title = str(first.get("series") or first.get("name") or "")
            series_sequence = str(first.get("sequence") or first.get("position") or "")
        elif isinstance(first, str):
            series_title = first
    elif isinstance(series, str):
        series_title = series
    duration = item.get("duration")
    runtime_min = None
    if isinstance(duration, (int, float)) and duration > 0:
        runtime_min = round(duration / 60)
    genres = _as_names(item.get("genres"))
    return LibraryBook(
        asin=str(item.get("asin") or ""),
        title=str(item.get("title") or "").strip(),
        subtitle=str(item.get("subtitle") or "").strip(),
        authors=_as_names(item.get("author") or item.get("authors")),
        narrators=_as_names(item.get("narrator") or item.get("narrators")),
        series_title=series_title,
        series_sequence=series_sequence,
        publisher=str(item.get("publisher") or ""),
        year=str(item.get("publishedYear") or ""),
        language=_first_text(item.get("language")),
        runtime_min=runtime_min,
        cover_url=str(item.get("cover") or ""),
        description=strip_html(str(item.get("description") or "")),
        genres=genres,
        source=source,
        explicit=explicit_from_genres(genres),
    )


class LibexSource:
    """Open Audible metadata mirror."""

    name = "Libex"
    supports_asin_lookup = True

    def __init__(self, base_url: str = "https://libexdb.com", region: str = "us") -> None:
        self.base_url = (base_url or "https://libexdb.com").rstrip("/")
        self.region = region or "us"

    def lookup_asin(self, asin: str) -> LibraryBook | None:
        attempts = (
            (f"{self.base_url}/db/book/{asin}", {"region": self.region}),
            (f"{self.base_url}/book/{asin}", None),
        )
        for url, params in attempts:
            try:
                data = _get_json(url, params)
            except SourceError:
                continue
            for item in _extract_items(data):
                book = _audible_like_book(item, self.name)
                if book.title:
                    return book
        return None

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        params = {"title": title[:200], "limit": str(limit)}
        if author:
            params["author"] = author[:200]
        try:
            data = _get_json(f"{self.base_url}/db/search/books", params)
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for item in _extract_items(data):
            book = _audible_like_book(item, self.name)
            if book.title:
                books.append(book)
        return books


class AudnexusSource:
    """Audiobook metadata aggregation API (https://audnex.us, self-hostable)."""

    name = "Audnexus"
    supports_asin_lookup = True

    def __init__(
        self, base_url: str = "https://api.audnex.us", region: str = "us"
    ) -> None:
        self.base_url = (base_url or "https://api.audnex.us").rstrip("/")
        self.region = region or "us"

    def lookup_asin(self, asin: str) -> LibraryBook | None:
        try:
            data = _get_json(
                f"{self.base_url}/books/{asin}", {"region": self.region}
            )
        except SourceError:
            return None
        if not isinstance(data, dict):
            return None
        book = _audible_like_book(data, self.name)
        return book if book.title else None

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        query = " ".join(part for part in (title, author) if part).strip()
        if not query:
            return []
        try:
            data = _get_json(
                f"{self.base_url}/books/search",
                {"q": query[:200], "region": self.region},
            )
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for item in _extract_items(data):
            book = _audible_like_book(item, self.name)
            if book.title:
                books.append(book)
        return books[:limit]


def parse_abs_provider(line: str) -> tuple[str, str] | None:
    """Parse one configured provider line: ``URL`` or ``Name = URL``."""
    line = (line or "").strip()
    if not line or line.startswith("#"):
        return None
    name = ""
    url = line
    if "=" in line:
        candidate_name, _, candidate_url = line.partition("=")
        if candidate_url.strip().lower().startswith("http"):
            name, url = candidate_name.strip(), candidate_url.strip()
    if not url.lower().startswith("http"):
        url = "http://" + url
    if not name:
        parsed = urllib.parse.urlparse(url)
        segments = [segment for segment in parsed.path.split("/") if segment]
        raw = segments[-1] if segments else (parsed.hostname or "ABS")
        name = raw.replace("-", " ").replace("_", " ").title()
    return name, url


class AbsProviderSource:
    """Any Audiobookshelf custom metadata provider (Storytel, Podium, …)."""

    supports_asin_lookup = False

    def __init__(self, base_url: str, name: str = "ABS provider", auth: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.name = name
        self.auth = auth

    def _headers(self) -> dict[str, str]:
        return {"Authorization": self.auth} if self.auth else {}

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        params = {"query": title}
        if author:
            params["author"] = author
        try:
            data = _get_json(
                f"{self.base_url}/search", params, headers=self._headers()
            )
        except SourceError:
            return []
        items = data.get("matches") if isinstance(data, dict) else data
        books: list[LibraryBook] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            book = _book_from_abs(item, self.name)
            if book.title:
                books.append(book)
        return books[:limit]


class AudioSiloSource:
    """AudioSilo open audiobook database (https://audiosilo.app)."""

    name = "AudioSilo"
    supports_asin_lookup = False

    def __init__(self, base_url: str = "https://meta.audiosilo.app") -> None:
        self.base_url = (base_url or "https://meta.audiosilo.app").rstrip("/")

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        params = {"query": title}
        if author:
            params["author"] = author
        try:
            data = _get_json(f"{self.base_url}/abs/search", params)
        except SourceError:
            return []
        items = data.get("matches") if isinstance(data, dict) else data
        books: list[LibraryBook] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            book = _book_from_abs(item, self.name)
            if book.title:
                books.append(book)
        return books[:limit]


class AudiobookDBSource:
    """AudiobookDB catalog API (https://audiobookdb.org)."""

    name = "AudiobookDB"
    supports_asin_lookup = True

    def __init__(
        self, base_url: str = "https://api.audiobookdb.org/api", api_key: str = ""
    ) -> None:
        self.base_url = (base_url or "https://api.audiobookdb.org/api").rstrip("/")
        self.api_key = api_key.strip()

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": f"{USER_AGENT} (audiobook-renamer)"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    def lookup_asin(self, asin: str) -> LibraryBook | None:
        try:
            data = _get_json(
                f"{self.base_url}/audiobooks/external/audible/{asin}",
                headers=self._headers(),
            )
        except SourceError:
            return None
        if not isinstance(data, dict):
            return None
        book = _audible_like_book(data, self.name)
        return book if book.title else None

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        params = {"q": title, "take": str(max(1, min(limit, 100)))}
        try:
            data = _get_json(
                f"{self.base_url}/books", params, headers=self._headers()
            )
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for item in _extract_items(data):
            book = _audible_like_book(item, self.name)
            if book.title:
                books.append(book)
        return books


class SpotifySource:
    """Spotify Web API audiobook catalog (needs client id + secret)."""

    name = "Spotify"
    supports_asin_lookup = False
    TOKEN_URL = "https://accounts.spotify.com/api/token"
    SEARCH_URL = "https://api.spotify.com/v1/search"

    def __init__(self, client_id: str = "", client_secret: str = "") -> None:
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self._token = ""
        self._token_expires = 0.0

    def _access_token(self) -> str:
        import base64
        import time

        if self._token and time.time() < self._token_expires - 30:
            return self._token
        if not self.client_id or not self.client_secret:
            raise SourceError("Spotify client id/secret missing")
        credentials = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()
        data = _post_form_json(
            self.TOKEN_URL,
            {"grant_type": "client_credentials"},
            headers={"Authorization": f"Basic {credentials}"},
        )
        if not isinstance(data, dict) or not data.get("access_token"):
            raise SourceError("Spotify did not return an access token")
        self._token = str(data["access_token"])
        try:
            expires = float(data.get("expires_in") or 3600)
        except (TypeError, ValueError):
            expires = 3600.0
        self._token_expires = time.time() + expires
        return self._token

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        query = " ".join(part for part in (title, author) if part).strip()
        if not query:
            return []
        try:
            token = self._access_token()
        except SourceError:
            return []
        params = {
            "q": query[:150],
            "type": "audiobook",
            "limit": str(max(1, min(limit, 10))),
        }
        try:
            data = _get_json(
                self.SEARCH_URL,
                params,
                headers={"Authorization": f"Bearer {token}"},
            )
        except SourceError:
            return []
        if not isinstance(data, dict):
            return []
        container = data.get("audiobooks") or {}
        books: list[LibraryBook] = []
        for item in container.get("items") or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            images = item.get("images") or []
            cover = ""
            if images and isinstance(images[0], dict):
                cover = str(images[0].get("url") or "")
            books.append(
                LibraryBook(
                    asin=f"SP:{item.get('id') or ''}",
                    title=str(item.get("name") or "").strip(),
                    authors=_as_names(item.get("authors")),
                    narrators=_as_names(item.get("narrators")),
                    publisher=str(item.get("publisher") or ""),
                    year=_year_from(item.get("release_date")),
                    cover_url=cover,
                    description=strip_html(str(item.get("description") or "")),
                    source=self.name,
                )
            )
        return books


class GoogleBooksSource:
    """Google Books API; an API key raises the quota but is optional."""

    name = "Google Books"
    ENDPOINT = "https://www.googleapis.com/books/v1/volumes"

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key.strip()

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        query = f'intitle:"{title}"'
        if author:
            query += f' inauthor:"{author}"'
        params = {"q": query, "maxResults": str(max(1, min(limit, 40)))}
        if self.api_key:
            params["key"] = self.api_key
        try:
            data = _get_json(self.ENDPOINT, params)
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for item in _extract_items(data):
            info = item.get("volumeInfo") or {}
            if not isinstance(info, dict):
                continue
            links = info.get("imageLinks") or {}
            cover = str(
                links.get("thumbnail") or links.get("smallThumbnail") or ""
            ).replace("http://", "https://")
            book = LibraryBook(
                asin=f"GB:{item.get('id') or ''}",
                title=str(info.get("title") or "").strip(),
                subtitle=str(info.get("subtitle") or "").strip(),
                authors=_as_names(info.get("authors")),
                publisher=str(info.get("publisher") or ""),
                year=_year_from(info.get("publishedDate")),
                language=str(info.get("language") or ""),
                cover_url=cover,
                description=strip_html(str(info.get("description") or "")),
                genres=tuple(str(c) for c in info.get("categories") or ()),
                source=self.name,
                explicit=info.get("maturityRating") == "MATURE"
                or explicit_from_genres(info.get("categories") or ()),
            )
            if book.title:
                books.append(book)
        return books


class OpenLibrarySource:
    """Open Library search API (no key required)."""

    name = "Open Library"
    ENDPOINT = "https://openlibrary.org/search.json"

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        params = {
            "title": title,
            "limit": str(limit),
            "fields": "key,title,author_name,first_publish_year,cover_i,subject",
        }
        if author:
            params["author"] = author
        try:
            data = _get_json(self.ENDPOINT, params)
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for doc in (data.get("docs") if isinstance(data, dict) else None) or []:
            if not isinstance(doc, dict) or not doc.get("title"):
                continue
            cover = ""
            if doc.get("cover_i"):
                cover = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"
            books.append(
                LibraryBook(
                    asin=f"OL:{doc.get('key') or ''}",
                    title=str(doc.get("title") or "").strip(),
                    authors=_as_names(doc.get("author_name")),
                    year=str(doc.get("first_publish_year") or ""),
                    cover_url=cover,
                    genres=tuple(str(s) for s in (doc.get("subject") or [])[:3]),
                    source=self.name,
                    explicit=explicit_from_genres(doc.get("subject") or ()),
                )
            )
        return books


class ITunesSource:
    """Apple Books / iTunes audiobook catalog (no key required)."""

    name = "Apple Books"
    ENDPOINT = "https://itunes.apple.com/search"

    def search(self, title: str, author: str = "", limit: int = 10) -> list[LibraryBook]:
        term = " ".join(part for part in (title, author) if part).strip()
        if not term:
            return []
        params = {"term": term, "entity": "audiobook", "limit": str(limit)}
        try:
            data = _get_json(self.ENDPOINT, params)
        except SourceError:
            return []
        books: list[LibraryBook] = []
        for result in (data.get("results") if isinstance(data, dict) else None) or []:
            if not isinstance(result, dict):
                continue
            cover = str(result.get("artworkUrl100") or "").replace(
                "100x100", "600x600"
            )
            explicitness = str(
                result.get("collectionExplicitness")
                or result.get("trackExplicitness")
                or result.get("advisoryRating")
                or ""
            ).casefold()
            book = LibraryBook(
                asin=f"IT:{result.get('collectionId') or result.get('trackId') or ''}",
                title=str(
                    result.get("trackName") or result.get("collectionName") or ""
                ).strip(),
                authors=_as_names(result.get("artistName")),
                year=_year_from(result.get("releaseDate")),
                cover_url=cover,
                description=strip_html(str(result.get("description") or "")),
                genres=tuple(str(g) for g in result.get("genres") or ()),
                source=self.name,
                explicit=explicitness == "explicit"
                or explicit_from_genres(result.get("genres") or ()),
            )
            if book.title:
                books.append(book)
        return books


def build_sources(settings: SourceSettings) -> list:
    """Instantiate enabled sources in priority order."""
    sources: list = []
    if settings.libex_enabled:
        sources.append(
            LibexSource(base_url=settings.libex_url, region=settings.region)
        )
    if settings.audnexus_enabled:
        sources.append(
            AudnexusSource(base_url=settings.audnexus_url, region=settings.region)
        )
    if settings.audiobookdb_enabled:
        sources.append(
            AudiobookDBSource(
                base_url=settings.audiobookdb_url,
                api_key=settings.audiobookdb_api_key,
            )
        )
    if settings.audiosilo_enabled:
        sources.append(AudioSiloSource(base_url=settings.audiosilo_url))
    for line in settings.abs_providers:
        parsed = parse_abs_provider(line)
        if parsed is not None:
            name, url = parsed
            sources.append(
                AbsProviderSource(url, name=name, auth=settings.abs_auth)
            )
    if settings.google_books_enabled:
        sources.append(GoogleBooksSource(api_key=settings.google_books_api_key))
    if settings.openlibrary_enabled:
        sources.append(OpenLibrarySource())
    if settings.itunes_enabled:
        sources.append(ITunesSource())
    if settings.spotify_enabled:
        sources.append(
            SpotifySource(
                client_id=settings.spotify_client_id,
                client_secret=settings.spotify_client_secret,
            )
        )
    return sources


def _scored_source_candidates(
    book: ScannedBook,
    source,
    title: str,
    author: str,
    min_score: float,
) -> list[tuple[LibraryBook, float, str]]:
    """Query one source and return its scored candidates, best first."""
    candidates: list[LibraryBook] = []
    try:
        if book.asin and getattr(source, "supports_asin_lookup", False):
            exact = source.lookup_asin(book.asin)
            if exact is not None:
                candidates.append(exact)
        if title:
            candidates.extend(source.search(title, author))
    except Exception:  # noqa: BLE001 - one broken source must not stop the chain
        return []
    scored: list[tuple[LibraryBook, float, str]] = []
    for candidate in candidates:
        if (
            candidate.asin
            and book.asin
            and candidate.asin.upper() == book.asin.upper()
        ):
            score, reason = 1.0, "ASIN match"
        else:
            score, reason = score_match(book, candidate)
        if score >= min_score:
            scored.append((candidate, score, f"{source.name}: {reason}"))
    scored.sort(key=lambda entry: entry[1], reverse=True)
    return scored


def lookup_external(
    book: ScannedBook,
    sources: list,
    *,
    min_score: float = MIN_MATCH_SCORE,
    early_exit: float = EARLY_EXIT_SCORE,
) -> tuple[LibraryBook, float, str] | None:
    """Find the best external metadata match for a scanned book.

    Returns ``(book, score, reason)`` or None. ASIN lookups are tried first
    when the scanned book carries an ASIN.
    """
    if not sources:
        return None
    title = book.tag_title or book.tag_album or clean_folder_hint(book.folder.name)
    author = book.tag_author
    best: tuple[LibraryBook, float, str] | None = None
    for source in sources:
        scored = _scored_source_candidates(book, source, title, author, min_score)
        if not scored:
            continue
        top = scored[0]
        if best is None or top[1] > best[1] + 0.02:
            best = top
        if top[1] >= early_exit:
            return best
    return best


def gather_external_candidates(
    book: ScannedBook,
    sources: list,
    *,
    min_score: float = MIN_MATCH_SCORE,
    per_source: int = 4,
) -> list[tuple[LibraryBook, float, str]]:
    """Return scored candidates from *every* source, best first.

    Unlike :func:`lookup_external` this does not stop at the first good hit -
    the caller keeps the alternatives so the user can pick another source.
    """
    if not sources:
        return []
    title = book.tag_title or book.tag_album or clean_folder_hint(book.folder.name)
    author = book.tag_author
    collected: list[tuple[LibraryBook, float, str]] = []
    seen: set[tuple[str, str]] = set()
    for source in sources:
        scored = _scored_source_candidates(book, source, title, author, min_score)
        for candidate, score, reason in scored[:per_source]:
            key = (candidate.title.casefold(), candidate.author.casefold())
            if key in seen:
                continue
            seen.add(key)
            collected.append((candidate, score, reason))
    collected.sort(key=lambda entry: entry[1], reverse=True)
    return collected
