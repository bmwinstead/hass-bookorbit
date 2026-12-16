"""Small async client for the BookOrbit REST API."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout
from yarl import URL

from .const import API_PREFIX, AUDIO_FORMATS, MAX_PAGES, PAGE_SIZE, REQUEST_TIMEOUT


class BookOrbitError(Exception):
    """Base error."""


class CannotConnect(BookOrbitError):
    """The server did not answer."""


class InvalidUrl(BookOrbitError):
    """The URL does not point to a BookOrbit server."""


class InvalidAuth(BookOrbitError):
    """The API key was refused (HTTP 401)."""


class NoAccess(BookOrbitError):
    """The API key is valid but may not read the library (HTTP 403)."""


class NotFound(BookOrbitError):
    """The route or item does not exist (HTTP 404)."""


def normalize_url(url: str) -> str:
    """Return the base URL without a trailing slash, or raise InvalidUrl."""
    parsed = URL(url.strip().rstrip("/"))
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise InvalidUrl(url)
    return str(parsed).rstrip("/")


def audiobook_query(page: int, size: int = PAGE_SIZE) -> dict[str, Any]:
    """Body for `POST /books/query`: every book that has an audio file."""
    return {
        "filter": {
            "type": "group",
            "join": "AND",
            "rules": [
                {
                    "type": "rule",
                    "field": "format",
                    "operator": "includesAny",
                    "value": list(AUDIO_FORMATS),
                }
            ],
        },
        "sort": [{"field": "title", "dir": "asc"}],
        "pagination": {"page": page, "size": size},
    }


class BookOrbitClient:
    """Talk to one BookOrbit server with one API key."""

    def __init__(self, session: ClientSession, url: str, api_key: str) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def _request(
        self, method: str, path: str, *, raw: bool = False, **kwargs: Any
    ) -> Any:
        try:
            async with self._session.request(
                method,
                f"{self.url}{API_PREFIX}{path}",
                headers=self._headers,
                timeout=ClientTimeout(total=REQUEST_TIMEOUT),
                **kwargs,
            ) as resp:
                resp.raise_for_status()
                if raw:
                    return await resp.read(), resp.content_type
                if "json" not in (resp.content_type or ""):
                    raise InvalidUrl(self.url)
                return await resp.json()
        except ClientResponseError as err:
            if err.status == 401:
                raise InvalidAuth from err
            if err.status == 403:
                raise NoAccess from err
            if err.status == 404:
                raise NotFound from err
            raise CannotConnect(str(err)) from err
        except (ClientError, TimeoutError) as err:
            raise CannotConnect(str(err)) from err

    async def get_me(self) -> dict[str, Any]:
        """Check the key. `GET /auth/me`."""
        try:
            return await self._request("GET", "/auth/me")
        except NotFound as err:
            raise InvalidUrl(self.url) from err

    async def get_smart_scopes(self) -> list[dict[str, Any]]:
        """`GET /smart-scopes`. A read-only key may call it."""
        payload = await self._request("GET", "/smart-scopes")
        if not isinstance(payload, list):
            raise InvalidUrl(self.url)
        return payload

    async def query_audiobooks(
        self, max_pages: int = MAX_PAGES, scope_id: int | None = None
    ) -> list[dict]:
        """Return every audiobook card, following the pages.

        With `scope_id`, only books in that smart scope. The server joins the
        scope filter and the audio filter with AND.
        """
        path = "/books/query"
        if scope_id is not None:
            path = f"/smart-scopes/{scope_id}/books/query"
        books: list[dict] = []
        for page in range(max_pages):
            payload = await self._request("POST", path, json=audiobook_query(page))
            items = payload.get("items") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                raise InvalidUrl(self.url)
            books.extend(items)
            if not items or len(books) >= int(payload.get("total") or 0):
                break
        return books

    async def get_manifest(self, book_id: int) -> dict[str, Any]:
        """`GET /audiobooks/:id/manifest`. It holds `totalDurationMs`."""
        return await self._request("GET", f"/audiobooks/{book_id}/manifest")

    async def get_playback_state(self, book_id: int) -> dict[str, Any] | None:
        """`GET /audiobooks/:id/playback-state`. None when never played."""
        try:
            return await self._request("GET", f"/audiobooks/{book_id}/playback-state")
        except NotFound:
            return None

    async def get_cover(
        self, book_id: int, version: str | None
    ) -> tuple[bytes, str] | None:
        """Return cover bytes and content type, or None when the book has none."""
        params = {"medium": "audio"}
        if version:
            params["t"] = version
        try:
            return await self._request(
                "GET", f"/books/{book_id}/cover", raw=True, params=params
            )
        except NotFound:
            return None
