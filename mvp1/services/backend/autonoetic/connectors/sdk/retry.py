"""Bounded retries: exponential backoff with full jitter, honouring ``Retry-After``.

Policy (Spec §16.5; implementation plan, "Error classification"): base 1 s, cap 64 s, at most
five attempts, then dead-letter or manual retry. Only ``RetryableProviderError`` is retried.
``sleep`` and ``rand`` are injected so tests never wait and results are reproducible.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

from autonoetic_contracts.errors import RETRY_BASE_S, RETRY_CAP_S, RETRY_MAX_ATTEMPTS

from autonoetic.connectors.sdk.errors import RetriesExhaustedError, RetryableProviderError

# A provider asking for a very long wait is honoured up to this limit; beyond it the job is
# left for the next scheduled run instead of holding a worker.
MAX_RETRY_AFTER_S = 300.0


@dataclass(frozen=True)
class RetryPolicy:
    base_s: float = RETRY_BASE_S
    cap_s: float = RETRY_CAP_S
    max_attempts: int = RETRY_MAX_ATTEMPTS


def backoff_delay(attempt: int, policy: RetryPolicy, rand: Callable[[], float]) -> float:
    """Full-jitter delay before retry number ``attempt`` (1 = first retry)."""
    ceiling = min(policy.cap_s, policy.base_s * float(2 ** (attempt - 1)))
    return float(rand() * ceiling)


def parse_retry_after(value: str | None, now: datetime) -> float | None:
    """``Retry-After`` as seconds: either delta-seconds or an HTTP date."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - now).total_seconds())


def call_with_retries[T](
    fn: Callable[[], T],
    *,
    policy: RetryPolicy,
    sleep: Callable[[float], None],
    rand: Callable[[], float] = random.random,
) -> T:
    attempt = 1
    while True:
        try:
            return fn()
        except RetryableProviderError as exc:
            if attempt >= policy.max_attempts:
                raise RetriesExhaustedError(exc, attempt) from exc
            delay = backoff_delay(attempt, policy, rand)
            if exc.retry_after_s is not None:
                if exc.retry_after_s > MAX_RETRY_AFTER_S:
                    raise RetriesExhaustedError(exc, attempt) from exc
                delay = max(delay, exc.retry_after_s)
            sleep(delay)
            attempt += 1
