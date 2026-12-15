"""Config flow: URL and key checks, errors, and re-auth."""

from __future__ import annotations

import pytest
from aiohttp import ClientConnectionError
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bookorbit.const import CONF_API_KEY, CONF_URL, DOMAIN

from .conftest import API, BOOK_58, JSON, KEY, URL, mock_server


async def _start(hass: HomeAssistant, url: str, key: str = KEY):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: url, CONF_API_KEY: key}
    )


async def test_user_flow_creates_entry(hass: HomeAssistant, aioclient_mock) -> None:
    mock_server(aioclient_mock, [BOOK_58])
    result = await _start(hass, f"{URL}/")
    assert result["type"] is FlowResultType.CREATE_ENTRY, result.get("errors")
    assert result["data"] == {CONF_URL: URL, CONF_API_KEY: KEY}


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        (lambda m: m.get(f"{API}/auth/me", status=401), "invalid_auth"),
        (lambda m: m.get(f"{API}/auth/me", status=403), "no_access"),
        (lambda m: m.get(f"{API}/auth/me", status=404), "invalid_url"),
        (
            lambda m: m.get(
                f"{API}/auth/me", text="<html>", headers={"Content-Type": "text/html"}
            ),
            "invalid_url",
        ),
        (
            lambda m: m.get(f"{API}/auth/me", exc=ClientConnectionError),
            "cannot_connect",
        ),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, aioclient_mock, setup, error
) -> None:
    setup(aioclient_mock)
    result = await _start(hass, URL)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_key_without_book_access(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{API}/auth/me", json={"id": 1}, headers=JSON)
    aioclient_mock.post(f"{API}/books/query", status=403)
    result = await _start(hass, URL)
    assert result["errors"] == {"base": "no_access"}


async def test_bad_url_text(hass: HomeAssistant) -> None:
    result = await _start(hass, "not a url")
    assert result["errors"] == {"base": "invalid_url"}


async def test_reauth(hass: HomeAssistant, entry, aioclient_mock) -> None:
    mock_server(aioclient_mock, [BOOK_58])
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "bok_new"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "bok_new"
