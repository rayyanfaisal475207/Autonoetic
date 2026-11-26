"""RFC 9457 problem responses, exactly as the real backend produces them."""

from typing import Any

from autonoetic_contracts.errors import PROBLEM_CONTENT_TYPE, ErrorCode, ProblemDetails
from fastapi.responses import JSONResponse
from pydantic import ValidationError


class ProblemError(Exception):
    """Raise from a route to answer with a problem document."""

    def __init__(
        self,
        status: int,
        code: ErrorCode,
        detail: str | None = None,
        *,
        retry_after_s: int | None = None,
    ) -> None:
        super().__init__(detail or code.value)
        self.status = status
        self.code = code
        self.detail = detail
        self.retry_after_s = retry_after_s


def problem_response(problem: ProblemError, instance: str) -> JSONResponse:
    body = ProblemDetails.build(
        problem.status,
        problem.code,
        detail=problem.detail,
        retry_after_s=problem.retry_after_s,
        instance=instance,
    )
    headers = {"Retry-After": str(problem.retry_after_s)} if problem.retry_after_s else None
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=problem.status,
        media_type=PROBLEM_CONTENT_TYPE,
        headers=headers,
    )


def validation_problem(error: ValidationError) -> ProblemError:
    """422 with the failing field locations (never the submitted values)."""
    locations = sorted(
        {".".join(str(p) for p in item["loc"]) or "(root)" for item in error.errors()}
    )
    return ProblemError(
        422, ErrorCode.VALIDATION_FAILED, "invalid fields: " + ", ".join(locations[:10])
    )


def as_object(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "the request body must be a JSON object"
        )
    return body
