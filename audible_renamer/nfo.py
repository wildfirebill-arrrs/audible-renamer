"""NFO metadata file generation."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .models import LibraryBook, ScannedBook

RULE_WIDTH = 78
HEADER_RULE = "═" * RULE_WIDTH
FOOTER_RULE = "─" * RULE_WIDTH

#: NFO files are traditionally CP437; transliterate typographic punctuation
#: to ASCII equivalents so it encodes cleanly.
NFO_ENCODING = "cp437"
_TRANSLITERATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2026": "...",
        "\u2022": "*",
        "\u00a0": " ",
        "\u200b": "",
    }
)


@dataclass(slots=True)
class NfoFileInfo:
    """One audio file as it will appear in the NFO."""

    name: str
    size_bytes: int = 0
    duration_sec: float | None = None
    codec: str = ""
    bitrate: int | None = None
    sample_rate: int | None = None
    channels: int | None = None


def human_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{int(value)} B" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024
    return f"{num_bytes} B"


def format_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return ""
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s"


def runtime_from_minutes(minutes: str | int | None) -> str:
    try:
        total = int(minutes)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    hours, mins = divmod(total, 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"


def _section(title: str) -> list[str]:
    prefix = f"  ░▒▓█ {title} "
    return ["", prefix + "─" * max(3, RULE_WIDTH - len(prefix)), ""]


def _field(label: str, value: str, width: int = 16) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    dots = "." * max(3, width - len(label))
    return f"  {label}{dots}: {value}"


def _fields(pairs: list[tuple[str, str]]) -> list[str]:
    lines: list[str] = []
    for label, value in pairs:
        line = _field(label, value)
        if line is not None:
            lines.append(line)
    return lines


def build_nfo(
    library_book: LibraryBook | None,
    scanned: ScannedBook,
    fields: dict[str, str],
    files: list[NfoFileInfo],
    *,
    generated_at: datetime | None = None,
) -> str:
    """Render a full-metadata NFO document."""
    stamp = generated_at or datetime.now()
    tags = scanned.primary_file.tags if scanned.primary_file else {}

    title = fields.get("title") or scanned.best_title_hint
    author = fields.get("author", "")
    asin = fields.get("asin") or scanned.asin
    description = library_book.description if library_book else tags.get("description", "")
    source = "Audible library" if library_book is not None else "Embedded tags"

    total_duration = sum(info.duration_sec or 0 for info in files)
    total_size = sum(info.size_bytes for info in files)
    runtime = runtime_from_minutes(fields.get("runtime")) or format_duration(
        total_duration
    )

    formats = sorted({info.codec for info in files if info.codec})
    if not formats:
        formats = sorted(
            {
                Path(info.name).suffix.lstrip(".").upper()
                for info in files
                if Path(info.name).suffix
            }
        )
    bitrates = [info.bitrate for info in files if info.bitrate]
    sample_rates = sorted({info.sample_rate for info in files if info.sample_rate})
    channel_names = []
    for channels in sorted({info.channels for info in files if info.channels}):
        channel_names.append({1: "Mono", 2: "Stereo"}.get(channels, f"{channels} ch"))

    lines: list[str] = [
        HEADER_RULE,
        "  AUDIOBOOK NFO",
        f"  generated {stamp:%Y-%m-%d %H:%M}  ·  Audible Renamer",
        HEADER_RULE,
    ]

    lines += _section("GENERAL")
    lines += _fields(
        [
            ("Title", title),
            ("Subtitle", fields.get("subtitle", "")),
            ("Author", author),
            ("Narrator", fields.get("narrator", "")),
            ("Series", fields.get("series", "")),
            ("Position", fields.get("series_index", "")),
            ("Publisher", fields.get("publisher", "")),
            ("Year", fields.get("year", "")),
            ("Language", fields.get("language", "")),
            ("Runtime", runtime),
            ("Genre", fields.get("genres") or fields.get("genre", "")),
            ("ASIN", asin),
            ("Source", source),
            ("Folder", scanned.folder.name),
        ]
    )

    lines += _section("MEDIA")
    lines += _fields(
        [
            ("Audio files", str(len(files))),
            ("Formats", ", ".join(formats)),
            ("Bitrate", f"{max(bitrates) // 1000} kbps" if bitrates else ""),
            ("Sample rate", ", ".join(f"{rate} Hz" for rate in sample_rates)),
            ("Channels", ", ".join(channel_names)),
            ("Total duration", format_duration(total_duration)),
            ("Total size", human_size(total_size) if total_size else ""),
        ]
    )

    if files:
        lines += _section("FILES")
        for info in files:
            lines.append(f"  » {info.name}")
            details: list[str] = []
            if info.size_bytes:
                details.append(human_size(info.size_bytes))
            if info.duration_sec:
                details.append(format_duration(info.duration_sec))
            if info.codec:
                details.append(info.codec)
            if info.bitrate:
                details.append(f"{info.bitrate // 1000} kbps")
            if details:
                lines.append("      " + " · ".join(details))

    if description:
        lines += _section("DESCRIPTION")
        for paragraph in description.splitlines() or [description]:
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            lines.extend(
                textwrap.wrap(
                    paragraph,
                    width=RULE_WIDTH - 4,
                    initial_indent="  ",
                    subsequent_indent="  ",
                    break_on_hyphens=False,
                    break_long_words=False,
                )
                or [""]
            )

    lines.append("")
    lines.append(FOOTER_RULE)
    lines.append("  End of NFO")
    lines.append("")
    return "\n".join(lines).translate(_TRANSLITERATION)
