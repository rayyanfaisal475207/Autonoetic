"""Provider errors, classified with the shared ``ErrorClass`` (implementation plan, "Error
classification"). A read failure is never converted into a write, a broader permission or a
guessed result.
"""

from autonoetic_contracts.errors import ErrorClass


class ProviderError(Exception):
    error_class: ErrorClass = ErrorClass.VALIDATION

    def __init__(self, code: str, message: str = "", *, retry_after_s: float | None = None) -> None:
        super().__init__(message or code)
        self.code = code
        self.retry_after_s = retry_after_s


class RetryableProviderError(ProviderError):
    """Timeouts, 408/429/5xx and provider rate-limit reasons. Retried with backoff."""

    error_class = ErrorClass.RETRYABLE


class AuthProviderError(ProviderError):
    """401 after one refresh, or ``invalid_grant``. Never retried: the user must reconnect."""

    error_class = ErrorClass.AUTH


class PermissionProviderError(ProviderError):
    """403 that is not a rate limit, or revoked item access. Marks ``permission_lost``."""

    error_class = ErrorClass.PERMISSION


class NotFoundProviderError(ProviderError):
    """404: for a whole source (for example a deleted calendar) this is a permission loss."""

    error_class = ErrorClass.NOT_FOUND


class CursorInvalidError(ProviderError):
    """Calendar 410, Gmail history 404, People EXPIRED_SYNC_TOKEN: run a full resync."""

    error_class = ErrorClass.CURSOR_INVALID


class MalformedResponseError(ProviderError):
    """Unparseable or schema-violating provider data. Dead-lettered, not retried."""

    error_class = ErrorClass.VALIDATION


class RetriesExhaustedError(ProviderError):
    """A retryable failure that still failed after the maximum number of attempts."""

    error_class = ErrorClass.RETRYABLE

    def __init__(self, last: RetryableProviderError, attempts: int) -> None:
        super().__init__(last.code, f"gave up after {attempts} attempts: {last}")
        self.last = last
        self.attempts = attempts


class CollectionStoppedError(ProviderError):
    """Asked before a retry: the source may no longer be read (disconnected, excluded, being
    deleted, or consent withdrawn). Never retried, never dead-lettered: the user stopped it."""

    error_class = ErrorClass.PERMISSION
