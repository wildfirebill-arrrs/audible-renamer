# Audible Renamer

[![CI](https://github.com/wildfirebill-arrrs/audible-renamer/actions/workflows/ci.yml/badge.svg)](https://github.com/wildfirebill-arrrs/audible-renamer/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/license-MIT-green)

A desktop **audiobook organizer** for Windows, macOS and Linux: it bulk-renames
audiobook files **and their containing folders**, writes richer metadata into
`.m4b`, `.mp3` and `.flac` files, generates NFO sidecars and keeps cue sheets and
cover images in sync – using metadata from your Audible library or from free
community audiobook databases.

Built on [mkb79/Audible](https://github.com/mkb79/Audible) for the Audible API,
[mutagen](https://mutagen.readthedocs.io/) for audio tags and PySide6 for the GUI.

**Contents:** [Features](#features) · [Setup](#setup) · [Run](#run) ·
[How to use](#how-to-use) · [Metadata sources](#metadata-sources) ·
[FAQ](#faq) · [Development](#development)

## Features

- **Audible library sync** – sign in with your Amazon account (OTP / CAPTCHA /
  approval prompts are handled in the dialog), fetch your whole library, or
  import a library JSON export offline.
- **Bulk renaming** – scan a folder tree, review every book in one table, tick
  the ones you want, and rename them all in one go.
- **Folder + file renaming** – renames each book's containing folder and every
  audio file inside it (multi-part books get `Part 1`, `Part 2`, … automatically).
  Loose audiobook files that aren't in a folder get a folder created and are
  moved into it.
- **Supporting files** – cue sheets, playlists, cover images, `metadata.json`,
  PDFs and other companion files are renamed along with the book; cue/m3u file
  references are rewritten to the new audio names, and the primary cover image
  is normalised to `cover.<ext>`. Optional cleanup removes `desktop.ini` /
  `icon.ico` (undoable).
- **Presets and custom templates** – `{author} - {title}`, `{series} #{series_index} - {title}`,
  and anything you want, with format specs like `{series_index:0>2}`.
- **Metadata enrichment** – writes title, subtitle, author, narrator, series,
  series position, year, genre, publisher, language, description and ASIN into
  `.m4b/.m4a/.mp4`, `.mp3` and `.flac` files, and can embed cover art (from
  Audible, or from a local cover image when there is no Audible match).
- **NFO metadata files** – optional full-metadata `.nfo` sidecar per book
  (title, author, narrator, series, publisher, runtime, technical details,
  description, …), with a live preview.
- **Smart matching** – matches books to Audible by ASIN first, then fuzzy
  title/author/series matching. Every match can be overridden by hand.
- **Fallback metadata sources** – books with no Audible match are looked up in
  Libex and Audnexus (open Audible metadata mirrors), Google Books (optional
  API key), Open Library and Apple Books, in that order.
- **Automatic markers** – names can automatically get the series position
  (` - 01`, zero padded), the genre (`[Fantasy]`, first genre only), the
  language for non-English books (`[German]`) and an explicit-content marker
  (`[Explicit]`), each individually configurable; the explicit flag is also
  written to file tags.
- **Undo** – every batch is journaled; "Undo last batch" restores names and
  metadata.
- **Conflict handling** – skip, auto-number or overwrite/merge.
- Works **offline from embedded tags** too – the Audible library is optional.

## Requirements

- Python 3.11+
- An Audible account (for library metadata) – or just your existing tags
- Windows, macOS or Linux (developed and tested on Windows)

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e .
```

or run `setup.ps1` on Windows.

## Run

```powershell
audible-renamer
# or
.\.venv\Scripts\python -m audible_renamer
# or double-click run_gui.bat
```

## How to use

1. **Sign in** – click *Sign in…*, pick your marketplace, enter your Amazon
   email and password. If Amazon asks for an OTP, a verification code, a
   CAPTCHA answer or an approval, the dialog asks you for it. Your device
   registration is stored locally; you only sign in once.
2. **Choose your audiobooks folder** and click **Scan**. Every folder that
   directly contains audio files becomes one book row.
3. **Review the table** – the *Audible match* column shows the best match and
   confidence. Double-click it to pick a different book, or right-click a row
   to ignore it or use the embedded tags.
4. **Pick a naming preset** (or type your own template) for file and folder
   names. The preview columns update live.
5. **Choose operations** – rename files, rename folders, write tags, embed
   covers, and what to do on conflicts.
6. **Click Rename N selected…** – you get a summary first, then it runs with a
   progress bar (and a Cancel button).
7. **Undo last batch** if you don't like the result.

## Supporting files

Folders often contain more than audio. With **Rename supporting files** enabled
(default), the app also handles:

- **`.cue` / `.m3u` / `.m3u8`** – the first playlist is renamed to match the
  first audio file, and its `FILE` / entry lines are rewritten to the new audio
  file names, so it keeps working after the rename.
- **Cover images** (`.jpg .jpeg .png .webp .gif .bmp`) – if the main image has a
  random name it becomes `cover.<ext>`; images already named `cover`, `folder`,
  `front`, … are left alone. Other images keep their names.
- **`metadata.json`** – renamed to match the first audio file; other `.json`
  files keep their names.
- **`desktop.ini` / `icon.ico`** – with **Delete desktop.ini / icon.ico**
  enabled (default), these Windows folder-decoration files are removed. Each
  deletion is backed up in the undo journal, so **Undo last batch** restores
  them.
- **Everything else** (`.pdf .nfo .txt .log .sfv .opf`) keeps its name and simply
  moves with the folder.

When **Embed cover art** is on and a book has no Audible cover, the local cover
image is embedded instead. Cue/playlist edits are journaled, so **Undo last
batch** restores their old content as well.

## Metadata sources

When a book has no match in your Audible library, the app queries external
sources in this order and keeps the best-scoring result:

| Source | Key needed | Notes |
| --- | --- | --- |
| [Libex](https://github.com/LibexHQ/Libex) | none | Open Audible metadata mirror (`https://libexdb.com`, self-hostable). Also tries a direct ASIN lookup first. |
| [Audnexus](https://github.com/laxamentumtech/audnexus) | none | Audiobook metadata aggregation API (`https://api.audnex.us`, self-hostable). ASIN lookup plus catalog search. |
| [AudioSilo](https://github.com/kodestar/audiosilo-meta) | none | Community audiobook database (`https://meta.audiosilo.app`, self-hostable). |
| [AudiobookDB](https://audiobookdb.org) | optional | Curated audiobook database; ASIN lookup and catalog search. |
| Audiobookshelf providers – [abs-tract](https://github.com/ahobsonsayers/abs-tract), [abs-agg](https://github.com/vito0912/abs-agg), [Storytel](https://github.com/Revisor01/abs-storytel-provider), [Podium](https://github.com/lkiesow/abs-metadata-podium), … | per provider | Any [ABS-protocol](https://github.com/advplyr/audiobookshelf) provider you self-host. Add base URLs one per line. |
| [Google Books](https://developers.google.com/books) | optional | An API key raises the quota. |
| [Open Library](https://openlibrary.org/developers/api) | none | Bibliographic data and covers. |
| [Apple Books / iTunes](https://performance-partners.apple.com/search-api) | none | Audiobook catalog listings with covers. |
| [Spotify](https://developer.spotify.com/) | client id + secret | Audiobook search through the Spotify Web API (setup below). |

Configure them with **Sources…** (or *Library → Metadata sources…*): toggle each
source, edit the Libex / Audnexus / AudioSilo / AudiobookDB URLs and the shared
marketplace, add your Audiobookshelf provider URLs (optionally
`Name = URL`), and paste API keys for the services that need them.

### Spotify setup

This is a desktop app, so there is no browser login or redirect dance - it uses
Spotify's OAuth **client-credentials** flow, which only needs an app
registration on your side:

1. Sign in at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
   with any Spotify account (a free account is fine).
2. Click **Create app** and give it any name and description, e.g.
   "Audible Renamer".
3. Open the app's **Settings**, copy the **Client ID**, then click
   **View client secret** and copy that as well.
4. If the dashboard insists on a redirect URI, enter
   `http://127.0.0.1:8888/callback` - this app never uses it.
5. In Audible Renamer open **Sources…**, tick **Spotify**, paste the client ID
   and secret, and save.

How it works: the app exchanges the ID/secret for a short-lived token at
`accounts.spotify.com` (kept in memory, refreshed automatically) and searches
`api.spotify.com` with only the book's title/author. No Spotify password is
ever stored, and no user data is requested. Coverage depends on Spotify's
audiobook catalog for your market - titles it doesn't have simply fall through
to the other sources.

### Google Books key

Google Books works without a key (with a small anonymous quota). If you hit
the quota, create a key in the [Google Cloud Console](https://console.cloud.google.com/):
enable the **Books API**, create an **API key**, and paste it under *Sources…*. Only the book's title and author are sent to a service, and only for books
that didn't match your Audible library. Matches from these sources show the
source name in the *Audible match* column (e.g. `… (Libex)`) and can still be
overridden per row. Double-click a match cell (or right-click → **Choose
match…**) to switch between results from any source – the dialog has a
**Source** filter listing the Audible library, Libex, Google Books, Open
Library and Apple Books. Right-click a row → **Look up online** retries a
single book.

## NFO files

With **Create .nfo metadata file** enabled, every processed book gets an NFO
sidecar containing the full metadata set:

- **General** – title, subtitle, author, narrator, series, position, publisher,
  year, language, runtime, genre, ASIN, source (Audible library or embedded
  tags) and folder.
- **Media** – file count, formats, bitrate, sample rate, channels, total
  duration and total size.
- **Files** – every audio file with its size, duration, codec and bitrate.
- **Description** – the Audible synopsis (or the embedded description),
  wrapped for terminals.

The header is a plain NFO header:

```
════════════════════════════════════════════════════════════════════════
  AUDIOBOOK NFO
  generated 2026-12-17 10:00  ·  Audible Renamer
════════════════════════════════════════════════════════════════════════
```

Right-click a row → **Preview NFO…** to see exactly what will be written for
that book. NFOs are written as CP437 (the classic NFO encoding), so the
box-drawing characters render correctly in NFO viewers; typographic
quotes/dashes from Audible descriptions are transliterated to ASCII first. If
an NFO already exists, the conflict setting decides: *skip* leaves it alone,
*auto-number* creates a second one, *overwrite/merge* replaces it (and undo
restores the old content).

## Template tokens

| Token | Meaning |
| --- | --- |
| `{author}` / `{author_sort}` | Author(s), plain or `Last, First` |
| `{title}` / `{subtitle}` / `{full_title}` | Title fields |
| `{series}` / `{series_index}` / `{series_pad}` | Series name, position, zero-padded position (omnibus ranges like `01-05` are kept) |
| `{narrator}` | Narrator(s) |
| `{year}` / `{publisher}` / `{language}` / `{runtime}` | More metadata |
| `{genre}` / `{genres}` | First genre / all genres |
| `{explicit}` | `Explicit` when flagged explicit, else empty |
| `{asin}` | Audible ASIN |
| `{part}` | Part number for multi-file books |
| `{ext}` | Original extension (files only) |

Empty tokens collapse cleanly (`{author} - {series} - {title}` → `Author - Title`
when there is no series). Format specs work: `{series_index:0>2}` → `03`.

With **Append series number**, **Append genre**, **Append non-English
language** and **Append explicit marker** enabled (default), rendered names also
get the zero-padded series position (` - 01`), `[Fantasy]` (only the first
genre), `[German]` (for any non-English language) and `[Explicit]` appended
automatically - unless the template already contains the corresponding
`{series_pad}`/`{series_index}`, `{genre}`, `{language}` or `{explicit}` token.
Standalone books (no series) get no series segment, so
`{author} - {series} - {title} - {series_pad}` renders as `Author - Title`.
Explicit books are also tagged with iTunes advisory metadata (`rtng` /
`ITUNESADVISORY`) when tags are written.

## Metadata written

| Field | m4b/m4a | mp3 | flac |
| --- | --- | --- | --- |
| Title, subtitle | `©nam`, freeform | `TIT2`, `TIT3` | `TITLE`, `SUBTITLE` |
| Author | `©ART`, `aART` | `TPE1`, `TPE2` | `ARTIST`, `ALBUMARTIST` |
| Narrator | `©wrt` + freeform | `TCOM` + `TXXX` | `NARRATOR`, `COMPOSER` |
| Series / position | `©mvn`, `©mvi`, freeform | `TIT1`, `GRP1`, `TXXX` | `SERIES`, `SERIES-PART` |
| Year, genre, publisher, language | standard atoms | `TDRC`, `TCON`, `TPUB`, `TLAN` | Vorbis comments |
| Description, ASIN | `desc`, freeform `ASIN` | `TXXX` | `DESCRIPTION`, `ASIN` |
| Cover art | `covr` | `APIC` | `PICTURE` |

## Where data is stored

- `%APPDATA%\AudibleRenamer\auth.json` – your Audible device registration
  (unencrypted by default, like audible-cli; keep it private)
- `%APPDATA%\AudibleRenamer\library.json` – cached library metadata
- `%APPDATA%\AudibleRenamer\history\batch-*.jsonl` – undo journals
- `%APPDATA%\AudibleRenamer\settings.json` – UI settings

On macOS/Linux these live under the standard application-support locations.

## FAQ

**Which audio formats are supported?** `.m4b`, `.m4a`, `.mp3`, `.flac`, `.ogg`
and `.opus` are tagged directly; other audio files that can be read are still
renamed.

**Can it rename the containing folder too?** Yes. Folder names have their own
template, and a loose audiobook sitting in the library root gets a folder
created and is moved into it.

**Do I need an Audible subscription?** No. Your Audible library is only used as
a metadata source – the app also works offline from embedded tags and can match
books through free databases and catalogs.

**Can it fix the metadata inside my files?** Yes – title, subtitle, author,
narrator, series and position, year, genre, publisher, language, description
and ASIN are written into the files, and cover art can be embedded.

**Is it safe to run on my whole collection?** Every batch is journaled and can
be undone with one click (*Undo last batch*), and conflicts are skipped by
default rather than overwritten.

**Where are my credentials stored?** Locally, under your per-user application
data folder (`auth.json` for the Audible device registration, `settings.json`
for API keys) – never in the repository.

## Notes and limitations

- One folder containing audio files = one book. Multi-disc layouts
  (`Book/Disc 1/`, `Disc 2/`) are treated as separate books – flatten them first
  if you want them renamed together. Loose audio files directly in the scanned
  root are grouped as one book; with folder renaming enabled they are moved
  into a folder named from the folder template.
- Folder renaming is a single level (no `Author/Series/Book` nesting).
- Undo restores names, cue/playlist contents and the metadata fields this app
  wrote; embedded cover art is not restored by undo.
- Signing in registers a virtual Audible device on your Amazon account. Reuse
  the stored auth; deregister old devices in your Amazon account settings if
  needed.

## Development

```powershell
pip install -e ".[dev]"
python -m pytest
```

The core (templates, matching, scanning, planning, execution) is covered by
headless tests; the GUI tests run with `QT_QPA_PLATFORM=offscreen`.

## Project layout

```
audible_renamer/
  audible_service.py   # Audible login + library fetch/cache/import
  metadata_sources.py  # fallback sources: Libex, Google Books, Open Library, iTunes
  scanner.py           # find book folders, read tags
  matching.py          # fuzzy match to the Audible library
  template_engine.py   # presets, tokens, sanitising
  tag_io.py            # mutagen read/write
  planner.py           # match -> concrete rename/tag plan
  executor.py          # apply plans, undo journal
  gui/                 # PySide6 desktop UI
tests/                 # pytest suite
```

## Contributing

Contributions are welcome - see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). For security issues, follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.
