# autonoetic-mock-providers

Stateful mock of the Google OAuth 2.0, Calendar v3, Gmail v1, Drive v3, Tasks v1 and People v1 (Contacts) endpoints the connectors use, of the Google Sign-In OpenID Connect identity provider (AU1), and of a read-only GitHub App (REST v3 and webhooks), with deterministic fault injection (Foundation 9; Gmail and Drive added in F11 for MVP 2, Tasks in MVP3 M3-02, People in MVP3 M3-03, GitHub in MVP3 M3-04). It drives:

- the connector SDK contract suite (`services/backend/tests/contract`);
- connector development before real OAuth credentials exist;
- the offline demo path (MVP1 11).

MVP 1 polls (adjustment A5). For MVP2 11 it also opens watch channels (Calendar `events.watch`, Drive `changes.watch`, Gmail `users.watch`) and sends push deliveries on request (see [Push deliveries](#push-deliveries)).

## World fixture layout

The world generator (F4) renders this layout for every world. `fixtures/smoke/` is a small hand-written example.

```text
<world>/calendar/calendar_list.json          # Google calendarList response ({"items": [...]})
<world>/calendar/events/<calendar id>.json    # list of Google event resources for that calendar
<world>/gmail/profile.json                    # {"emailAddress": ...} (optional)
<world>/gmail/labels.json                     # Gmail users.labels.list response ({"labels": [...]})
<world>/gmail/messages/<message id>.json      # Gmail message resources (format=full)
<world>/drive/files/<file id>.json            # Drive v3 file resources (picked and unpicked)
<world>/drive/content/<file id>/v<n>.<ext>    # content per version: an export (txt, csv, ...) or the binary
<world>/tasks/tasklists.json                  # Tasks tasklists.list response ({"items": [...]})
<world>/tasks/tasks/<list id>.json            # the list's task resources ({"items": [...]})
<world>/tasks/changes.jsonl                   # later changes, each with the task's whole `resource` (M3-19)
<world>/tasks/selection.json                  # the lists the user selects (tests only; the mock ignores it)
<world>/contacts/connections.json             # People connections.list response ({"connections": [...]})
<world>/contacts/changes.jsonl                # later changes, each with the person's whole `resource` (M3-19)
<world>/github/installation.json              # the GitHub App installation (id, account, read-only permissions)
<world>/github/repositories.json              # the repositories it covers ({"repositories": [...]})
<world>/github/repos/<owner>/<repo>/*.json    # issues.json, pulls.json, commits.json, releases.json
<world>/github/changes.jsonl                  # later changes, each with the record's whole `resource`
<world>/github/selection.json                 # the repositories the user chooses (tests only; the mock ignores it)
```

The `gmail/`, `drive/`, `tasks/`, `contacts/` and `github/` folders are optional: a world without them has an empty mailbox, Drive, task lists, contacts or GitHub installation. Fixture files keep LF line endings on every machine (`.gitattributes`), because the mock Drive derives `md5Checksum` and `size` from their bytes.

Timeline changes (moved, cancelled or new events) are applied with `POST /_admin/changes` or `MockState.apply_change`. Event `etag` and `updated` come from a change sequence number, never the wall clock.

## Gmail

`/gmail/v1/users/me`: `profile`, `labels`, `messages` (list and get), `history`, `watch` and `stop` (details in `autonoetic_mock_providers/gmail.py`).

- **Scopes are checked.** A token without a Gmail read scope gets 403 `insufficientPermissions`, so a connector that forgets incremental consent fails here as it would at Google.
- **Labels:** `messages.list?labelIds=…` returns only messages that carry every listed label. The request log (`MockState.query_log`, or `GET /_admin/requests`) records each query string, so tests can assert that an unselected label was never asked for.
- **Attachments:** a part with `body.attachmentId` is served without its `data` (as Gmail does); `GET /messages/{id}/attachments/{attachmentId}` returns `{attachmentId, size, data}`. A fixture or timeline message keeps the attachment's base64url `data` in that part's body.
- **Search:** `q` supports `newer_than:Nd`, `after:` and `before:` only; any other term is refused with 400, so the connector can't rely on one by accident. The mock's clock is `MockState.now` (`POST /_admin/clock`).
- **History:** `historyId` comes from a counter. Timeline steps go to `GmailState.apply_change` or `POST /_admin/changes` as `{"gmail": {"op": …}}`: `add` (`message`), `label_add` and `label_remove` (`message_id`, `label_ids`), `delete` (`message_id`) and `invalidate_history`. After `invalidate_history` (or `POST /_admin/invalidate-gmail-history`), an older `startHistoryId` gets 404, which the connector answers with a full resync.

## Write endpoints (seeding tool only)

The world generator's seeding tool (F12, A27) loads a world into a synthetic Google account, and is tested here. The mock serves the writes it calls (`autonoetic_mock_providers/writes.py`); the product never calls them:

- Gmail: `POST labels`, `POST messages/import` (threads an imported message by its `References` and `In-Reply-To`), `POST messages/{id}/modify` and `POST messages/{id}/trash`. They need `gmail.insert`, `gmail.labels` or `gmail.modify`; a read-only token gets 403.
- Drive: `GET /drive/v3/about`, `POST /upload/drive/v3/files?uploadType=multipart` (a text or CSV upload with a Docs or Sheets `mimeType` is converted, as Drive does), `PATCH /upload/drive/v3/files/{id}?uploadType=media` (a new version), `PATCH /drive/v3/files/{id}` (`name`, `trashed`) and `DELETE`. A file the app creates is visible to it under `drive.file`; under `drive.file` any other file is 404.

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

## Drive

`/drive/v3`: `files.get` (and `alt=media`), `files.export`, `changes.getStartPageToken`, `changes.list`, `changes.watch` and `channels.stop` (details in `autonoetic_mock_providers/drive.py`).

- **The `drive.file` boundary.** With `drive.file`, only picked files exist for the app: any other file answers 404 and its changes are never listed. `POST /_admin/drive/pick` (or `DriveState.pick`) grants files as the Picker does. `drive.readonly` sees every file; a token with no Drive scope gets 403 `insufficientPermissions`.
- **Exports and downloads.** A Google Docs Editors file is exported (`text/plain`, `text/csv`, ...) from its `content` files and refuses `alt=media` (403 `fileNotDownloadable`); a binary file downloads and refuses export (403 `fileNotExportable`). A file resource with `"mock": {"export_too_large": true}` (removed before serving), or the `export_too_large` fault, answers 403 `exportSizeLimitExceeded`.
- **Changes.** Like Drive, `changes.list` reports only the latest change to each file since the token, with the file's current state. Timeline steps go to `DriveState.apply_change` or `POST /_admin/changes` as `{"drive": {"op": …}}`: `edit` (`version`), `rename`, `trash`, `restore`, `unshare` (reported `removed`; a fetch answers 404 `notFound` by default, or 403 `insufficientFilePermissions` after `POST /_admin/drive/unshared-status` with `{"status": 403}` or `DriveState.set_unshared_status(403)`: Google documents 404, and the staging proof records which it really sends), `reshare` and `delete` (404, reported `removed`).

## Picker stub

`GET /picker?origin=<web app origin>` lists the account's Drive files; `POST /picker/select` grants the chosen ones (as the real Picker does under `drive.file`) and posts the Picker's callback object, `{"action": "picked", "docs": [{"id", "name", "mimeType"}]}` or `{"action": "cancel"}`, to `window.opener` at that origin only. The same object is embedded as `<script type="application/json" id="picker-result">` for tests. Only `http(s)` origins without a path are accepted.

## Push deliveries

For webhook tests (MVP2 11), the mock sends pushes the way Google does. `state.push_post` sends them over HTTP, off the mock's event loop (the receiver may call back into the mock, as the Pub/Sub verifier does for `/oauth2/v3/certs`); tests can replace it to capture them or to post to an in-process app.

- **Gmail (Pub/Sub):** `POST /_admin/push/gmail` with `{"url", "audience"}` sends the Pub/Sub envelope for the active watch (409 without one), with an RS256 OIDC token signed by the key published at `GET /oauth2/v3/certs`. Options: `forged` (signed by an unpublished key), `expired`, `wrong_audience`, `replay` (the same `messageId` twice).
- **Drive and Calendar channels:** `POST /_admin/push/drive` or `POST /_admin/push/calendar` with `{"channel_id"}` sends the `X-Goog-Channel-*` / `X-Goog-Resource-*` notification to the channel's address. Options: `resource_state` (Drive `sync`, `change`, ...; Calendar `sync`, `exists`, `not_exists`), `wrong_token`, `replay`. A channel lives until the `expiration` its watch asked for (milliseconds since the epoch), at most 7 days on the mock's clock (`MockState.now`); after it the admin push answers 409 and nothing is sent, as Google goes quiet. `channels.stop` (`POST /calendar/v3/channels/stop`, `POST /drive/v3/channels/stop`) needs the channel's `id` and `resourceId`, and answers 404 for a channel it doesn't have.
- **No delivery on its own.** The mock never pushes by itself after a change: a test decides which pushes arrive, so it can drop one and check that polling and reconciliation still catch the change.

## Google Sign-In (OIDC identity provider)

Google Sign-In (AU1, REQ-4.1-15, ADR 008) uses its **own OAuth client** (`mock-signin-client-id` / `mock-signin-client-secret`), never the connector client, and only the `openid email profile` scopes. Details in `autonoetic_mock_providers/oidc.py`.

- `GET /.well-known/openid-configuration`: discovery. `issuer` and `authorization_endpoint` use the issuer the browser reaches (`--issuer`, default: the request's own address); `token_endpoint` and `jwks_uri` use the address the discovery request came in on, so a container can reach the mock by service name.
- `GET /oidc/authorize`: auto-consent for the configured user, back to `redirect_uri` with `code` and `state`. Refused: another client, a `response_type` other than `code`, no PKCE S256, no `nonce`, a scope without `openid` or beyond `openid email profile` (a connector scope here is a bug).
- `POST /oidc/token`: the code (single use; redirect URI and PKCE verifier checked) for an RS256 ID token signed by the key at `GET /oauth2/v3/certs`, and an access token that the mock's Calendar, Drive and Gmail refuse. No refresh token is issued.
- **Bad tokens on request:** `POST /_admin/oidc/next-token` with `{"mode": ...}` makes the next ID token `forged` (unpublished key), `expired`, `wrong_audience`, `wrong_issuer`, `unverified_email`, `wrong_nonce`, `missing_nonce` or `alg_none`. `POST /_admin/oidc/deny-next` makes the next authorization answer `error=access_denied`.
- `POST /_admin/oidc/user` sets who signs in (`sub`, `email`, `email_verified`, `name`); `GET /_admin/oidc/authorizations` lists every authorization request's parameters, so tests can assert the scopes asked for.

ID tokens use the mock's clock (`POST /_admin/clock`), so set it near the backend's clock or every token looks expired.

## Google Tasks

`/tasks/v1`: `tasklists.list` (`GET /users/@me/lists`) and `tasks.list` (`GET /lists/{list}/tasks`), read-only (details in `autonoetic_mock_providers/tasks.py`).

- **Scopes are checked.** A token without `tasks.readonly` or `tasks` gets 403 `insufficientPermissions`. An unknown or deleted list answers 404 `notFound`.
- **Filters as Google applies them.** `showCompleted` (default true), `showHidden` (default false; a completed task cleared in Google's apps is hidden), `showDeleted` (default false), `updatedMin` (inclusive here; Google doesn't say), `maxResults` (default 20, at most 100) and `pageToken`.
- **Changes.** `TasksState.apply_change` or `POST /_admin/changes` with `{"tasks": {...}}`: a world row (with `resource`, served as it is), or `op` `put` (`list_id`, `task`), `patch` (`list_id`, `task_id`, `fields`; a field set to `null` is removed), `delete` (`deleted: true`), `purge` (gone without a trace, as after Google's retention), `delete_list` and `invalidate_cursors`. A change the mock stamps gets `updated` from the mock clock, always after the task's previous `updated`, and an etag from its content.
- **Refused cursors.** After `invalidate_cursors` (or `POST /_admin/tasks/invalidate-cursors`), an `updatedMin` older than the mock clock at that moment is refused with 400 `invalid` by default, or 410 after `POST /_admin/tasks/cursor-status` with `{"status": 410}` (`TasksState.set_cursor_status`). Google documents neither; the staging proof records which it sends.

## Google Contacts (People API)

`GET /v1/people/me/connections` (`people.connections.list`), read-only (details in `autonoetic_mock_providers/people.py`).

- **Scopes are checked.** A token without `contacts.readonly` or `contacts` gets 403 `PERMISSION_DENIED` (`ACCESS_TOKEN_SCOPE_INSUFFICIENT`). Errors use the People API's `google.rpc.Status` shape (`status`, `details`).
- **`personFields` is required, and only those fields are served** (plus `resourceName`, `etag`, `metadata`). The smoke contacts carry phone numbers, addresses, birthdays, notes, photos, relations and URLs, so a reader that asks for more than it may keep is visible in the response and in `query_log`.
- **Paging and sync tokens.** `pageSize` (1 to 1000, default 100), `pageToken`, `requestSyncToken` (the last page carries `nextSyncToken`) and `syncToken` (only contacts changed since; a deleted one as `{resourceName, etag, metadata: {deleted: true}}`; a full listing leaves deleted contacts out).
- **Expired sync tokens.** A token older than 7 days, or issued before `PeopleState.invalidate_sync_tokens` (`POST /_admin/people/invalidate-sync-tokens`), answers 400 `FAILED_PRECONDITION` with reason `EXPIRED_SYNC_TOKEN`, as Google does.
- **Changes.** `PeopleState.apply_change` or `POST /_admin/changes` with `{"contacts": {...}}`: a world row (with `resource`, served as it is), or `op` `put` (`person`), `patch` (`resource_name`, `fields`; a field set to `null` is removed), `delete` and `invalidate_sync_tokens`. A stamped change gets a new `etag` and `updateTime` from the mock clock.

## GitHub App

Two hosts, as at GitHub: the API under `/github/api` (`https://api.github.com`) and the web under `/github/web` (`https://github.com`). Details are in `autonoetic_mock_providers/github.py`.

- **App authentication.** `POST /app/installations/{id}/access_tokens` takes the App's RS256 JWT (`iss` = the App ID, at most 10 minutes, checked on the mock clock) and returns an installation token valid one hour. Its `permissions` may narrow the token; asking for more than was granted is 422. A suspended installation is 403, an uninstalled one 404. The App's private key is generated per run: `GitHubState.private_key_pem()`, or `POST /_admin/github/app` (which also sets `setup_url`) returns it with the App ID, slug, client ID and secrets.
- **Install flow.** `GET /github/web/apps/{slug}/installations/new?state=` installs at once and redirects to `setup_url` with `installation_id`, `setup_action=install`, an OAuth `code` and the `state`; `POST /github/web/login/oauth/access_token` exchanges the code, and `GET /user/installations` lists the user's installations.
- **Reading.** `GET /installation/repositories`; `GET /repos/{owner}/{repo}` and its `/issues` (pull requests included, as GitHub does), `/pulls`, `/commits` and `/releases`, with `state`, `since`, `sort`, `direction`, `per_page` (default 30, at most 100), `page` and `Link` pagination. A repository the installation doesn't cover is 404. Draft releases are hidden.
- **Faults.** On `/github/` paths, `rate_limit_403` is GitHub's primary rate limit (403, `x-ratelimit-remaining: 0`) and `rate_limit_429` the secondary one; `with_code` adds a commit's `files` (with `patch`) and `stats`, and a pull request's `diff`, to the next listing, so a reader that keeps them is caught.
- **Changes and webhooks.** `GitHubState.apply_change` takes a world row (`container`, `kind` — `issue`, `pull`, `commit` or `release` —, `item_id`, `resource`) or an `op`: `remove_repository`, `add_repository`, `delete_item`, `suspend`, `unsuspend`, `uninstall`. `webhook_for(change)` gives the event GitHub would send, and `github_delivery(secret, event, payload, forged=, unsigned=)` signs it with `X-Hub-Signature-256`. `POST /_admin/github/changes` applies changes and delivers their webhooks to a URL, drops them (a lost delivery) or sends them twice (a duplicate).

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
| `malformed_item` | an event (or task) without an `id`, or a person without a `resourceName`, inside a valid page |
| `with_code` | GitHub listings only: code fields added (see [GitHub App](#github-app)) |
| `duplicate` | the first event (or task, or person) of the page appears twice |
| `invalid_grant` | the token endpoint refuses the grant |
| `export_too_large` | Drive `files.export`: 403 `exportSizeLimitExceeded` |

There are also admin endpoints for sync-token invalidation, access-token expiry, refresh-token revocation, calendar deletion, and the request log.

## SMTP relay

`autonoetic_mock_providers.smtp.MockSmtpRelay` stands in for the operator's SMTP relay (SRS 3.3) in tests of the email digest (MVP3 M3-14; TC-4.16-05). It listens on a free `127.0.0.1` port for the length of a `with` block, speaks the subset `smtplib` uses (EHLO, AUTH PLAIN and LOGIN, MAIL, RCPT, DATA, RSET, NOOP, QUIT, no TLS) and keeps every message in `captured` (envelope sender, envelope recipients, the parsed message and the login used). Nothing is relayed onwards. `fail_next()` answers the next `MAIL FROM` with `451`. It is a library, not part of the HTTP mock.

## Commands

Run the mock on port 8099 with the smoke world:

```powershell
uv run --package autonoetic-mock-providers autonoetic-mock-providers --port 8099
```

Run its tests (from `mvp1/tools/mock-providers`):

```powershell
uv run pytest
```
