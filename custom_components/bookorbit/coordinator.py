"""Fetch the audiobook list once and share it between services."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BookOrbitClient, BookOrbitError, InvalidAuth, NoAccess, NotFound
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
        # Smart scope data is fetched on demand and kept for one update interval.
        self._scope_rows: dict[int, tuple[float, list[dict[str, Any]]]] = {}
        self._scopes: tuple[float, list[dict[str, Any]]] | None = None

    async def _build_rows(self, scope_id: int | None) -> list[dict[str, Any]]:
        cards = await self.client.query_audiobooks(scope_id=scope_id)
        sem = asyncio.Semaphore(DETAIL_CONCURRENCY)

        async def detail(card: dict[str, Any]) -> dict[str, Any]:
            async with sem:
                return await self._row(card)

        return list(await asyncio.gather(*(detail(c) for c in cards)))

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            return await self._build_rows(None)
        except (InvalidAuth, NoAccess) as err:
            raise ConfigEntryAuthFailed from err
        except BookOrbitError as err:
            raise UpdateFailed(str(err)) from err

    @staticmethod
    def _fresh(stamp: float) -> bool:
        return time.monotonic() - stamp < UPDATE_INTERVAL.total_seconds()

    async def async_smart_scopes(self, force: bool = False) -> list[dict[str, Any]]:
        """Return `{"id", "name"}` for each scope. Cached unless `force`."""
        if not force and self._scopes and self._fresh(self._scopes[0]):
            return self._scopes[1]
        try:
            raw = await self.client.get_smart_scopes()
        except BookOrbitError as err:
            raise HomeAssistantError(f"BookOrbit request failed: {err}") from err
        scopes = [{"id": s["id"], "name": s["name"]} for s in raw]
        self._scopes = (time.monotonic(), scopes)
        return scopes

    async def async_resolve_scope(self, ref: str) -> int:
        """Turn a scope id or a case-insensitive scope name into an id."""
        ref = ref.strip()
        if ref.isdecimal():
            return int(ref)
        wanted = ref.casefold()
        # A scope made after the cache was filled is not in it, so refresh once.
        for force in (False, True):
            ids = [
                s["id"]
                for s in await self.async_smart_scopes(force)
                if (s["name"] or "").casefold() == wanted
            ]
            if len(ids) > 1:
                raise ServiceValidationError(
                    f"More than one smart scope is named '{ref}'. Use the id."
                )
            if ids:
                return ids[0]
        raise ServiceValidationError(f"Smart scope '{ref}' was not found.")

    async def async_scope_rows(self, scope_id: int) -> list[dict[str, Any]]:
        """Return the audiobook rows of one smart scope. Cached per scope."""
        cached = self._scope_rows.get(scope_id)
        if cached and self._fresh(cached[0]):
            return cached[1]
        try:
            rows = await self._build_rows(scope_id)
        except (NotFound, NoAccess) as err:
            raise ServiceValidationError(
                f"Smart scope {scope_id} was not found or is not readable."
            ) from err
        except BookOrbitError as err:
            raise HomeAssistantError(f"BookOrbit request failed: {err}") from err
        self._scope_rows[scope_id] = (time.monotonic(), rows)
        return rows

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
