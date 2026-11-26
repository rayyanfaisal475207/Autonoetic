"""API error envelope (RFC 9457 ``application/problem+json``) and the shared error classification.

The classification is used by the API, the connectors and the extension
(implementation plan, "Error classification").
"""

from enum import StrEnum
from http import HTTPStatus
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

PROBLEM_CONTENT_TYPE = "application/problem+json"
PROBLEM_TYPE_PREFIX = "urn:autonoetic:problem:"


class ErrorClass(StrEnum):
    RETRYABLE = "retryable"
    AUTH = "auth"
    PERMISSION = "permission"
    NOT_FOUND = "not_found"
    CURSOR_INVALID = "cursor_invalid"
    VALIDATION = "validation"
    CONFLICT = "conflict"


class ErrorCode(StrEnum):
    """Stable machine-readable codes. Add codes freely; never rename or reuse one."""

    VALIDATION_FAILED = "validation_failed"
    UNAUTHENTICATED = "unauthenticated"
    NOT_FOUND = "not_found"
    IDEMPOTENCY_KEY_REQUIRED = "idempotency_key_required"
    PRECONDITION_FAILED = "precondition_failed"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    OCR_NOT_ENABLED = "ocr_not_enabled"
    DUPLICATE_UPLOAD = "duplicate_upload"
    PREVIOUSLY_DELETED = "previously_deleted"
    RATE_LIMITED = "rate_limited"
    REAUTH_REQUIRED = "reauth_required"
    PERMISSION_LOST = "permission_lost"
    REAL_DATA_BLOCKED = "real_data_blocked"
    SERVICE_UNAVAILABLE = "service_unavailable"
    INTERNAL_ERROR = "internal_error"
    # Browser extension (ext-contract 1.0.0). /ext/v1 routes must raise these with
    # ProblemError(403, ...) so the status is kept; a plain HTTPException(403) is reported as 404.
    DEVICE_REVOKED = "device_revoked"
    CONSENT_WITHDRAWN = "consent_withdrawn"
    CONTRACT_UNSUPPORTED = "contract_unsupported"
    METADATA_MISSING = "metadata_missing"
    PRIVACY_VIOLATION = "privacy_violation"
    TOMBSTONED = "tombstoned"
    CONSENT_EPOCH_STALE = "consent_epoch_stale"


class ProblemDetails(BaseModel):
    """RFC 9457 problem document with Autonoetic extension members.

    Foreign or unknown resource IDs return 404, never 403, so existence is not leaked.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: str = Field(description="URI reference identifying the problem type.")
    title: str
    status: Annotated[int, Field(ge=400, le=599)]
    code: ErrorCode
    retryable: bool
    retry_after_s: Annotated[int, Field(ge=0)] | None = None
    detail: str | None = None
    instance: str | None = None
    trace_id: str | None = None

    @model_validator(mode="after")
    def _retry_after_only_when_retryable(self) -> "ProblemDetails":
        if self.retry_after_s is not None and not self.retryable:
            raise ValueError("retry_after_s is only allowed when retryable is true")
        return self

    @classmethod
    def build(
        cls,
        status: int,
        code: ErrorCode,
        *,
        detail: str | None = None,
        retry_after_s: int | None = None,
        instance: str | None = None,
        trace_id: str | None = None,
    ) -> "ProblemDetails":
        return cls(
            type=PROBLEM_TYPE_PREFIX + code.value,
            title=HTTPStatus(status).phrase,
            status=status,
            code=code,
            retryable=classify_http_status(status) is ErrorClass.RETRYABLE,
            retry_after_s=retry_after_s,
            detail=detail,
            instance=instance,
            trace_id=trace_id,
        )


RETRYABLE_STATUSES = frozenset({408, 429, 500, 502, 503, 504})
VALIDATION_STATUSES = frozenset({400, 409, 413, 415, 422})

# Retry policy for ErrorClass.RETRYABLE (exponential backoff with full jitter).
RETRY_BASE_S = 1
RETRY_CAP_S = 64
RETRY_MAX_ATTEMPTS = 5


def classify_http_status(status: int, *, cursor_expired: bool = False) -> ErrorClass:
    """Map an HTTP status to the shared error class.

    ``cursor_expired`` marks provider responses that mean "sync cursor invalid" (Calendar 410,
    Gmail history 404, People EXPIRED_SYNC_TOKEN); those trigger a full resync, not a retry.
    """
    if cursor_expired:
        return ErrorClass.CURSOR_INVALID
    if status in RETRYABLE_STATUSES:
        return ErrorClass.RETRYABLE
    if status == 401:
        return ErrorClass.AUTH
    if status == 403:
        return ErrorClass.PERMISSION
    if status == 404:
        return ErrorClass.NOT_FOUND
    if status == 412:
        return ErrorClass.CONFLICT
    if status in VALIDATION_STATUSES or 400 <= status < 500:
        return ErrorClass.VALIDATION
    return ErrorClass.RETRYABLE
