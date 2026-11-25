"""Gateway errors. Callers can catch ``GatewayError`` for every refusal or failure."""


class GatewayError(Exception):
    """Base class for gateway refusals and failures."""


class UnknownRouteError(GatewayError):
    """No route with this name is configured."""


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
    """The provider failed, refused or returned something unusable."""


class StructuredOutputError(GatewayError):
    """The output still did not match the schema after the one repair attempt."""

    def __init__(self, message: str, *, raw_text: str, errors: str) -> None:
        super().__init__(message)
        self.raw_text = raw_text
        self.errors = errors
