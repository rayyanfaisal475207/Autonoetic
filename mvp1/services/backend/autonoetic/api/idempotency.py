"""Replay creating requests by ``Idempotency-Key`` for 24 hours (SRS SEC-09, MC1).

Creating and mutating routes declare ``dependencies=[IdempotentDep]``. When the request
carries an ``Idempotency-Key`` (the web client always sends one):

* the first request claims the key (a ``pending`` row) and runs; a 2xx response is stored,
  streamed responses (chat answers) included, once they finish; anything else releases the
  key, so a retry runs again (a failed request changes nothing);
* the same key with the same request within 24 hours gets the stored response again, with
  ``Idempotent-Replayed: true``, and the route does not run;
* the same key with a different request (another route, resource or body) is refused with
  422 ``idempotency_key_reused``; while the first request is still running, 409 ``conflict``.

Keys belong to a user (RLS) and are checked after sign-in, so another user's key means
nothing. A ``pending`` claim older than ten minutes was abandoned (a crashed process) and can
be taken over. Requests without the header run normally.
"""

import hashlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import Depends, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Engine, text
from starlette.datastructures import UploadFile

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction

IDEMPOTENCY_HEADER = "Idempotency-Key"
REPLAYED_HEADER = "Idempotent-Replayed"
KEY_TTL = timedelta(hours=24)
ABANDONED_AFTER = timedelta(minutes=10)
MAX_KEY_LENGTH = 200
MAX_STORED_BODY = 4 * 1024 * 1024  # larger responses are not stored; the key is released
STORED_HEADERS = ("content-type", "location", "etag", "cache-control")


@dataclass(frozen=True)
class Claim:
    user_id: UUID
    key: str


@dataclass(frozen=True)
class StoredResponse:
    status: int
    headers: dict[str, str]
    body: bytes


class ReplayError(Exception):
    """Raised by the dependency to answer with the stored response instead of running."""

    def __init__(self, stored: StoredResponse) -> None:
        super().__init__("idempotent replay")
        self.stored = stored


async def _request_hash(request: Request) -> str:
    digest = hashlib.sha256()
    digest.update(f"{request.method} {request.url.path}?{request.url.query}\n".encode())
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        # Hash the parsed parts, not the bytes: a retry gets a new multipart boundary.
        form = await request.form()
        for name, value in sorted(form.multi_items(), key=lambda item: item[0]):
            digest.update(name.encode() + b"\0")
            if isinstance(value, UploadFile):
                content = await value.read()
                await value.seek(0)
                digest.update(f"file:{value.filename}:{len(content)}\0".encode() + content)
            else:
                digest.update(b"field:" + value.encode())
            digest.update(b"\0")
    else:
        digest.update(content_type.split(";")[0].strip().encode() + b"\n")
        digest.update(await request.body())
    return digest.hexdigest()


async def _close_uploads(request: Request) -> None:
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        form = await request.form()  # the form already parsed for this request
        await form.close()


def _claim(
    engine: Engine, user_id: UUID, key: str, route: str, request_hash: str, now: datetime
) -> StoredResponse | str | None:
    """Claim the key. None: claimed, run the request. A StoredResponse: replay it.
    "mismatch" or "running": refuse."""
    with tenant_transaction(engine, user_id) as session:
        session.execute(
            text("DELETE FROM idempotency_keys WHERE user_id = :u AND expires_at <= :now"),
            {"u": user_id, "now": now},
        )
        inserted = session.execute(
            text(
                "INSERT INTO idempotency_keys "
                "(user_id, key, route, request_hash, state, created_at, expires_at) "
                "VALUES (:u, :k, :r, :h, 'pending', :now, :exp) "
                "ON CONFLICT (user_id, key) DO NOTHING RETURNING key"
            ),
            {
                "u": user_id,
                "k": key,
                "r": route,
                "h": request_hash,
                "now": now,
                "exp": now + KEY_TTL,
            },
        ).first()
        if inserted is not None:
            return None
        row = session.execute(
            text(
                "SELECT request_hash, state, response_status, response_headers, response_body, "
                "created_at FROM idempotency_keys WHERE user_id = :u AND key = :k FOR UPDATE"
            ),
            {"u": user_id, "k": key},
        ).one()
        if row.state == "pending":
            if row.created_at > now - ABANDONED_AFTER:
                return "running"
            # abandoned by a crashed process: this request takes the key over
            session.execute(
                text(
                    "UPDATE idempotency_keys SET route = :r, request_hash = :h, "
                    "created_at = :now, expires_at = :exp WHERE user_id = :u AND key = :k"
                ),
                {
                    "u": user_id,
                    "k": key,
                    "r": route,
                    "h": request_hash,
                    "now": now,
                    "exp": now + KEY_TTL,
                },
            )
            return None
        if row.request_hash != request_hash:
            return "mismatch"
        return StoredResponse(
            int(row.response_status), dict(row.response_headers or {}), bytes(row.response_body)
        )


def _complete(engine: Engine, claim: Claim, stored: StoredResponse) -> None:
    with tenant_transaction(engine, claim.user_id) as session:
        session.execute(
            text(
                "UPDATE idempotency_keys SET state = 'done', response_status = :s, "
                "response_headers = CAST(:h AS jsonb), response_body = :b "
                "WHERE user_id = :u AND key = :k AND state = 'pending'"
            ),
            {
                "u": claim.user_id,
                "k": claim.key,
                "s": stored.status,
                "h": json.dumps(stored.headers),
                "b": stored.body,
            },
        )


def _release(engine: Engine, claim: Claim) -> None:
    with tenant_transaction(engine, claim.user_id) as session:
        session.execute(
            text(
                "DELETE FROM idempotency_keys WHERE user_id = :u AND key = :k AND state = 'pending'"
            ),
            {"u": claim.user_id, "k": claim.key},
        )


async def require_idempotency(
    request: Request, ctx: AuthDep, engine: EngineDep, clock: ClockDep
) -> None:
    key = request.headers.get(IDEMPOTENCY_HEADER)
    if key is None:
        return
    if not 1 <= len(key) <= MAX_KEY_LENGTH:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "Idempotency-Key is 1 to 200 characters"
        )
    route = request.scope.get("route")
    route_name = f"{request.method} {getattr(route, 'path', request.url.path)}"
    outcome = await run_in_threadpool(
        _claim, engine, ctx.user_id, key, route_name, await _request_hash(request), clock.now()
    )
    if outcome is not None:
        # The route will not run, so nothing else closes an upload's temporary files.
        await _close_uploads(request)
    if isinstance(outcome, StoredResponse):
        raise ReplayError(outcome)
    if outcome == "mismatch":
        raise ProblemError(
            422,
            ErrorCode.IDEMPOTENCY_KEY_REUSED,
            "this Idempotency-Key was already used for a different request",
        )
    if outcome == "running":
        raise ProblemError(
            409, ErrorCode.CONFLICT, "the first request with this Idempotency-Key is still running"
        )
    request.state.idempotency_claim = Claim(ctx.user_id, key)


# For route decorators: ``@router.post(..., dependencies=[IdempotentDep])``.
IdempotentDep = Depends(require_idempotency)


def install_idempotency(app: FastAPI) -> None:
    @app.exception_handler(ReplayError)
    async def _replay(request: Request, exc: ReplayError) -> Response:
        headers = {**exc.stored.headers, REPLAYED_HEADER: "true"}
        return Response(exc.stored.body, status_code=exc.stored.status, headers=headers)

    @app.middleware("http")
    async def _store_outcome(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except BaseException:
            await _release_if_claimed(request)
            raise
        claim: Claim | None = getattr(request.state, "idempotency_claim", None)
        if claim is None:
            return response
        engine: Engine = request.app.state.engine()
        if not 200 <= response.status_code < 300:
            await run_in_threadpool(_release, engine, claim)
            return response
        return _recording(response, engine, claim)


async def _release_if_claimed(request: Request) -> None:
    claim: Claim | None = getattr(request.state, "idempotency_claim", None)
    if claim is not None:
        await run_in_threadpool(_release, request.app.state.engine(), claim)


def _recording(response: Response, engine: Engine, claim: Claim) -> Response:
    """Pass the body through unchanged and store it once it has been sent completely."""
    original: AsyncIterator[bytes] = response.body_iterator  # type: ignore[attr-defined]
    headers = {k: v for k, v in response.headers.items() if k.lower() in STORED_HEADERS}

    async def tee() -> AsyncIterator[bytes]:
        chunks: list[bytes] = []
        size = 0
        finished = False
        try:
            async for chunk in original:
                data = chunk if isinstance(chunk, bytes) else str(chunk).encode()
                size += len(data)
                if size <= MAX_STORED_BODY:
                    chunks.append(data)
                yield chunk
            finished = True
        finally:
            if finished and size <= MAX_STORED_BODY:
                stored = StoredResponse(response.status_code, headers, b"".join(chunks))
                await run_in_threadpool(_complete, engine, claim, stored)
            else:
                await run_in_threadpool(_release, engine, claim)

    response.body_iterator = tee()  # type: ignore[attr-defined]
    return response
