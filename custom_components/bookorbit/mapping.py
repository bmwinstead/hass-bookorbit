"""Turn BookOrbit book cards into the rows the services return.

The play_media id is the MA provider URI `bookorbit://audiobook/<book id>`.
MA's provider item id is the BookOrbit book id (see `parse_audiobook` in
music_assistant/providers/bookorbit/parsers.py). MA resolves the provider
domain as well as the instance id, so no instance id is needed.
"""

from __future__ import annotations

from typing import Any

from .const import COVER_URL, MA_PROVIDER_DOMAIN


def ma_media_id(book_id: int) -> str:
    """Return the string for `media_player.play_media` on a Music Assistant player."""
    return f"{MA_PROVIDER_DOMAIN}://audiobook/{book_id}"


def cover_path(book: dict[str, Any]) -> str | None:
    """Return the unsigned HA path of the cover, or None if the book has none."""
    if not book.get("hasCover"):
        return None
    path = COVER_URL.format(book_id=book["id"])
    version = book.get("coverVersion")
    return f"{path}?v={version}" if version else path


def series_of(book: dict[str, Any]) -> list[dict[str, Any]]:
    """Return `[{id, name, index}]` in display order.

    A card without memberships may still carry its primary series.
    """
    memberships = sorted(
        book.get("seriesMemberships") or [], key=lambda m: m.get("displayOrder", 0)
    )
    if not memberships and book.get("seriesId") is not None:
        memberships = [book]
    return [
        {
            "id": m["seriesId"],
            "name": m.get("seriesName"),
            "index": m.get("seriesIndex"),
        }
        for m in memberships
        if m.get("seriesId") is not None
    ]


def parse_book(
    book: dict[str, Any],
    duration_seconds: float | None,
    playback: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build one `get_library` row. `cover_url` is set later, because it is signed."""
    percent = book.get("readingProgress")
    position = None
    if playback:
        percent = playback.get("percentage", percent)
        position = playback["positionMs"] / 1000
    return {
        "book_id": book["id"],
        "title": book.get("title"),
        "authors": book.get("authors") or [],
        "narrators": book.get("narrators") or [],
        "series": series_of(book),
        "cover_path": cover_path(book),
        "duration_seconds": duration_seconds,
        "progress": None
        if percent is None
        else {"position_seconds": position, "percent": percent},
        "ma_media_id": ma_media_id(book["id"]),
    }
