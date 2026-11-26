"""FastAPI application factory for the mock extension backend."""

from typing import Any

from autonoetic_contracts.errors import ErrorCode
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from mock_ext_backend import auth, ext_routes, testing_routes
from mock_ext_backend.clock import MockClock
from mock_ext_backend.context import Mock
from mock_ext_backend.problems import ProblemError, problem_response
from mock_ext_backend.recorder import RequestRecorder

_STATUS_CODES = {
    400: ErrorCode.VALIDATION_FAILED,
    401: ErrorCode.UNAUTHENTICATED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    422: ErrorCode.VALIDATION_FAILED,
    429: ErrorCode.RATE_LIMITED,
}


def create_app(clock: MockClock | None = None) -> FastAPI:
    mock = Mock.create(clock or MockClock())
    app = FastAPI(title="Autonoetic mock /ext/v1", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.mock = mock
    app.include_router(auth.router)
    app.include_router(ext_routes.router)
    app.include_router(testing_routes.router)

    @app.exception_handler(ProblemError)
    async def _problem(request: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(exc, request.url.path)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = 404 if exc.status_code == 405 else exc.status_code
        code = _STATUS_CODES.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        return problem_response(ProblemError(status, code), request.url.path)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        locations = sorted({".".join(str(p) for p in err["loc"]) for err in exc.errors()})
        detail = "invalid fields: " + ", ".join(locations[:10])
        return problem_response(
            ProblemError(422, ErrorCode.VALIDATION_FAILED, detail), request.url.path
        )

    def current_state() -> Any:
        return mock.state

    app.add_middleware(RequestRecorder, state=current_state, clock=mock.clock)
    return app
