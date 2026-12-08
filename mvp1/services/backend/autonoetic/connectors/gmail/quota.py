"""Gmail quota: a token bucket of quota units per account (docs/connectors/gmail-checklist.md).

Google allows 6,000 units per minute per user. Each call spends its units (``policy``) from a
bucket that refills at the configured rate (provisional: 5,000 a minute, leaving room for the
polls), shared by every worker through Redis. An empty bucket makes the call wait; a wait
longer than the retry limit ends the run as ``delayed`` (``quota_wait``) instead of holding a
worker. A 429 or a 403 rate-limit answer from Google drains the bucket, so the next calls wait
for it to refill, on top of the ``Retry-After`` the retry policy honours.
"""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

import httpx

from autonoetic.api.rate_limits import RateLimitStore
from autonoetic.connectors.gmail.connector import RATE_LIMIT_REASONS
from autonoetic.connectors.sdk.errors import RetriesExhaustedError, RetryableProviderError
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S


def quota_key(account_id: UUID) -> str:
    return f"gmail-quota:{account_id}"


@dataclass
class GmailQuota:
    store: RateLimitStore
    key: str
    per_minute: int
    now: Callable[[], float]  # seconds
    sleep: Callable[[float], None]
    max_wait_s: float = MAX_RETRY_AFTER_S

    def spend(self, units: int) -> None:
        waited = 0.0
        while True:
            decision = self.store.take(
                self.key, self.per_minute, float(self.per_minute), self.now(), cost=units
            )
            if decision.allowed:
                return
            wait = float(decision.retry_after_s)
            if waited + wait > self.max_wait_s:
                raise RetriesExhaustedError(
                    RetryableProviderError("quota_wait", retry_after_s=wait), 1
                )
            self.sleep(wait)
            waited += wait

    def observe(self, response: httpx.Response, body: object) -> None:
        """Drain the bucket when Google says the account is over its limit."""
        if response.status_code == 429 or (response.status_code == 403 and _rate_limited(body)):
            self.store.drain(self.key, self.now())


def _rate_limited(body: object) -> bool:
    if not isinstance(body, dict):
        return False
    errors = (body.get("error") or {}).get("errors") or []
    return any(isinstance(e, dict) and e.get("reason") in RATE_LIMIT_REASONS for e in errors)
