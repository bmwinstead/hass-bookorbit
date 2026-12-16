"""BookOrbit: audiobook library and series data for Home Assistant."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import BookOrbitClient
from .const import (
    CONF_API_KEY,
    CONF_URL,
    COVER_SIGN_EXPIRY,
    DOMAIN,
    SERVICE_GET_LIBRARY,
    SERVICE_GET_SERIES,
    SERVICE_GET_SMART_SCOPES,
)
from .coordinator import BookOrbitConfigEntry, BookOrbitCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SMART_SCOPE_SCHEMA = {vol.Optional("smart_scope"): cv.string}
GET_LIBRARY_SCHEMA = vol.Schema(
    {
        vol.Optional("series"): cv.string,
        vol.Optional("search"): cv.string,
        **SMART_SCOPE_SCHEMA,
    }
)


def _coordinator(hass: HomeAssistant) -> BookOrbitCoordinator:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("BookOrbit is not set up.")
    return entries[0].runtime_data


async def _rows(hass: HomeAssistant, call: ServiceCall) -> list[dict[str, Any]]:
    """The cached library, or the rows of the smart scope the call names."""
    coordinator = _coordinator(hass)
    if not (ref := call.data.get("smart_scope", "").strip()):
        return coordinator.data
    return await coordinator.async_scope_rows(
        await coordinator.async_resolve_scope(ref)
    )


def _matches_series(row: dict[str, Any], wanted: str) -> bool:
    wanted = wanted.strip().casefold()
    return any(
        str(s["id"]) == wanted or (s["name"] or "").casefold() == wanted
        for s in row["series"]
    )


def _matches_search(row: dict[str, Any], term: str) -> bool:
    term = term.strip().casefold()
    fields = [row["title"] or "", *row["authors"], *row["narrators"]]
    fields += [s["name"] or "" for s in row["series"]]
    return any(term in f.casefold() for f in fields)


def _with_signed_cover(hass: HomeAssistant, row: dict[str, Any]) -> dict[str, Any]:
    row = {**row}
    path = row.pop("cover_path")
    row["cover_url"] = async_sign_path(hass, path, COVER_SIGN_EXPIRY) if path else None
    return row


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and the cover view once."""

    async def get_library(call: ServiceCall) -> ServiceResponse:
        rows = await _rows(hass, call)
        if series := call.data.get("series"):
            rows = [r for r in rows if _matches_series(r, series)]
        if search := call.data.get("search"):
            rows = [r for r in rows if _matches_search(r, search)]
        return {"audiobooks": [_with_signed_cover(hass, r) for r in rows]}

    async def get_series(call: ServiceCall) -> ServiceResponse:
        series: dict[int, dict[str, Any]] = {}
        for row in await _rows(hass, call):
            for s in row["series"]:
                entry = series.setdefault(
                    s["id"],
                    {"id": s["id"], "name": s["name"], "book_count": 0, "cover": None},
                )
                entry["book_count"] += 1
                if entry["cover"] is None and row["cover_path"]:
                    entry["cover"] = row["cover_path"]
        result = []
        for entry in sorted(
            series.values(), key=lambda e: (e["name"] or "").casefold()
        ):
            cover = entry.pop("cover")
            entry["cover_url"] = (
                async_sign_path(hass, cover, COVER_SIGN_EXPIRY) if cover else None
            )
            result.append(entry)
        return {"series": result}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_LIBRARY,
        get_library,
        schema=GET_LIBRARY_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )

    async def get_smart_scopes(call: ServiceCall) -> ServiceResponse:
        return {"smart_scopes": await _coordinator(hass).async_smart_scopes(force=True)}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SERIES,
        get_series,
        schema=vol.Schema(SMART_SCOPE_SCHEMA),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SMART_SCOPES,
        get_smart_scopes,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.http.register_view(CoverView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BookOrbitConfigEntry) -> bool:
    """Set up one BookOrbit server."""
    client = BookOrbitClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
    )
    coordinator = BookOrbitCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BookOrbitConfigEntry) -> bool:
    """Unload a server. The services stay registered and fail with a clear error."""
    return True


class CoverView(HomeAssistantView):
    """Serve a cover. The API key stays on the server. HA login is required."""

    url = "/api/bookorbit/cover/{book_id:\\d+}"
    name = "api:bookorbit:cover"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, book_id: str) -> web.Response:
        try:
            coordinator = _coordinator(self.hass)
        except ServiceValidationError:
            return web.Response(status=404)
        cover = await coordinator.client.get_cover(int(book_id), request.query.get("v"))
        if cover is None:
            return web.Response(status=404)
        body, content_type = cover
        return web.Response(
            body=body,
            content_type=content_type,
            headers={"Cache-Control": "private, max-age=86400"},
        )
