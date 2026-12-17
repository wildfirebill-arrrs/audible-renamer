"""Tests for the external metadata fallback sources (no real network)."""

from __future__ import annotations

from pathlib import Path

import audible_renamer.metadata_sources as sources_module
from audible_renamer.metadata_sources import (
    AbsProviderSource,
    AudiobookDBSource,
    AudnexusSource,
    AudioSiloSource,
    GoogleBooksSource,
    ITunesSource,
    LibexSource,
    OpenLibrarySource,
    SourceError,
    SourceSettings,
    SpotifySource,
    build_sources,
    gather_external_candidates,
    lookup_external,
    parse_abs_provider,
)
from audible_renamer.models import LibraryBook, ScannedBook

LIBEX_ITEM = {
    "asin": "B0D82C8HK9",
    "title": "The Artemis War Omnibus",
    "subtitle": "The Cassidy Chronicles",
    "authors": [{"name": "Adam Gaffen"}],
    "narrators": [{"name": "Jane Weatherstone"}],
    "series": [{"title": "The Cassidy Chronicles", "sequence": "1"}],
    "publisher": "Ad Astra",
    "release_date": "2024-05-01",
    "language": "english",
    "runtime_length_min": 3206,
    "product_images": {"500": "https://example.com/cover.jpg"},
    "description": "<p>Great <b>book</b>.</p>",
    "category_ladders": [{"ladder": [{"name": "Sci-Fi"}]}],
}


def make_scanned(title: str = "The Way of Kings", author: str = "Brandon Sanderson") -> ScannedBook:
    return ScannedBook(
        folder=Path("G:/audiobooks") / title,
        audio_files=[],
        tag_title=title,
        tag_author=author,
    )


def test_source_settings_roundtrip() -> None:
    settings = SourceSettings()
    assert SourceSettings.from_settings(settings.to_settings()) == settings
    assert settings.any_enabled()


def test_source_settings_defaults() -> None:
    settings = SourceSettings.from_settings(None)
    assert settings.libex_enabled
    assert settings.libex_url == "https://libexdb.com"
    assert settings.google_books_api_key == ""


def test_build_sources_priority() -> None:
    names = [type(source).__name__ for source in build_sources(SourceSettings())]
    assert names == [
        "LibexSource",
        "AudnexusSource",
        "AudiobookDBSource",
        "AudioSiloSource",
        "GoogleBooksSource",
        "OpenLibrarySource",
        "ITunesSource",
    ]


def test_build_sources_with_abs_and_spotify() -> None:
    settings = SourceSettings(
        abs_providers=("http://localhost:5555/goodreads",),
        spotify_enabled=True,
        spotify_client_id="id",
        spotify_client_secret="secret",
    )
    names = [type(source).__name__ for source in build_sources(settings)]
    assert names.index("AbsProviderSource") == names.index("AudioSiloSource") + 1
    assert names[-1] == "SpotifySource"


def test_build_sources_disabled() -> None:
    settings = SourceSettings(
        libex_enabled=False,
        audnexus_enabled=False,
        audiobookdb_enabled=False,
        audiosilo_enabled=False,
        google_books_enabled=False,
        openlibrary_enabled=False,
        itunes_enabled=False,
    )
    assert build_sources(settings) == []
    assert not settings.any_enabled()


def test_libex_lookup_asin(monkeypatch) -> None:
    def fake(url: str, params=None):
        assert "/db/book/B0D82C8HK9" in url
        assert params == {"region": "us"}
        return LIBEX_ITEM

    monkeypatch.setattr(sources_module, "_get_json", fake)
    book = LibexSource().lookup_asin("B0D82C8HK9")
    assert book is not None
    assert book.title == "The Artemis War Omnibus"
    assert book.authors == ("Adam Gaffen",)
    assert book.narrators == ("Jane Weatherstone",)
    assert book.series_title == "The Cassidy Chronicles"
    assert book.series_sequence == "1"
    assert book.year == "2024"
    assert book.runtime_min == 3206
    assert book.description == "Great book."
    assert book.source == "Libex"


def test_libex_lookup_asin_falls_back_to_live_endpoint(monkeypatch) -> None:
    calls: list[str] = []

    def fake(url: str, params=None):
        calls.append(url)
        if "/db/book/" in url:
            raise SourceError("db miss")
        return LIBEX_ITEM

    monkeypatch.setattr(sources_module, "_get_json", fake)
    book = LibexSource().lookup_asin("B0D82C8HK9")
    assert book is not None
    assert any("/book/B0D82C8HK9" in call for call in calls)


def test_libex_search(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module, "_get_json", lambda url, params=None: {"books": [LIBEX_ITEM]}
    )
    books = LibexSource().search("Artemis", "Adam Gaffen")
    assert len(books) == 1
    assert books[0].asin == "B0D82C8HK9"


AUDNEXUS_ITEM = {
    "asin": "B08G9PRS1K",
    "title": "Project Hail Mary",
    "authors": [{"asin": "B00G0WYW92", "name": "Andy Weir"}],
    "narrators": [{"name": "Ray Porter"}],
    "publisherName": "Audible Studios",
    "releaseDate": "2021-05-04T00:00:00.000Z",
    "runtimeLengthMin": 970,
    "language": "english",
    "image": "https://m.media-amazon.com/images/I/cover.jpg",
    "description": "A lone astronaut must save the earth.",
    "genres": [
        {"asin": "1", "name": "Science Fiction & Fantasy", "type": "genre"},
        {"asin": "2", "name": "Science Fiction", "type": "tag"},
    ],
    "seriesPrimary": {"asin": "S1", "name": "Hail Mary", "position": "1"},
}


def test_audnexus_lookup(monkeypatch) -> None:
    def fake(url: str, params=None):
        assert url.endswith("/books/B08G9PRS1K")
        assert params == {"region": "us"}
        return AUDNEXUS_ITEM

    monkeypatch.setattr(sources_module, "_get_json", fake)
    book = AudnexusSource().lookup_asin("B08G9PRS1K")
    assert book is not None
    assert book.title == "Project Hail Mary"
    assert book.authors == ("Andy Weir",)
    assert book.narrators == ("Ray Porter",)
    assert book.publisher == "Audible Studios"
    assert book.year == "2021"
    assert book.runtime_min == 970
    assert book.cover_url == "https://m.media-amazon.com/images/I/cover.jpg"
    assert book.series_title == "Hail Mary"
    assert book.series_sequence == "1"
    assert book.genres == ("Science Fiction & Fantasy", "Science Fiction")
    assert book.source == "Audnexus"


def test_audnexus_search(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None):
        captured["url"] = url
        captured.update(params or {})
        return [AUDNEXUS_ITEM]

    monkeypatch.setattr(sources_module, "_get_json", fake)
    books = AudnexusSource().search("Project Hail Mary", "Andy Weir")
    assert captured["url"].endswith("/books/search")
    assert captured["q"] == "Project Hail Mary Andy Weir"
    assert captured["region"] == "us"
    assert len(books) == 1
    assert books[0].title == "Project Hail Mary"


def test_audnexus_adult_flag_marks_explicit(monkeypatch) -> None:
    item = dict(AUDNEXUS_ITEM, isAdult=True)
    monkeypatch.setattr(sources_module, "_get_json", lambda url, params=None: item)
    book = AudnexusSource().lookup_asin("B08G9PRS1K")
    assert book is not None
    assert book.explicit


def test_itunes_explicitness_marks_explicit(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module,
        "_get_json",
        lambda url, params=None: {
            "results": [
                {
                    "trackName": "A Book",
                    "artistName": "An Author",
                    "collectionExplicitness": "explicit",
                }
            ]
        },
    )
    books = ITunesSource().search("A Book")
    assert books[0].explicit


def test_google_books_mature_rating_marks_explicit(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module,
        "_get_json",
        lambda url, params=None: {
            "items": [
                {
                    "id": "abc",
                    "volumeInfo": {
                        "title": "A Book",
                        "authors": ["An Author"],
                        "maturityRating": "MATURE",
                    },
                }
            ]
        },
    )
    books = GoogleBooksSource().search("A Book")
    assert books[0].explicit


def test_google_books_with_key(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None):
        captured.update(params or {})
        return {
            "items": [
                {
                    "id": "abc",
                    "volumeInfo": {
                        "title": "The Way of Kings",
                        "subtitle": "Book One",
                        "authors": ["Brandon Sanderson"],
                        "publishedDate": "2010-08-31",
                        "publisher": "Tor",
                        "description": "<p>Epic</p>",
                        "categories": ["Fiction"],
                        "imageLinks": {"thumbnail": "http://books.google.com/x.jpg"},
                        "language": "en",
                    },
                }
            ]
        }

    monkeypatch.setattr(sources_module, "_get_json", fake)
    books = GoogleBooksSource(api_key="KEY123").search(
        "The Way of Kings", "Brandon Sanderson"
    )
    assert captured["key"] == "KEY123"
    assert 'intitle:"The Way of Kings"' in captured["q"]
    assert 'inauthor:"Brandon Sanderson"' in captured["q"]
    assert books[0].title == "The Way of Kings"
    assert books[0].year == "2010"
    assert books[0].cover_url == "https://books.google.com/x.jpg"
    assert books[0].description == "Epic"
    assert books[0].source == "Google Books"


def test_google_books_without_key(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None):
        captured.update(params or {})
        return {"items": []}

    monkeypatch.setattr(sources_module, "_get_json", fake)
    GoogleBooksSource().search("Anything")
    assert "key" not in captured


def test_open_library(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module,
        "_get_json",
        lambda url, params=None: {
            "docs": [
                {
                    "key": "/works/OL1W",
                    "title": "A Book",
                    "author_name": ["An Author"],
                    "first_publish_year": 1999,
                    "cover_i": 123,
                    "subject": ["Fiction"],
                }
            ]
        },
    )
    books = OpenLibrarySource().search("A Book")
    assert books[0].cover_url == "https://covers.openlibrary.org/b/id/123-L.jpg"
    assert books[0].year == "1999"
    assert books[0].source == "Open Library"


def test_itunes(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module,
        "_get_json",
        lambda url, params=None: {
            "results": [
                {
                    "trackName": "A Book (Unabridged)",
                    "artistName": "An Author",
                    "releaseDate": "2020-01-01T00:00:00Z",
                    "artworkUrl100": "https://example.com/100x100bb.jpg",
                    "description": "Desc",
                    "genres": ["Audiobooks"],
                    "collectionId": 42,
                }
            ]
        },
    )
    books = ITunesSource().search("A Book")
    assert books[0].cover_url == "https://example.com/600x600bb.jpg"
    assert books[0].authors == ("An Author",)
    assert books[0].asin == "IT:42"
    assert books[0].year == "2020"


class FakeSource:
    name = "Fake"
    supports_asin_lookup = False

    def __init__(self, books: list[LibraryBook], explode: bool = False) -> None:
        self._books = books
        self._explode = explode

    def search(self, title: str, author: str = "", limit: int = 10):
        if self._explode:
            raise RuntimeError("boom")
        return list(self._books)


def test_lookup_external_picks_best() -> None:
    source = FakeSource(
        [
            LibraryBook(asin="", title="Some Other Book", authors=("Nope",)),
            LibraryBook(
                asin="", title="The Way of Kings", authors=("Brandon Sanderson",)
            ),
        ]
    )
    found = lookup_external(make_scanned(), [source])
    assert found is not None
    assert found[0].title == "The Way of Kings"
    assert found[2].startswith("Fake:")


def test_lookup_external_ignores_poor_scores() -> None:
    source = FakeSource([LibraryBook(asin="", title="Completely Different")])
    assert lookup_external(make_scanned(), [source]) is None


def test_lookup_external_survives_broken_source() -> None:
    broken = FakeSource([], explode=True)
    working = FakeSource(
        [LibraryBook(asin="", title="The Way of Kings", authors=("Brandon Sanderson",))]
    )
    found = lookup_external(make_scanned(), [broken, working])
    assert found is not None
    assert found[0].title == "The Way of Kings"


def test_lookup_external_no_sources() -> None:
    assert lookup_external(make_scanned(), []) is None


ABS_ITEM = {
    "title": "Project Hail Mary",
    "subtitle": "",
    "author": "Andy Weir",
    "narrator": "Ray Porter",
    "series": [{"series": "Hail Mary", "sequence": "1"}],
    "genres": ["Science Fiction", "Adventure"],
    "publishedYear": "2021",
    "publisher": "Audible Studios",
    "description": "A lone astronaut.",
    "cover": "https://example.com/cover.jpg",
    "asin": "B08G9PRS1K",
    "language": "english",
    "duration": 58253,
}


def test_parse_abs_provider() -> None:
    assert parse_abs_provider("") is None
    assert parse_abs_provider("# comment") is None
    assert parse_abs_provider("http://localhost:5555/goodreads") == (
        "Goodreads",
        "http://localhost:5555/goodreads",
    )
    assert parse_abs_provider(
        "Storytel = http://localhost:3000/de/audiobook"
    ) == ("Storytel", "http://localhost:3000/de/audiobook")
    assert parse_abs_provider("localhost:3000/audible") == (
        "Audible",
        "http://localhost:3000/audible",
    )


def test_abs_provider_search(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None, headers=None):
        captured["url"] = url
        captured.update(params or {})
        captured["headers"] = headers
        return {"matches": [ABS_ITEM]}

    monkeypatch.setattr(sources_module, "_get_json", fake)
    source = AbsProviderSource(
        "http://localhost:5555/goodreads", name="Goodreads", auth="tok"
    )
    books = source.search("Project Hail Mary", "Andy Weir")
    assert captured["url"] == "http://localhost:5555/goodreads/search"
    assert captured["query"] == "Project Hail Mary"
    assert captured["author"] == "Andy Weir"
    assert captured["headers"] == {"Authorization": "tok"}
    assert books[0].title == "Project Hail Mary"
    assert books[0].narrators == ("Ray Porter",)
    assert books[0].series_title == "Hail Mary"
    assert books[0].runtime_min == 971
    assert books[0].genres == ("Science Fiction", "Adventure")


def test_audiosilo_search(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None, headers=None):
        captured["url"] = url
        captured.update(params or {})
        return {"matches": [ABS_ITEM]}

    monkeypatch.setattr(sources_module, "_get_json", fake)
    books = AudioSiloSource(base_url="http://silo:8080").search(
        "Project Hail Mary", "Andy Weir"
    )
    assert captured["url"] == "http://silo:8080/abs/search"
    assert captured["query"] == "Project Hail Mary"
    assert books[0].narrators == ("Ray Porter",)


AUDIOBOOKDB_ITEM = {
    "id": 123,
    "title": "Project Hail Mary",
    "authors": [{"name": "Andy Weir"}],
    "narrators": [{"name": "Ray Porter"}],
    "series": [{"title": "Hail Mary", "sequence": "1"}],
    "publisher": "Audible Studios",
    "publishedYear": "2021",
    "language": {"name": "English"},
    "coverImage": {"sourceUrl": "https://example.com/cover.jpg"},
    "description": "<p>Great book.</p>",
    "genres": [{"name": "Science Fiction"}],
}


def test_audiobookdb_lookup(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None, headers=None):
        captured["url"] = url
        captured["headers"] = headers
        return AUDIOBOOKDB_ITEM

    monkeypatch.setattr(sources_module, "_get_json", fake)
    book = AudiobookDBSource(api_key="KEY").lookup_asin("B08G9PRS1K")
    assert captured["url"].endswith("/audiobooks/external/audible/B08G9PRS1K")
    assert captured["headers"]["X-API-Key"] == "KEY"
    assert book is not None
    assert book.title == "Project Hail Mary"
    assert book.authors == ("Andy Weir",)
    assert book.narrators == ("Ray Porter",)
    assert book.language == "English"
    assert book.cover_url == "https://example.com/cover.jpg"
    assert book.description == "Great book."


def test_audiobookdb_search_no_key(monkeypatch) -> None:
    captured: dict = {}

    def fake(url: str, params=None, headers=None):
        captured["url"] = url
        captured["params"] = params
        captured["headers"] = headers
        return [AUDIOBOOKDB_ITEM]

    monkeypatch.setattr(sources_module, "_get_json", fake)
    books = AudiobookDBSource().search("Project Hail Mary")
    assert captured["url"].endswith("/books")
    assert captured["params"]["q"] == "Project Hail Mary"
    assert "X-API-Key" not in captured["headers"]
    assert len(books) == 1


def test_spotify_search(monkeypatch) -> None:
    monkeypatch.setattr(
        sources_module,
        "_post_form_json",
        lambda url, data, headers=None: {"access_token": "tok", "expires_in": 3600},
    )
    captured: dict = {}

    def fake_get(url: str, params=None, headers=None):
        captured["url"] = url
        captured["params"] = params
        captured["headers"] = headers
        return {
            "audiobooks": {
                "items": [
                    {
                        "id": "abc",
                        "name": "Project Hail Mary",
                        "authors": [{"name": "Andy Weir"}],
                        "narrators": [{"name": "Ray Porter"}],
                        "publisher": "Audible",
                        "release_date": "2021-05-04",
                        "description": "Desc",
                        "images": [{"url": "https://i.scdn.co/x.jpg"}],
                    }
                ]
            }
        }

    monkeypatch.setattr(sources_module, "_get_json", fake_get)
    source = SpotifySource(client_id="id", client_secret="secret")
    books = source.search("Project Hail Mary", "Andy Weir")
    assert captured["url"] == SpotifySource.SEARCH_URL
    assert captured["params"]["type"] == "audiobook"
    assert captured["headers"]["Authorization"] == "Bearer tok"
    assert books[0].title == "Project Hail Mary"
    assert books[0].authors == ("Andy Weir",)
    assert books[0].narrators == ("Ray Porter",)
    assert books[0].year == "2021"


def test_spotify_without_credentials_returns_empty() -> None:
    assert SpotifySource().search("Anything") == []


def test_gather_external_candidates_multi_source() -> None:
    source_a = FakeSource(
        [
            LibraryBook(
                asin="", title="The Way of Kings", authors=("Brandon Sanderson",)
            )
        ]
    )
    source_b = FakeSource(
        [
            LibraryBook(
                asin="", title="The Way of Kings", authors=("Brandon Sanderson",)
            ),
            LibraryBook(
                asin="", title="The Way of Kings Notes", authors=("Brandon Sanderson",)
            ),
        ]
    )
    results = gather_external_candidates(make_scanned(), [source_a, source_b])
    titles = [entry[0].title for entry in results]
    assert "The Way of Kings" in titles
    assert titles.count("The Way of Kings") == 1  # deduplicated across sources
    scores = [entry[1] for entry in results]
    assert scores == sorted(scores, reverse=True)


def test_gather_external_candidates_per_source_limit() -> None:
    books = [
        LibraryBook(asin="", title=f"The Way of Kings {i}", authors=("Brandon Sanderson",))
        for i in range(10)
    ]
    results = gather_external_candidates(make_scanned(), [FakeSource(books)], per_source=2)
    assert len(results) == 2


def test_gather_external_candidates_no_sources() -> None:
    assert gather_external_candidates(make_scanned(), []) == []
