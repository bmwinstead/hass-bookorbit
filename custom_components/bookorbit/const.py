"""Constants for the BookOrbit integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "bookorbit"

CONF_URL = "url"
CONF_API_KEY = "api_key"

API_PREFIX = "/api/v1"
# Same formats the Music Assistant BookOrbit provider treats as audiobooks.
AUDIO_FORMATS = ("flac", "m4a", "m4b", "mp3", "ogg", "opus")
PAGE_SIZE = 100
MAX_PAGES = 1000  # safety bound against a server that ignores paging
REQUEST_TIMEOUT = 30
DETAIL_CONCURRENCY = 8

UPDATE_INTERVAL = timedelta(minutes=15)

COVER_URL = "/api/bookorbit/cover/{book_id}"
COVER_SIGN_EXPIRY = timedelta(hours=1)

# The Music Assistant provider domain. MA resolves a domain as well as an instance id.
MA_PROVIDER_DOMAIN = "bookorbit"

SERVICE_GET_LIBRARY = "get_library"
SERVICE_GET_SERIES = "get_series"
SERVICE_GET_SMART_SCOPES = "get_smart_scopes"
