"""Download cover art for embedding into audio files."""

from __future__ import annotations

import urllib.request


def fetch_cover(url: str, timeout: float = 20.0) -> tuple[bytes, str] | None:
    """Return (image bytes, mime type) for *url*, or None on any failure."""
    if not url:
        return None
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "AudibleRenamer/0.1"}
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
            mime = (response.headers.get_content_type() or "image/jpeg").lower()
    except Exception:  # noqa: BLE001 - network failures are non-fatal
        return None
    if mime not in ("image/jpeg", "image/png"):
        mime = "image/jpeg"
    return data, mime
