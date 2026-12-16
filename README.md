# BookOrbit for Home Assistant

This integration reads your audiobooks from a [BookOrbit](https://github.com/bookorbit/bookorbit) server.
It gives each book its series, its progress, a cover image, and an id that plays the book on a Music Assistant player.
Music Assistant plays the audio. This integration only supplies the data.
A dashboard card can use the data to browse by series and play on a HomePod.

## Requirements

- A BookOrbit server that Home Assistant can reach.
- The Music Assistant integration, with the BookOrbit provider set up in Music Assistant, on the same BookOrbit server.
- A Music Assistant player, for example a HomePod.

## Install

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/bmwinstead/hass-bookorbit` with the type **Integration**.
3. Download **BookOrbit** and restart Home Assistant.

## Create an API key

1. In BookOrbit, open **Settings > You > API keys**.
2. Create a key. Set **Access** to **Read**.
3. Limit **Libraries** to your audiobook library.
4. Give the key no permissions.
5. Copy the key. It starts with `bok_`. BookOrbit shows it one time.

## Add the integration

1. In Home Assistant, open **Settings > Devices & services > Add integration**.
2. Search for **BookOrbit**.
3. Enter the URL, for example `https://books.example.com`, and the API key.

The form shows an error if the URL is wrong, if the key is refused, or if the key cannot read books.
Home Assistant keeps the key in the config entry only.
If BookOrbit refuses the key later, Home Assistant asks you for a new key.

## Services

All services return a response. Call them with `return_response`, or use **Developer tools > Actions**.
The integration loads the library from BookOrbit every 15 minutes. Each call reads that copy.
It does not call BookOrbit again.
A call with a `smart_scope` loads that scope from BookOrbit one time, then keeps it for 15 minutes.

### `bookorbit.get_library`

All fields are optional.
`series` is a series name or a series id.
`search` finds text in the title, author, narrator, or series name.
`smart_scope` limits the library to one [smart scope](#smart-scopes). The other fields then filter inside the scope.

```yaml
action: bookorbit.get_library
data:
  series: The Expanse
response_variable: library
```

The response looks like this:

```yaml
audiobooks:
  - book_id: 58
    title: Leviathan Wakes
    authors: [James S. A. Corey]
    narrators: [Jefferson Mays]
    series:
      - id: 7
        name: The Expanse
        index: 1
    cover_url: /api/bookorbit/cover/58?v=abc&authSig=...
    duration_seconds: 74520.0
    progress:
      position_seconds: 900.0
      percent: 25.0
    ma_media_id: bookorbit://audiobook/58
```

- `progress` is `null` if you did not start the book.
- `position_seconds` is `null` if BookOrbit has no playback position for the book.
- `duration_seconds` is `null` if BookOrbit does not give a duration.

### `bookorbit.get_series`

```yaml
action: bookorbit.get_series
response_variable: series
```

The response lists each series that has audiobooks.
`book_count` is the number of audiobooks, not the number of ebooks.
The optional `smart_scope` field limits the result to the series that have a book in the scope.
Then `book_count` counts only the books in the scope.

```yaml
series:
  - id: 7
    name: The Expanse
    book_count: 9
    cover_url: /api/bookorbit/cover/58?v=abc&authSig=...
```

### `bookorbit.get_smart_scopes`

The service takes no fields. It returns the id and the name of each smart scope.
It always asks BookOrbit, so a new scope shows at once.

```yaml
smart_scopes:
  - id: 3
    name: Unread
```

## Smart scopes

A smart scope is a saved filter in BookOrbit.
Set `smart_scope` on `get_library` or `get_series` to get only the books of one scope.
Use the scope id, for example `3`, or the scope name, for example `Unread`.
The name is not case-sensitive.
A value that has only digits is always an id.
The service fails with an error if no scope has the id or the name, or if two scopes have the same name.
The audiobook filter still applies, so the result has only the audiobooks in the scope.
A scope that a read-only key cannot see is the same as an unknown scope.

A read-only API key can list smart scopes (`GET /smart-scopes`) and can read their books.
A key that is limited to some libraries gets only the books of those libraries.

## Play a book on a HomePod

Pass `ma_media_id` to `media_player.play_media`.
Use the Music Assistant player entity of the HomePod, not the Apple TV or AirPlay entity.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.living_room_homepod
data:
  media_content_type: audiobook
  media_content_id: bookorbit://audiobook/58
```

`bookorbit` is the domain of the Music Assistant BookOrbit provider.
`58` is the BookOrbit book id.
You do not need the Music Assistant library id or the provider instance id.

## Covers

`cover_url` is a path on your Home Assistant server.
Home Assistant fetches the image from BookOrbit with the API key, so the key never reaches the browser.
The path needs a Home Assistant login.
The returned URL has a signature that lasts one hour, so a browser `<img>` tag can load it.
Call the service again to get a new signature.

## Limits

- The first load calls BookOrbit once per book to get the duration.
  The integration keeps the duration until the book changes.
  A very large library can take a while to load the first time.
- The integration calls BookOrbit for the playback position only for books that have progress.
- If you add more than one BookOrbit server, the services use the first one.

## Development

```bash
uv venv && uv pip install -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```
