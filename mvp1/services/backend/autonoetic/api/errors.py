"""Turn every API error into an RFC 9457 ``application/problem+json`` response.

Unknown routes and foreign resource IDs both return 404, never 403, so the API does not reveal
whether something exists. Unexpected errors return a generic 500 without internal detail.
"""

import logging

from autonoetic_contracts.errors import PROBLEM_CONTENT_TYPE, ErrorCode, ProblemDetails
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_STATUS_CODES: dict[int, ErrorCode] = {
    400: ErrorCode.VALIDATION_FAILED,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.NOT_FOUND,  # never reveal existence: 403 is reported as 404
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    412: ErrorCode.PRECONDITION_FAILED,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    422: ErrorCode.VALIDATION_FAILED,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


class ProblemError(Exception):
    """Raise from a route to return a specific problem code."""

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
        self.retry_after_s = retry_after_s  # also sent as the Retry-After header


def problem_response(
    problem: ProblemDetails, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        problem.model_dump(mode="json", exclude_none=True),
        status_code=problem.status,
        media_type=PROBLEM_CONTENT_TYPE,
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def _problem(request: Request, exc: ProblemError) -> JSONResponse:
        headers = None if exc.retry_after_s is None else {"Retry-After": str(exc.retry_after_s)}
        return problem_response(
            ProblemDetails.build(
                exc.status,
                exc.code,
                detail=exc.detail,
                retry_after_s=exc.retry_after_s,
                instance=request.url.path,
            ),
            headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = 404 if exc.status_code in (403, 405) else exc.status_code
        code = _STATUS_CODES.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        detail = exc.detail if isinstance(exc.detail, str) and status != 404 else None
        return problem_response(
            ProblemDetails.build(status, code, detail=detail, instance=request.url.path)
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # The last part of each location names the field in the user's terms ("title", not
        # "body.title"); the sentence says what to do next.
        names = [str(err["loc"][-1]).replace("_", " ") for err in exc.errors() if err["loc"]]
        fields = ", ".join(dict.fromkeys(names))
        detail = f"Some of what you entered isn't valid ({fields}). Check it and try again."
        return problem_response(
            ProblemDetails.build(
                422,
                ErrorCode.VALIDATION_FAILED,
                detail=detail if fields else None,
                instance=request.url.path,
            )
        )

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error on %s", request.url.path)
        return problem_response(
            ProblemDetails.build(500, ErrorCode.INTERNAL_ERROR, instance=request.url.path)
        )
