"""Config flow for BookOrbit: URL and API key, with re-auth."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    BookOrbitClient,
    CannotConnect,
    InvalidAuth,
    InvalidUrl,
    NoAccess,
    normalize_url,
)
from .const import CONF_API_KEY, CONF_URL, DOMAIN


class BookOrbitConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the server URL and an API key. Check them against the server."""

    VERSION = 1

    async def _check(self, url: str, api_key: str) -> str | None:
        """Return an error key, or None when the key works."""
        try:
            client = BookOrbitClient(async_get_clientsession(self.hass), url, api_key)
            await client.get_me()
            # /auth/me works for any key. A listing proves the key may read books.
            await client.query_audiobooks(max_pages=1)
        except InvalidUrl:
            return "invalid_url"
        except InvalidAuth:
            return "invalid_auth"
        except NoAccess:
            return "no_access"
        except CannotConnect:
            return "cannot_connect"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                url = normalize_url(user_input[CONF_URL])
            except InvalidUrl:
                errors["base"] = "invalid_url"
            else:
                await self.async_set_unique_id(url.lower())
                self._abort_if_unique_id_configured()
                if error := await self._check(url, user_input[CONF_API_KEY]):
                    errors["base"] = error
                else:
                    return self.async_create_entry(
                        title="BookOrbit",
                        data={CONF_URL: url, CONF_API_KEY: user_input[CONF_API_KEY]},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_URL, default=(user_input or {}).get(CONF_URL, "")
                    ): str,
                    vol.Required(CONF_API_KEY): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            if error := await self._check(
                entry.data[CONF_URL], user_input[CONF_API_KEY]
            ):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            description_placeholders={CONF_URL: entry.data[CONF_URL]},
            errors=errors,
        )
