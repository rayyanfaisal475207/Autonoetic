"""Per-user and per-route rate limits (SRS SEC-08, MVP 1 Phase 4 MC1).

Token buckets: each (route class, subject) pair holds up to ``capacity`` requests and refills
at ``per_minute``. Signed-in requests are counted per user inside ``require_auth``; sign-in and
registration have no user yet and are counted per client IP. A request over its limit answers
429 ``rate_limited`` with ``Retry-After`` (whole seconds until one request is allowed again).

Uploads are counted per file: a batch upload of N files takes N tokens from the ``upload``
bucket (``take_more`` for the N - 1 beyond the request's own), so the bucket's burst is the
largest batch allowed in one window (REQ-4.3-01).

Buckets live in Redis so every API process shares them. A Lua script makes each
take-a-token atomic. Tests and single-process runs can use the in-memory store
(``AUTONOETIC_RATE_LIMIT_STORE=memory``; the default in the ``test`` environment).

If Redis is unreachable the request is allowed and a warning is logged: rate limiting
protects capacity, and an outage of the limiter should not take the product down with it.

The client IP is the socket peer unless ``forwarded_for_hops`` says how many trusted proxies
append to ``X-Forwarded-For`` in front of the API; the entry that many places from the right
is used. Next.js only sets the header when it is missing, so it must not be trusted on its own.
"""

import logging
import math
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

from autonoetic_contracts.errors import ErrorCode
from fastapi import Request

from autonoetic.api.errors import ProblemError
from autonoetic.config import Settings

if TYPE_CHECKING:
    from redis import Redis

log = logging.getLogger(__name__)

# Bump when DEFAULT_RATE_LIMITS changes, so evidence and dashboards can name the policy.
RATE_LIMIT_POLICY_VERSION = "2026-12-13.2"

AUTH, UPLOAD, CHAT, CONNECTOR_SYNC, FEEDBACK, WEBHOOK, IDENTITY, DEFAULT = (
    "auth",
    "upload",
    "chat",
    "connector_sync",
    "feedback",
    "webhook",
    "identity",
    "default",
)
AUTH_GOOGLE = "auth_google"  # Google Sign-In (AU1)
BRIEF = "brief"  # "Prepare me": one brief pipeline run, with model calls (MVP2 8)

# (method, route path template) -> route class. Everything else is "default".
ROUTE_CLASSES: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/auth/login"): AUTH,
    ("POST", "/api/v1/auth/register"): AUTH,
    # Google Sign-In (AU1): per client IP before sign-in, per user once signed in.
    ("POST", "/api/v1/auth/google/start"): AUTH_GOOGLE,
    ("POST", "/api/v1/auth/google"): AUTH_GOOGLE,
    ("POST", "/api/v1/auth/google/signup"): AUTH_GOOGLE,
    ("POST", "/api/v1/auth/google/link"): AUTH_GOOGLE,
    ("POST", "/api/v1/auth/google/link/start"): AUTH_GOOGLE,
    ("POST", "/api/v1/auth/google/identities/{identity_id}/unlink"): AUTH_GOOGLE,
    ("POST", "/api/v1/documents"): UPLOAD,
    ("POST", "/api/v1/documents/batch"): UPLOAD,
    ("POST", "/api/v1/documents/{item_id}/versions"): UPLOAD,
    ("POST", "/api/v1/chat/sessions/{chat_session_id}/messages"): CHAT,
    ("POST", "/api/v1/connections/{account_id}/sync"): CONNECTOR_SYNC,
    ("POST", "/api/v1/connections/drive/picker"): CONNECTOR_SYNC,  # picking starts syncs
    ("PUT", "/api/v1/connections/gmail/labels"): CONNECTOR_SYNC,  # selecting starts a sync
    ("POST", "/api/v1/feedback"): FEEDBACK,
    ("POST", "/api/v1/feedback/{feedback_id}/undo"): FEEDBACK,  # undo a rating (MVP2 10)
    # The user's answers on commitments and conflict cards (MVP2 7).
    ("POST", "/api/v1/commitments/{commitment_id}/confirm"): FEEDBACK,
    ("POST", "/api/v1/commitments/{commitment_id}/not-mine"): FEEDBACK,
    ("PATCH", "/api/v1/commitments/{commitment_id}"): FEEDBACK,
    ("PUT", "/api/v1/commitments/{commitment_id}/links"): FEEDBACK,
    ("DELETE", "/api/v1/commitments/{commitment_id}"): FEEDBACK,
    ("POST", "/api/v1/conflicts/{conflict_id}/resolve"): FEEDBACK,
    # Identity review answers, merges, unmerges and person deletion (MVP2 1).
    ("POST", "/api/v1/identity-review/{candidate_id}"): IDENTITY,
    ("POST", "/api/v1/entities/{entity_id}/merge"): IDENTITY,
    ("POST", "/api/v1/entities/{entity_id}/unmerge"): IDENTITY,
    ("DELETE", "/api/v1/entities/{entity_id}"): IDENTITY,
    # Meeting briefs (MVP2 8): generating runs the pipeline; feedback is the user's answer.
    ("POST", "/api/v1/briefs"): BRIEF,
    # The daily briefing on demand (MVP3 M3-18): no model call, but a full read of the day.
    ("POST", "/api/v1/briefing"): FEEDBACK,
    ("POST", "/api/v1/briefs/{brief_id}/feedback"): FEEDBACK,
    # Counted per channel (Calendar, Drive) or per client IP (Pub/Sub); never per user.
    ("POST", "/api/v1/webhooks/google"): WEBHOOK,
    ("POST", "/api/v1/webhooks/pubsub"): WEBHOOK,
    ("POST", "/api/v1/webhooks/github"): WEBHOOK,
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_s: int = 0


class RateLimitStore(Protocol):
    def take(
        self, key: str, capacity: int, per_minute: float, now: float, cost: int = 1
    ) -> Decision: ...

    def drain(self, key: str, now: float) -> None:
        """Empty the bucket: the provider said we are over its limit (Gmail quota, MVP2 5)."""
        ...


def _refill(
    tokens: float, updated: float, capacity: int, rate: float, now: float
) -> tuple[float, float]:
    if now > updated:
        return min(float(capacity), tokens + (now - updated) * rate), now
    return tokens, updated


class MemoryRateLimitStore:
    """One process only: tests and local runs without Redis."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(
        self, key: str, capacity: int, per_minute: float, now: float, cost: int = 1
    ) -> Decision:
        rate = per_minute / 60.0
        with self._lock:
            tokens, updated = self._buckets.get(key, (float(capacity), now))
            tokens, updated = _refill(tokens, updated, capacity, rate, now)
            if tokens >= cost:
                self._buckets[key] = (tokens - cost, updated)
                return Decision(True)
            self._buckets[key] = (tokens, updated)
            return Decision(False, max(1, math.ceil((cost - tokens) / rate)))

    def drain(self, key: str, now: float) -> None:
        with self._lock:
            self._buckets[key] = (0.0, now)


# KEYS[1] bucket; ARGV capacity, tokens per second, now (seconds), cost. Returns {allowed, wait}.
_TAKE_SCRIPT = """
local cap = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4] or "1")
local state = redis.call('HMGET', KEYS[1], 't', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil or ts == nil then
  tokens = cap
  ts = now
end
if now > ts then
  tokens = math.min(cap, tokens + (now - ts) * rate)
  ts = now
end
local allowed = 0
local wait = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  wait = (cost - tokens) / rate
end
redis.call('HSET', KEYS[1], 't', tostring(tokens), 'ts', tostring(ts))
redis.call('EXPIRE', KEYS[1], math.ceil(cap / rate) + 60)
return {allowed, tostring(wait)}
"""


class RedisRateLimitStore:
    def __init__(self, client: "Redis") -> None:
        self._client = client
        self._take = client.register_script(_TAKE_SCRIPT)

    @classmethod
    def from_url(cls, url: str) -> "RedisRateLimitStore":
        from redis import Redis

        return cls(Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5))

    def take(
        self, key: str, capacity: int, per_minute: float, now: float, cost: int = 1
    ) -> Decision:
        allowed, wait = self._take(keys=[key], args=[capacity, per_minute / 60.0, now, cost])
        if int(allowed) == 1:
            return Decision(True)
        return Decision(False, max(1, math.ceil(float(wait))))

    def drain(self, key: str, now: float) -> None:
        self._client.hset(key, mapping={"t": "0", "ts": str(now)})


def store_from(settings: Settings) -> RateLimitStore:
    if settings.rate_limit_backend == "memory":
        return MemoryRateLimitStore()
    return RedisRateLimitStore.from_url(settings.redis_url)


def client_ip(request: Request, settings: Settings) -> str:
    hops = settings.forwarded_for_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        chain = [p for p in chain if p]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


def route_class(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    return ROUTE_CLASSES.get((request.method.upper(), path), DEFAULT)


def _take(
    request: Request, subject: str, limit_class: str, cost: int, now: datetime
) -> Decision | None:
    settings: Settings = request.app.state.settings
    limit = settings.rate_limits.get(limit_class) or settings.rate_limits[DEFAULT]
    store: RateLimitStore = request.app.state.rate_limits()
    try:
        return store.take(
            f"rl:{limit_class}:{subject}", limit.capacity, limit.per_minute, now.timestamp(), cost
        )
    except Exception:  # noqa: BLE001 - the limiter failing must not fail the request
        log.warning("rate limiter unavailable; request allowed", exc_info=True)
        return None


def enforce_rate_limit(request: Request, subject: str, *, now: datetime) -> None:
    """Take one token for this request's route class; raise 429 when the bucket is empty."""
    decision = _take(request, subject, route_class(request), 1, now)
    if decision is not None and not decision.allowed:
        raise ProblemError(
            429,
            ErrorCode.RATE_LIMITED,
            "too many requests; try again shortly",
            retry_after_s=decision.retry_after_s,
        )


def take_more(
    request: Request, subject: str, *, limit_class: str, cost: int, now: datetime, detail: str
) -> None:
    """Take ``cost`` more tokens for a request that counts as several (a batch upload); 429
    with ``detail`` when the window does not hold them. Nothing is taken on refusal."""
    if cost <= 0:
        return
    decision = _take(request, subject, limit_class, cost, now)
    if decision is not None and not decision.allowed:
        raise ProblemError(
            429, ErrorCode.RATE_LIMITED, detail, retry_after_s=decision.retry_after_s
        )


def limit_by_ip(request: Request) -> None:
    """Dependency for routes without a signed-in user (sign-in, registration)."""
    settings: Settings = request.app.state.settings
    now = request.app.state.clock.now()
    enforce_rate_limit(request, f"ip:{client_ip(request, settings)}", now=now)
