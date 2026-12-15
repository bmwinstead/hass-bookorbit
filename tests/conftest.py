"""Shared fixtures and a fake BookOrbit server."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bookorbit.const import CONF_API_KEY, CONF_URL, DOMAIN

URL = "https://books.example.com"
API = f"{URL}/api/v1"
KEY = "bok_test_key"

BOOK_58 = {
    "id": 58,
    "title": "Leviathan Wakes",
    "authors": ["James S. A. Corey"],
    "narrators": ["Jefferson Mays"],
    "seriesId": 7,
    "seriesName": "The Expanse",
    "seriesIndex": 1,
    "seriesMemberships": [
        {
            "seriesId": 7,
            "seriesName": "The Expanse",
            "seriesIndex": 1,
            "displayOrder": 0,
        }
    ],
    "hasCover": True,
    "coverVersion": "abc",
    "updatedAt": "2026-01-01T00:00:00Z",
    "readingProgress": 25.0,
}
BOOK_59 = {
    "id": 59,
    "title": "Caliban's War",
    "authors": ["James S. A. Corey"],
    "narrators": [],
    "seriesMemberships": [
        {
            "seriesId": 7,
            "seriesName": "The Expanse",
            "seriesIndex": 2,
            "displayOrder": 0,
        }
    ],
    "hasCover": False,
    "coverVersion": None,
    "updatedAt": "2026-01-02T00:00:00Z",
    "readingProgress": None,
}
BOOK_60 = {
    "id": 60,
    "title": "Standalone",
    "authors": ["Someone"],
    "narrators": [],
    "seriesMemberships": [],
    "hasCover": False,
    "readingProgress": None,
}


JSON = {"Content-Type": "application/json"}


def mock_server(mock: AiohttpClientMocker, books: list[dict[str, Any]]) -> None:
    """Register the BookOrbit routes the integration calls."""
    mock.get(
        f"{API}/auth/me",
        json={"id": 1, "authenticationMethod": "api_key"},
        headers=JSON,
    )
    mock.post(
        f"{API}/books/query",
        json={"items": books, "total": len(books), "page": 0, "size": 100},
        headers=JSON,
    )
    for book in books:
        mock.get(
            f"{API}/audiobooks/{book['id']}/manifest",
            json={"totalDurationMs": 3_600_000},
            headers=JSON,
        )
    mock.get(
        f"{API}/audiobooks/58/playback-state",
        json={"positionMs": 900_000, "percentage": 25.0},
        headers=JSON,
    )
    mock.get(
        f"{API}/books/58/cover",
        content=b"JPEGDATA",
        headers={"Content-Type": "image/jpeg"},
    )


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations, socket_enabled):
    return


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_URL: URL, CONF_API_KEY: KEY}, unique_id=URL
    )
    entry.add_to_hass(hass)
    return entry
