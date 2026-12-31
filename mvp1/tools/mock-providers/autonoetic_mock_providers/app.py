"""Mock Google OAuth 2.0 and Calendar v3 (the subset the connectors use).

Endpoints:

* ``GET  /o/oauth2/v2/auth``: auto-consent; redirects with ``code`` and ``state``.
* ``POST /token``: ``authorization_code`` (PKCE S256 checked) and ``refresh_token`` grants.
* ``POST /revoke``.
* ``GET  /calendar/v3/users/me/calendarList``.
* ``GET  /calendar/v3/calendars/{calendarId}/events``: full sync (page tokens, ``showDeleted``) and
  incremental sync (``syncToken``; 410 when invalidated).
* ``POST /calendar/v3/calendars/{calendarId}/events/watch`` and ``POST /calendar/v3/channels/stop``.
* ``/gmail/v1/users/me/*``: see :mod:`autonoetic_mock_providers.gmail`.
* ``/drive/v3/*``: see :mod:`autonoetic_mock_providers.drive`.
* ``/tasks/v1/*``: see :mod:`autonoetic_mock_providers.tasks`.
* ``/v1/people/me/connections``: see :mod:`autonoetic_mock_providers.people`.
* ``/github/api/*`` and ``/github/web/*``: the GitHub App, see
  :mod:`autonoetic_mock_providers.github` (errors in GitHub's own shape).
* Gmail and Drive writes for the world generator's seeding tool: see
  :mod:`autonoetic_mock_providers.writes`.
* ``GET  /picker``: the Picker stub, see :mod:`autonoetic_mock_providers.picker`.
* ``GET  /oauth2/v3/certs``: the JWKS that verifies the mock's push tokens and ID tokens.
* ``/.well-known/openid-configuration``, ``/oidc/*``: the Google Sign-In identity provider,
  see :mod:`autonoetic_mock_providers.oidc`.
* ``/_admin/*``: reset, faults, timeline changes, clock, token expiry, request log (tests only).

Errors use Google's JSON shape: ``{"error": {"code", "message", "errors": [{"reason"}]}}``.
"""

import asyncio
import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from autonoetic_mock_providers.drive import add_drive_routes
from autonoetic_mock_providers.github import add_github_routes, github_delivery
from autonoetic_mock_providers.github import fault_response as github_fault_response
from autonoetic_mock_providers.gmail import add_gmail_routes
from autonoetic_mock_providers.oidc import add_oidc_routes
from autonoetic_mock_providers.people import add_people_routes
from autonoetic_mock_providers.picker import add_picker_routes
from autonoetic_mock_providers.push import (
    channel_delivery,
    channel_expired,
    gmail_delivery,
    granted_expiration,
)
from autonoetic_mock_providers.state import Fault, MockState
from autonoetic_mock_providers.tasks import add_tasks_routes
from autonoetic_mock_providers.writes import add_write_routes

CALENDAR_CHANNEL_TTL = timedelta(days=7)
TRANSPORT_FAULTS = frozenset(
    {
        "rate_limit_429",
        "rate_limit_403",
        "server_error",
        "unauthorized",
        "forbidden",
        "not_found",
        "gone",
        "timeout",
        "malformed_body",
    }
)
CONTENT_FAULTS = frozenset({"malformed_item", "duplicate"})


def google_error(
    code: int, reason: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = {
        "error": {
            "code": code,
            "message": message,
            "errors": [{"reason": reason, "message": message}],
        }
    }
    return JSONResponse(body, status_code=code, headers=headers)


def _fault_response(fault: Fault) -> Response | None:
    if fault.kind == "rate_limit_429":
        headers = (
            {"Retry-After": str(fault.retry_after_s)} if fault.retry_after_s is not None else None
        )
        return google_error(429, "rateLimitExceeded", "Rate Limit Exceeded", headers)
    if fault.kind == "rate_limit_403":
        return google_error(403, "rateLimitExceeded", "Rate Limit Exceeded")
    if fault.kind == "server_error":
        return google_error(503, "backendError", "Backend Error")
    if fault.kind == "unauthorized":
        return google_error(401, "authError", "Invalid Credentials")
    if fault.kind == "forbidden":
        return google_error(403, "forbidden", "Forbidden")
    if fault.kind == "not_found":
        return google_error(404, "notFound", "Not Found")
    if fault.kind == "gone":
        return google_error(410, "fullSyncRequired", "Sync token is no longer valid")
    if fault.kind == "malformed_body":
        return PlainTextResponse("<html>not json</html>", status_code=200)
    return None  # timeout: delay, then continue normally


def _ended_before(event: dict[str, Any], time_min: str) -> bool:
    """One-off events that ended before ``timeMin`` (series are kept, as Google does)."""
    if event.get("recurrence"):
        return False
    end = event.get("end") or {}
    bound = datetime.fromisoformat(time_min.replace("Z", "+00:00"))
    if "dateTime" in end:
        moment = datetime.fromisoformat(end["dateTime"].replace("Z", "+00:00"))
        if moment.tzinfo is None:  # local time in the event's zone; UTC is close enough here
            moment = moment.replace(tzinfo=UTC)
        return moment <= bound
    if "date" in end:
        return datetime.fromisoformat(end["date"]).replace(tzinfo=UTC) <= bound
    return False


def create_app(state: MockState) -> FastAPI:
    app = FastAPI(title="Autonoetic mock Google providers")
    app.state.mock = state

    @app.middleware("http")
    async def faults_and_log(request: Request, call_next: Any) -> Response:
        path = request.url.path
        if not path.startswith("/_admin"):
            state.requests.append((request.method, path))
            state.query_log.append((request.method, path, request.url.query))
            fault = state.take_fault(request.method, path, TRANSPORT_FAULTS)
            if fault is not None:
                if fault.delay_s:
                    await asyncio.sleep(fault.delay_s)
                response = (
                    github_fault_response(fault.kind, fault.retry_after_s, state.now)
                    if path.startswith("/github/")
                    else _fault_response(fault)
                )
                if response is not None:
                    return response
        result: Response = await call_next(request)
        return result

    # --- OAuth ----------------------------------------------------------------------------

    @app.get("/o/oauth2/v2/auth")
    def authorize(request: Request) -> Response:
        q = request.query_params
        if q.get("client_id") != state.oauth.client_id or q.get("response_type") != "code":
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
            return JSONResponse(
                {"error": "invalid_request", "error_description": "PKCE S256 required"},
                status_code=400,
            )
        code = secrets.token_urlsafe(16)
        state.codes[code] = {
            "challenge": q["code_challenge"],
            "redirect_uri": q.get("redirect_uri"),
            "scope": q.get("scope", ""),
            "include_granted": q.get("include_granted_scopes") == "true",
        }
        query = urlencode({"code": code, "state": q.get("state", "")})
        return RedirectResponse(f"{q.get('redirect_uri')}?{query}", status_code=302)

    @app.post("/token")
    def token(
        grant_type: str = Form(),
        client_id: str = Form(),
        client_secret: str | None = Form(None),
        code: str | None = Form(None),
        redirect_uri: str | None = Form(None),
        code_verifier: str | None = Form(None),
        refresh_token: str | None = Form(None),
    ) -> JSONResponse:
        if client_id != state.oauth.client_id or client_secret != state.oauth.client_secret:
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        if state.take_fault("POST", "/token", frozenset({"invalid_grant"})) is not None:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if grant_type == "authorization_code":
            issued = state.codes.pop(code or "", None)  # codes are single use
            if issued is None or issued["redirect_uri"] != redirect_uri or not code_verifier:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
            if base64.urlsafe_b64encode(digest).decode().rstrip("=") != issued["challenge"]:
                return JSONResponse(
                    {"error": "invalid_grant", "error_description": "PKCE mismatch"},
                    status_code=400,
                )
            return JSONResponse(
                state.issue_tokens(issued["scope"], include_granted=issued["include_granted"])
            )
        if grant_type == "refresh_token":
            refreshed = state.refresh(refresh_token or "")
            if refreshed is None:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return JSONResponse(refreshed)
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    @app.post("/revoke")
    def revoke(token: str = Form()) -> Response:
        state.refresh_tokens.discard(token)
        state.access_tokens.pop(token, None)
        return Response(status_code=200)

    # --- Calendar -------------------------------------------------------------------------

    def _authorized(request: Request) -> bool:
        header = request.headers.get("authorization", "")
        return header.startswith("Bearer ") and state.token_valid(header[7:])

    @app.get("/calendar/v3/users/me/calendarList")
    def calendar_list(
        request: Request, maxResults: int = 250, pageToken: str | None = None
    ) -> Response:
        if not _authorized(request):
            return google_error(401, "authError", "Invalid Credentials")
        visible = [c for c in state.calendars if c["id"] not in state.deleted_calendars]
        offset = int(pageToken or 0)
        page = visible[offset : offset + maxResults]
        body: dict[str, Any] = {"kind": "calendar#calendarList", "items": page}
        if offset + maxResults < len(visible):
            body["nextPageToken"] = str(offset + maxResults)
        return JSONResponse(body)

    @app.get("/calendar/v3/calendars/{calendar_id}/events")
    def events(
        request: Request,
        calendar_id: str,
        maxResults: int = 250,
        pageToken: str | None = None,
        syncToken: str | None = None,
        showDeleted: bool = False,
        timeMin: str | None = None,
    ) -> Response:
        if not _authorized(request):
            return google_error(401, "authError", "Invalid Credentials")
        if calendar_id in state.deleted_calendars or calendar_id not in state.events:
            return google_error(404, "notFound", "Not Found")
        if syncToken and timeMin:  # Google: timeMin can't be combined with a sync token
            return google_error(400, "invalid", "timeMin is not allowed with syncToken")
        # Page tokens carry the listing mode so pages of one listing stay consistent.
        if pageToken:
            mode, offset_s, since_s, snapshot_s = pageToken.split(":")
            offset, since, snapshot = int(offset_s), int(since_s), int(snapshot_s)
        elif syncToken:
            parts = syncToken.split(":")
            valid = (
                len(parts) == 4
                and parts[0] == "st"
                and parts[1] == calendar_id
                and parts[3] == str(state.sync_epoch)
            )
            if not valid:
                return google_error(410, "fullSyncRequired", "Sync token is no longer valid")
            since = int(parts[2])
            mode, offset, snapshot = "inc", 0, state.seq
        else:
            mode, offset, since, snapshot = (
                ("full-deleted" if showDeleted else "full"),
                0,
                0,
                state.seq,
            )
        calendar_events = state.events[calendar_id]
        ids = sorted(calendar_events)
        if mode == "inc":
            ids = [i for i in ids if since < state.change_seq[(calendar_id, i)] <= snapshot]
        elif mode == "full":
            ids = [i for i in ids if calendar_events[i].get("status") != "cancelled"]
        if mode != "inc" and timeMin:
            ids = [i for i in ids if not _ended_before(calendar_events[i], timeMin)]
        page_ids = ids[offset : offset + maxResults]
        items: list[dict[str, Any]] = [calendar_events[i] for i in page_ids]
        if items and state.take_fault("GET", request.url.path, frozenset({"duplicate"})):
            items = [items[0], *items]
        if state.take_fault("GET", request.url.path, frozenset({"malformed_item"})):
            items = [{"kind": "calendar#event", "status": "confirmed", "summary": "no id"}, *items]
        body: dict[str, Any] = {"kind": "calendar#events", "items": items}
        if offset + maxResults < len(ids):
            body["nextPageToken"] = f"{mode}:{offset + maxResults}:{since}:{snapshot}"
        else:
            body["nextSyncToken"] = f"st:{calendar_id}:{snapshot}:{state.sync_epoch}"
        return JSONResponse(body)

    @app.post("/calendar/v3/calendars/{calendar_id}/events/watch")
    async def events_watch(request: Request, calendar_id: str) -> Response:
        """A push channel for one calendar's events (MVP2 11)."""
        if not _authorized(request):
            return google_error(401, "authError", "Invalid Credentials")
        if calendar_id in state.deleted_calendars or calendar_id not in state.events:
            return google_error(404, "notFound", "Not Found")
        spec = await request.json()
        if spec.get("type") != "web_hook" or not spec.get("id") or not spec.get("address"):
            return google_error(400, "invalid", "A web_hook channel needs id and address")
        if spec["id"] in state.calendar_channels:
            return google_error(400, "channelIdNotUnique", "Channel id not unique")
        expiration = granted_expiration(state.now, spec.get("expiration"), CALENDAR_CHANNEL_TTL)
        channel = {
            "kind": "api#channel",
            "id": spec["id"],
            "resourceId": hashlib.sha256(f"cal:{calendar_id}".encode()).hexdigest()[:24],
            "resourceUri": (
                f"https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events?alt=json"
            ),
            "token": spec.get("token", ""),
            "expiration": str(int(expiration.timestamp() * 1000)),
        }
        state.calendar_channels[spec["id"]] = {**channel, "address": spec["address"]}
        return JSONResponse(channel)

    @app.post("/calendar/v3/channels/stop")
    async def calendar_channels_stop(request: Request) -> Response:
        if not _authorized(request):
            return google_error(401, "authError", "Invalid Credentials")
        spec = await request.json()
        channel = state.calendar_channels.get(spec.get("id", ""))
        if channel is None or channel["resourceId"] != spec.get("resourceId"):
            return google_error(404, "notFound", "Channel not found")
        del state.calendar_channels[spec["id"]]
        return Response(status_code=204)

    # --- Gmail ----------------------------------------------------------------------------

    def _granted_scopes(request: Request) -> str | None:
        header = request.headers.get("authorization", "")
        return state.granted_scopes(header[7:]) if header.startswith("Bearer ") else None

    add_gmail_routes(app, lambda: state.gmail, _granted_scopes, lambda: state.now, google_error)

    # --- Drive ----------------------------------------------------------------------------

    add_drive_routes(
        app,
        lambda: state.drive,
        _granted_scopes,
        lambda: state.now,
        state.take_fault,
        google_error,
    )

    add_picker_routes(app, lambda: state.drive)

    # --- Tasks ----------------------------------------------------------------------------

    add_tasks_routes(app, lambda: state.tasks, _granted_scopes, state.take_fault, google_error)

    # --- Contacts (People API) ------------------------------------------------------------

    add_people_routes(app, lambda: state.people, _granted_scopes, state.take_fault)

    # --- GitHub App -----------------------------------------------------------------------

    add_github_routes(app, lambda: state.github, state.take_fault)

    # Writes only the seeding tool uses (A27); the product reads only.
    add_write_routes(app, lambda: state.gmail, lambda: state.drive, _granted_scopes, google_error)

    # --- keys and push ----------------------------------------------------------------------

    @app.get("/oauth2/v3/certs")
    def certs() -> dict[str, Any]:
        return state.signer().jwks()

    add_oidc_routes(app, state.oidc, state.signer, lambda: state.now)

    # --- admin (tests only) -----------------------------------------------------------------

    @app.post("/_admin/reset")
    def admin_reset() -> dict[str, str]:
        state.reset()
        return {"status": "reset"}

    @app.post("/_admin/faults")
    async def admin_faults(request: Request) -> dict[str, int]:
        for spec in await request.json():
            state.faults.append(Fault(**spec))
        return {"faults": len(state.faults)}

    @app.post("/_admin/changes")
    async def admin_changes(request: Request) -> dict[str, int]:
        for change in await request.json():
            if "gmail" in change:
                state.gmail.apply_change(change["gmail"])
            elif "drive" in change:
                state.drive.apply_change(change["drive"])
            elif "tasks" in change:
                state.tasks.apply_change(change["tasks"])
            elif "contacts" in change:
                state.people.apply_change(change["contacts"])
            elif "github" in change:
                state.github.apply_change(change["github"])
            else:
                state.apply_change(change["calendar_id"], change["event"])
        return {
            "seq": state.seq,
            "gmail_history_id": state.gmail.history_id,
            "drive_seq": state.drive.seq,
        }

    @app.post("/_admin/tasks/invalidate-cursors")
    def admin_tasks_invalidate() -> dict[str, str | None]:
        """Refuse every ``updatedMin`` before now (see :mod:`autonoetic_mock_providers.tasks`)."""
        state.tasks.invalidate_cursors()
        floor = state.tasks.cursor_floor
        return {"cursor_floor": floor.isoformat() if floor else None}

    @app.post("/_admin/people/invalidate-sync-tokens")
    def admin_people_invalidate() -> dict[str, int]:
        """Expire every People sync token issued so far (``EXPIRED_SYNC_TOKEN`` from now)."""
        state.people.invalidate_sync_tokens()
        return {"epoch": state.people.epoch}

    @app.post("/_admin/github/changes")
    async def admin_github_changes(request: Request) -> Response:
        """Apply GitHub changes and deliver the webhook GitHub sends for each to ``url``,
        signed with the App's webhook secret. Options: ``drop`` (no delivery: a lost one),
        ``replay`` (each delivery twice, same delivery ID) and ``forged`` (a wrong
        signature). Without ``url`` the changes are applied and nothing is sent."""
        spec = await request.json()
        statuses: list[list[int]] = []
        for change in spec["changes"]:
            state.github.apply_change(change)
            event = state.github.webhook_for(change)
            if event is None or not spec.get("url") or spec.get("drop"):
                statuses.append([])
                continue
            headers, body = github_delivery(
                state.github.webhook_secret, event[0], event[1], forged=bool(spec.get("forged"))
            )
            times = 2 if spec.get("replay") else 1
            statuses.append(await _send(spec["url"], headers, body, times))
        return JSONResponse({"statuses": statuses})

    @app.post("/_admin/github/app")
    async def admin_github_app(request: Request) -> Response:
        """Configure the mock App as its owner does on GitHub: ``setup_url`` (where the install
        flow returns). Answers the App's ID, slug, OAuth client, webhook secret and private key
        PEM, the values the backend is configured with."""
        spec = await request.json() if (await request.body()) else {}
        if isinstance(spec.get("setup_url"), str):
            state.github.setup_url = spec["setup_url"]
        gh = state.github
        return JSONResponse(
            {
                "app_id": gh.app_id,
                "app_slug": gh.app_slug,
                "client_id": gh.client_id,
                "client_secret": gh.client_secret,
                "webhook_secret": gh.webhook_secret,
                "private_key": gh.private_key_pem(),
                "setup_url": gh.setup_url,
            }
        )

    @app.post("/_admin/tasks/cursor-status")
    async def admin_tasks_cursor_status(request: Request) -> Response:
        """How a refused ``updatedMin`` fails: ``{"status": 400}`` (default) or ``410``."""
        try:
            state.tasks.set_cursor_status(int((await request.json())["status"]))
        except (KeyError, TypeError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"cursor_status": state.tasks.cursor_status})

    @app.post("/_admin/drive/pick")
    async def admin_drive_pick(request: Request) -> dict[str, list[str]]:
        """Grant files to the app as the Picker does under ``drive.file``."""
        state.drive.pick(list((await request.json())["file_ids"]))
        return {"picked": sorted(state.drive.picked)}

    @app.post("/_admin/drive/unshared-status")
    async def admin_drive_unshared_status(request: Request) -> Response:
        """How a fetch of an unshared file fails: ``{"status": 404}`` (default) or ``403``."""
        try:
            state.drive.set_unshared_status(int((await request.json())["status"]))
        except (KeyError, TypeError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"unshared_status": state.drive.unshared_status})

    @app.post("/_admin/clock")
    async def admin_clock(request: Request) -> dict[str, str]:
        """Set the mock's clock (token expiry, ``newer_than``, watch expiration)."""
        state.now = datetime.fromisoformat((await request.json())["now"])
        return {"now": state.now.isoformat()}

    @app.post("/_admin/invalidate-gmail-history")
    def admin_invalidate_gmail_history() -> dict[str, int]:
        state.gmail.invalidate_history()
        return {"history_floor": state.gmail.history_floor}

    @app.post("/_admin/invalidate-sync-tokens")
    def admin_invalidate() -> dict[str, int]:
        state.invalidate_sync_tokens()
        return {"epoch": state.sync_epoch}

    @app.post("/_admin/expire-access-tokens")
    def admin_expire() -> dict[str, str]:
        state.expire_access_tokens()
        return {"status": "expired"}

    @app.post("/_admin/revoke-refresh-tokens")
    def admin_revoke_refresh() -> dict[str, str]:
        state.revoke_refresh_tokens()
        return {"status": "revoked"}

    @app.post("/_admin/delete-calendar/{calendar_id}")
    def admin_delete_calendar(calendar_id: str) -> dict[str, str]:
        state.deleted_calendars.add(calendar_id)
        return {"status": "deleted"}

    @app.post("/_admin/push/gmail")
    async def admin_push_gmail(request: Request) -> Response:
        """Send a Pub/Sub push for the watched mailbox to ``url``. Options: ``forged``,
        ``expired``, ``wrong_audience``, ``replay`` (the same messageId twice)."""
        spec = await request.json()
        watch = state.gmail.watch
        if watch is None or watch["expiration"] <= state.now:
            return JSONResponse({"error": "no Gmail watch is active"}, status_code=409)
        state.push_count += 1
        delivery = gmail_delivery(
            state.signer(),
            url=spec["url"],
            audience=spec["audience"],
            email_address=state.gmail.address,
            history_id=state.gmail.history_id,
            message_id=str(1000 + state.push_count),
            now=state.now,
            forged=bool(spec.get("forged")),
            expired=bool(spec.get("expired")),
            wrong_audience=bool(spec.get("wrong_audience")),
        )
        times = 2 if spec.get("replay") else 1
        return JSONResponse(
            {"statuses": await _send(delivery.url, delivery.headers, delivery.body, times)}
        )

    async def _send(url: str, headers: dict[str, str], body: bytes, times: int) -> list[int]:
        """Deliver off the event loop: the receiver may call back into the mock while it
        handles the push (the Pub/Sub verifier fetches ``/oauth2/v3/certs``)."""
        return [await asyncio.to_thread(state.push_post, url, headers, body) for _ in range(times)]

    async def _push_channel(channels: dict[str, dict[str, Any]], spec: dict[str, Any]) -> Response:
        channel = channels.get(spec["channel_id"])
        if channel is None:
            return JSONResponse({"error": "no such channel"}, status_code=404)
        if channel_expired(channel, state.now):
            return JSONResponse({"error": "the channel has expired"}, status_code=409)
        state.push_count += 1
        delivery = channel_delivery(
            channel,
            message_number=state.push_count,
            resource_state=spec.get("resource_state", "change"),
            wrong_token=bool(spec.get("wrong_token")),
        )
        times = 2 if spec.get("replay") else 1
        return JSONResponse(
            {"statuses": await _send(delivery.url, delivery.headers, delivery.body, times)}
        )

    @app.post("/_admin/push/drive")
    async def admin_push_drive(request: Request) -> Response:
        """Notify a Drive watch channel. Options: ``resource_state`` (default ``change``),
        ``wrong_token``, ``replay``. 409 once the channel has expired."""
        return await _push_channel(state.drive.channels, await request.json())

    @app.post("/_admin/push/calendar")
    async def admin_push_calendar(request: Request) -> Response:
        """Notify a Calendar watch channel; the same options as ``/_admin/push/drive``
        (Calendar's states are ``sync``, ``exists`` and ``not_exists``)."""
        return await _push_channel(state.calendar_channels, await request.json())

    @app.get("/_admin/requests")
    def admin_requests() -> list[list[str]]:
        return [list(r) for r in state.query_log]

    return app
