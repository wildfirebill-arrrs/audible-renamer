# Changelog

All notable changes to this project are documented here, following
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-17

### Added

- Desktop GUI (PySide6) for bulk-renaming audiobook files and folders.
- Audible sign-in and library sync via mkb79/Audible, with offline JSON import
  and a local library cache.
- Naming templates with presets, tokens, format specs and filesystem-safe
  sanitising; separate templates for file and folder names.
- Automatic name markers for series position, genre, non-English language and
  explicit content, each individually configurable.
- Metadata writing (title, subtitle, author, narrator, series, position, year,
  genre, publisher, language, description, ASIN) and cover embedding for
  m4b/m4a/mp4, mp3 and flac.
- NFO generation with full metadata, CP437 encoded.
- Supporting-file handling: cue/m3u reference rewriting, cover-image
  normalisation, `metadata.json` renaming and `desktop.ini`/`icon.ico` cleanup.
- Fallback metadata sources: Libex, Audnexus, AudioSilo, AudiobookDB,
  Audiobookshelf-protocol providers, Google Books, Open Library, Apple Books
  and Spotify, with a per-book source selector.
- Undo journals for every batch (renames, tag writes, text edits, NFOs and
  deletions).
