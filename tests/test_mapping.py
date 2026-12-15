"""The book-to-Music-Assistant mapping must not break silently."""

from __future__ import annotations

from homeassistant.components.http.auth import SIGN_QUERY_PARAM
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bookorbit.mapping import ma_media_id, parse_book

from .conftest import API, BOOK_58, BOOK_59, BOOK_60, KEY, mock_server


def ma_parse_uri(uri: str) -> tuple[str, str, str]:
    """The URI branch of `parse_uri` in music_assistant/helpers/uri.py."""
    assert "://" in uri and len(uri.split("/")) >= 4
    provider, rest = uri.split("://", 1)
    media_type, item_id = rest.split("/", 1)
    return media_type, provider, item_id


def test_ma_media_id_is_the_provider_uri_of_the_book_id() -> None:
    # MA provider domain is "bookorbit"; its audiobook item id is str(book id).
    assert ma_parse_uri(ma_media_id(58)) == ("audiobook", "bookorbit", "58")


def test_parse_book_row() -> None:
    row = parse_book(BOOK_58, 3600.0, {"positionMs": 900_000, "percentage": 25.0})
    assert row["ma_media_id"] == "bookorbit://audiobook/58"
    assert row["series"] == [{"id": 7, "name": "The Expanse", "index": 1}]
    assert row["progress"] == {"position_seconds": 900.0, "percent": 25.0}
    assert row["duration_seconds"] == 3600.0
    assert parse_book(BOOK_60, None, None)["progress"] is None


async def test_get_library_service(
    hass: HomeAssistant, entry, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_server(aioclient_mock, [BOOK_58, BOOK_59, BOOK_60])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.services.async_call(
        "bookorbit", "get_library", {}, blocking=True, return_response=True
    )
    books = {b["book_id"]: b for b in result["audiobooks"]}
    assert set(books) == {58, 59, 60}
    assert books[58]["ma_media_id"] == "bookorbit://audiobook/58"
    assert books[58]["cover_url"].startswith("/api/bookorbit/cover/58?v=abc")
    assert f"{SIGN_QUERY_PARAM}=" in books[58]["cover_url"]
    assert books[59]["cover_url"] is None

    by_series = await hass.services.async_call(
        "bookorbit",
        "get_library",
        {"series": "the expanse"},
        blocking=True,
        return_response=True,
    )
    assert {b["book_id"] for b in by_series["audiobooks"]} == {58, 59}
    by_search = await hass.services.async_call(
        "bookorbit",
        "get_library",
        {"search": "mays"},
        blocking=True,
        return_response=True,
    )
    assert [b["book_id"] for b in by_search["audiobooks"]] == [58]

    series = await hass.services.async_call(
        "bookorbit", "get_series", {}, blocking=True, return_response=True
    )
    assert [(s["id"], s["name"], s["book_count"]) for s in series["series"]] == [
        (7, "The Expanse", 2)
    ]

    # one list call, however many service calls
    queries = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert len(queries) == 1
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == f"Bearer {KEY}"


async def test_cover_view_needs_login_and_hides_key(
    hass: HomeAssistant, entry, aioclient_mock, hass_client, hass_client_no_auth
) -> None:
    mock_server(aioclient_mock, [BOOK_58])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    anonymous = await hass_client_no_auth()
    assert (await anonymous.get("/api/bookorbit/cover/58")).status == 401

    client = await hass_client()
    resp = await client.get("/api/bookorbit/cover/58?v=abc")
    assert resp.status == 200
    assert await resp.read() == b"JPEGDATA"
    assert KEY not in str(resp.headers)
    assert str(aioclient_mock.mock_calls[-1][1]).startswith(f"{API}/books/58/cover")
