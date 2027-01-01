"""Gateway errors. Callers can catch ``GatewayError`` for every refusal or failure."""

from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from autonoetic.llm_gateway.types import ChainStep

TRANSIENT_STATUSES = frozenset({408, 429})  # and every 5xx


def transient(exc: BaseException) -> bool:
    """Whether a client error is recoverable: a timeout, a lost connection, or HTTP 408, 429
    or 5xx. An invalid request (other 4xx) or an unusable reply is not."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code in TRANSIENT_STATUSES or code >= 500
    if isinstance(exc, httpx.TransportError):  # timeouts, refused or dropped connections
        return True
    status = getattr(exc, "status_code", None)  # the Anthropic SDK's APIStatusError
    if isinstance(status, int):
        return status in TRANSIENT_STATUSES or status >= 500
    name = type(exc).__name__  # the Anthropic SDK's APIConnectionError and APITimeoutError
    return name in {"APIConnectionError", "APITimeoutError"}


class GatewayError(Exception):
    """Base class for gateway refusals and failures."""


class UnknownRouteError(GatewayError):
    """No route with this name is configured."""


class TemplateRefusedError(GatewayError):
    """A caller offered a template on a route that states facts (REQ-4.22-06): it abstains
    instead (``autonoetic/model_templates.py``)."""


class PolicyBlockedError(GatewayError):
    """The data-class policy or the hosted opt-in refused the call. It was audited."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class BudgetExceededError(GatewayError):
    """The call could push hosted spending past the spend cap, so it was not sent."""


class UnsupportedOperationError(GatewayError):
    """The adapter cannot do this (for example, a hosted model with no embedding API)."""


class ProviderError(GatewayError):
    """The provider failed, refused or returned something unusable.

    ``retryable`` marks a recoverable failure (a timeout, a lost connection, HTTP 408, 429 or
    5xx): the gateway retries it once (REQ-4.22-04). Anything else, such as an invalid request,
    is never retried as transient (REQ-4.22-05)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class ModelUnavailableError(ProviderError):
    """Every step of the route's fallback chain failed and no template was given: the caller
    abstains (REQ-4.22-06). ``steps`` records what was tried, as codes only."""

    def __init__(self, message: str, *, steps: tuple["ChainStep", ...]) -> None:
        super().__init__(message)
        self.steps = steps


class StructuredOutputError(GatewayError):
    """The output still did not match the schema after the one repair attempt."""

    def __init__(self, message: str, *, raw_text: str, errors: str) -> None:
        super().__init__(message)
        self.raw_text = raw_text
        self.errors = errors
