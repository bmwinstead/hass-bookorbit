"""Fetch the audiobook list once and share it between services."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BookOrbitClient, BookOrbitError, InvalidAuth, NoAccess
from .const import DETAIL_CONCURRENCY, DOMAIN, UPDATE_INTERVAL
from .mapping import parse_book

_LOGGER = logging.getLogger(__name__)

type BookOrbitConfigEntry = ConfigEntry[BookOrbitCoordinator]


class BookOrbitCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Holds parsed `get_library` rows.

    Per-book calls are slow on a big library, so they are limited:
    - Duration comes from the manifest. It is fetched once per book and kept
      until the book's `updatedAt` changes.
    - Playback position is fetched only for books that have progress.
    """

    config_entry: BookOrbitConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BookOrbitConfigEntry, client: BookOrbitClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self._durations: dict[tuple[int, str | None], float | None] = {}

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            cards = await self.client.query_audiobooks()
            sem = asyncio.Semaphore(DETAIL_CONCURRENCY)

            async def detail(card: dict[str, Any]) -> dict[str, Any]:
                async with sem:
                    return await self._row(card)

            return list(await asyncio.gather(*(detail(c) for c in cards)))
        except (InvalidAuth, NoAccess) as err:
            raise ConfigEntryAuthFailed from err
        except BookOrbitError as err:
            raise UpdateFailed(str(err)) from err

    async def _row(self, card: dict[str, Any]) -> dict[str, Any]:
        key = (card["id"], card.get("updatedAt"))
        if key not in self._durations:
            try:
                manifest = await self.client.get_manifest(card["id"])
                self._durations[key] = manifest["totalDurationMs"] / 1000
            except (BookOrbitError, KeyError, TypeError):
                _LOGGER.debug("No duration for book %s", card["id"])
                return await self._with_playback(card, None)
        return await self._with_playback(card, self._durations[key])

    async def _with_playback(
        self, card: dict[str, Any], duration: float | None
    ) -> dict[str, Any]:
        playback = None
        if card.get("readingProgress"):
            try:
                playback = await self.client.get_playback_state(card["id"])
            except BookOrbitError:
                _LOGGER.debug("No playback state for book %s", card["id"])
        return parse_book(card, duration, playback)
