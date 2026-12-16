"""Smart scope filtering for the library and series services."""

from __future__ import annotations

import time

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.bookorbit.const import UPDATE_INTERVAL

from .conftest import API, BOOK_58, BOOK_59, BOOK_60, JSON, mock_server

SCOPES = [
    {"id": 5, "name": "Space Opera", "userId": 1, "bookCount": 1},
    {"id": 6, "name": "Empty", "userId": 1, "bookCount": 0},
    {"id": 9, "name": "Twin", "userId": 1, "bookCount": 0},
    {"id": 10, "name": "twin", "userId": 1, "bookCount": 0},
]
SCOPE_URL = f"{API}/smart-scopes/5/books/query"


def _books_body(books):
    return {"items": books, "total": len(books), "page": 0, "size": 100}


@pytest.fixture
async def setup(hass: HomeAssistant, entry, aioclient_mock):
    mock_server(aioclient_mock, [BOOK_58, BOOK_59, BOOK_60])
    aioclient_mock.get(f"{API}/smart-scopes", json=SCOPES, headers=JSON)
    aioclient_mock.post(SCOPE_URL, json=_books_body([BOOK_59]), headers=JSON)
    aioclient_mock.post(
        f"{API}/smart-scopes/6/books/query", json=_books_body([]), headers=JSON
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return aioclient_mock


async def _call(hass: HomeAssistant, service: str, **data):
    return await hass.services.async_call(
        "bookorbit", service, data, blocking=True, return_response=True
    )


def _scope_posts(mock) -> int:
    return sum(
        1 for m, u, *_ in mock.mock_calls if m == "POST" and "smart-scopes" in str(u)
    )


async def test_get_smart_scopes(hass: HomeAssistant, setup) -> None:
    result = await _call(hass, "get_smart_scopes")
    assert result == {
        "smart_scopes": [
            {"id": 5, "name": "Space Opera"},
            {"id": 6, "name": "Empty"},
            {"id": 9, "name": "Twin"},
            {"id": 10, "name": "twin"},
        ]
    }


async def test_library_without_scope_is_unchanged(hass: HomeAssistant, setup) -> None:
    result = await _call(hass, "get_library")
    assert [b["book_id"] for b in result["audiobooks"]] == [58, 59, 60]
    assert _scope_posts(setup) == 0


@pytest.mark.parametrize("ref", [5, "5", " 5 "])
async def test_library_scope_by_id(hass: HomeAssistant, setup, ref) -> None:
    result = await _call(hass, "get_library", smart_scope=ref)
    assert [b["book_id"] for b in result["audiobooks"]] == [59]


@pytest.mark.parametrize("ref", ["Space Opera", "space opera", "SPACE OPERA"])
async def test_library_scope_by_name(hass: HomeAssistant, setup, ref) -> None:
    result = await _call(hass, "get_library", smart_scope=ref)
    assert [b["book_id"] for b in result["audiobooks"]] == [59]


async def test_other_fields_filter_inside_scope(hass: HomeAssistant, setup) -> None:
    result = await _call(hass, "get_library", smart_scope=5, search="leviathan")
    assert result["audiobooks"] == []


async def test_empty_scope(hass: HomeAssistant, setup) -> None:
    assert await _call(hass, "get_library", smart_scope="Empty") == {"audiobooks": []}
    assert await _call(hass, "get_series", smart_scope="Empty") == {"series": []}


async def test_unknown_scope_name(hass: HomeAssistant, setup) -> None:
    with pytest.raises(ServiceValidationError, match="'Nope' was not found"):
        await _call(hass, "get_library", smart_scope="Nope")


async def test_unknown_scope_id(hass: HomeAssistant, setup) -> None:
    setup.post(f"{API}/smart-scopes/99/books/query", status=404)
    with pytest.raises(ServiceValidationError, match="Smart scope 99 was not found"):
        await _call(hass, "get_series", smart_scope=99)


async def test_duplicate_scope_name(hass: HomeAssistant, setup) -> None:
    with pytest.raises(ServiceValidationError, match="More than one"):
        await _call(hass, "get_library", smart_scope="TWIN")


async def test_scope_server_error_is_not_validation_error(
    hass: HomeAssistant, setup
) -> None:
    setup.post(f"{API}/smart-scopes/7/books/query", status=500)
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "get_library", smart_scope=7)
    assert not isinstance(err.value, ServiceValidationError)


async def test_series_filtered_and_counted_by_scope(hass: HomeAssistant, setup) -> None:
    everything = await _call(hass, "get_series")
    assert [(s["id"], s["book_count"]) for s in everything["series"]] == [(7, 2)]

    scoped = await _call(hass, "get_series", smart_scope="Space Opera")
    assert [(s["id"], s["book_count"]) for s in scoped["series"]] == [(7, 1)]

    setup.post(
        f"{API}/smart-scopes/8/books/query", json=_books_body([BOOK_60]), headers=JSON
    )
    assert await _call(hass, "get_series", smart_scope=8) == {"series": []}


async def test_scope_rows_are_cached(hass: HomeAssistant, setup) -> None:
    await _call(hass, "get_library", smart_scope="Space Opera")
    await _call(hass, "get_library", smart_scope=5)
    await _call(hass, "get_series", smart_scope="space opera")
    assert _scope_posts(setup) == 1
    scope_lists = [c for c in setup.mock_calls if str(c[1]).endswith("/smart-scopes")]
    assert len(scope_lists) == 1


async def test_scope_rows_refetch_after_interval(
    hass: HomeAssistant, setup, monkeypatch
) -> None:
    await _call(hass, "get_library", smart_scope=5)
    later = time.monotonic() + UPDATE_INTERVAL.total_seconds() + 1
    monkeypatch.setattr(time, "monotonic", lambda: later)
    await _call(hass, "get_library", smart_scope=5)
    assert _scope_posts(setup) == 2
