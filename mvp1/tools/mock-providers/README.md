# autonoetic-mock-providers

Stateful mock of the Google OAuth 2.0 and Calendar v3 endpoints the connectors use, with deterministic fault injection (Foundation 9). It drives:

- the connector SDK contract suite (`services/backend/tests/contract`);
- connector development before real OAuth credentials exist;
- the offline demo path (MVP1 11).

It does **not** implement push notifications. MVP 1 polls (adjustment A5).

## World fixture layout

The world generator (F4) renders this layout for every world. `fixtures/smoke/` is a small hand-written example.

```text
<world>/calendar/calendar_list.json          # Google calendarList response ({"items": [...]})
<world>/calendar/events/<calendar id>.json    # list of Google event resources for that calendar
```

Timeline changes (moved, cancelled or new events) are applied with `POST /_admin/changes` or `MockState.apply_change`. Event `etag` and `updated` come from a change sequence number, never the wall clock.

## Importing a world into a real Google account

For the Google Calendar staging proof (`docs/connectors/google-calendar-checklist.md`), a world's
calendars can be imported into a synthetic Google account:

```bash
uv run --package autonoetic-mock-providers python -m autonoetic_mock_providers.ics datasets/worlds/dev-01
```

It writes one `.ics` file per calendar and a `CHANGES.md` sheet to `.local/google-calendar/<world>/`
(git-ignored). Dates move forward by whole weeks so they sit around today (the 90-day window
would drop a world set early in 2026), and organizers and attendees are left out so the test
account owns every event. `CHANGES.md` lists the import targets and the world's timeline changes,
with the moved dates, to make by hand after the first sync.

## Fault injection

`POST /_admin/faults` with a list of `{kind, path, method, times, retry_after_s, delay_s}`. Faults are consumed in the order they were added.

| Kind | Response |
|---|---|
| `rate_limit_429` | 429 `rateLimitExceeded`, optional `Retry-After` |
| `rate_limit_403` | 403 `rateLimitExceeded` (Google's retryable 403) |
| `server_error` | 503 `backendError` |
| `unauthorized` | 401 |
| `forbidden` | 403 `forbidden` (permission loss) |
| `not_found` | 404 |
| `gone` | 410 `fullSyncRequired` |
| `timeout` | waits `delay_s`, then answers normally |
| `malformed_body` | 200 with a non-JSON body |
| `malformed_item` | an event without an `id` inside a valid page |
| `duplicate` | the first event of the page appears twice |
| `invalid_grant` | the token endpoint refuses the grant |

There are also admin endpoints for sync-token invalidation, access-token expiry, refresh-token revocation, calendar deletion, and the request log.

## Commands

Run the mock on port 8099 with the smoke world:

```powershell
uv run --package autonoetic-mock-providers autonoetic-mock-providers --port 8099
```

Run its tests (from `mvp1/tools/mock-providers`):

```powershell
uv run pytest
```
