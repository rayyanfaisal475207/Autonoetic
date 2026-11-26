# tools/mock-ext-backend

A deterministic, in-memory mock of the Autonoetic **`/ext/v1`** API (extension plan module M03). The browser extension is built and tested against it until the real backend exists (Part 2, B1–B7).

It imports the shared `autonoetic_contracts.ext` models, so it accepts and rejects exactly what `ext-contract 1.0.0` says. It replays all shared fixtures in `packages/contracts-py/fixtures/ext/` with the declared answers.

> **Never deploy it.** It auto-approves sign-in for a synthetic user and keeps everything in memory. The command line refuses to bind to anything but a loopback address.

## Run

From `mvp1/`:

```powershell
uv run --package mock-ext-backend python -m mock_ext_backend --port 8790
```

The extension's local build (`npm run build` in `apps/extension`) points at `http://127.0.0.1:8790` by default.

## What it implements

- **All `/ext/v1` endpoints**:
  - `oauth/authorize`, `oauth/token`, `oauth/revoke`;
  - `devices/register-check`, `compat`;
  - `events:batch`, `content`, `feedback`;
  - `scoring-context` (with ETag), `config`, `privacy-rules`;
  - `commands` and their acks;
  - `deletions`, `disconnect`, `status`;
  - `activity`, `memory`, `identity-reviews`.
- **PKCE sign-in.** Codes are single-use and bound to the redirect URL. Access tokens last 15 minutes and refresh tokens 30 days, rotating on every use; reusing an old refresh token revokes the whole family.
- **Privacy re-checks on the raw body:**
  - page text on a metadata event → 422 `privacy_violation` plus an audit entry;
  - content for a non-`full` privacy level → 422 `privacy_violation`;
  - text above 100 KB → 413.
- **Idempotency:**
  - `Idempotency-Key` is required on batches and content; the same key replays the same answer, and reusing a key with a different body gives 409;
  - a known `event_id` comes back as `duplicate`.
- **Deletion and disconnect:** deletions take effect at once and leave tombstones, so deleted content is refused (409 `tombstoned`). Disconnect blocks the device and makes older consent epochs stale.

## Test-only routes

| Route | Use |
|---|---|
| `GET /_/inspect` | Every `/ext/v1` request as it arrived (auth redacted), audit events, devices, token families, tombstones, acked commands, stored rules |
| `POST /_/reset` | Forget everything |
| `POST /_/state` | Set the state a test assumes: `device_status`, `consent_status`, `current_consent_epoch`, `accepted_metadata`, `tombstones`, `scoring_context`, `deletion_outcome` (the same keys as a fixture's `context`) |
| `POST /_/commands` | Queue a command: `{"type": "pause_collection"}` |
| `POST /_/scenario` | Queue faults: `{"endpoint": "events:batch", "fault": "rate_limited", "times": 2, "retry_after_s": 45}` |
| `POST /_/clock` | Move time forward: `{"advance_s": 901}` |

**Faults:** `unauthorized`, `device_revoked`, `consent_withdrawn`, `contract_unsupported`, `tombstoned`, `metadata_missing`, `payload_too_large`, `validation`, `rate_limited`, `server_error`, `unavailable`, `latency:<ms>`.

- **How to trigger them:** tests that call the mock directly can send the `X-Mock-Scenario` header instead of queueing.
- **Dropped connections:** simulate them by stopping the mock.

## Checks

From `mvp1/tools/mock-ext-backend`:

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy mock_ext_backend
```
