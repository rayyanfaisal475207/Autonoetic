"""Request metrics and trace IDs for the API (MC6; QUAL-10, PERF-01).

The middleware is outermost, so it times and counts every response, refusals included. The
route label is the matched path template, never the requested path, so no ID reaches a label.
Each response also writes one access line (logger ``autonoetic.access``) inside the request's
trace, with the same template; it replaces uvicorn's access log, which shows the raw path.
"""

import logging
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from starlette.routing import Match

from autonoetic.metrics import HTTP_REQUESTS, HTTP_SECONDS
from autonoetic.observability import TRACE_HEADER, trace_scope

UNMATCHED = "unmatched"
ACCESS_LOG = logging.getLogger("autonoetic.access")


def route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str):
        return path
    for candidate in request.app.router.routes:  # not reached the router (refused earlier)
        match, _ = candidate.matches(request.scope)
        if match is Match.FULL:
            return str(getattr(candidate, "path", UNMATCHED))
    return UNMATCHED


def _record(request: Request, status: int, started: float, *, failed: bool = False) -> None:
    route = route_template(request)
    elapsed = time.perf_counter() - started
    HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
    HTTP_SECONDS.labels(request.method, route).observe(elapsed)
    level = logging.ERROR if status >= 500 else logging.INFO
    ACCESS_LOG.log(
        level, "%s %s %d %.0fms", request.method, route, status, elapsed * 1000, exc_info=failed
    )


def install_observability(app: FastAPI) -> None:
    @app.middleware("http")
    async def _observe(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        with trace_scope(request.headers.get(TRACE_HEADER)) as trace_id:
            try:
                response = await call_next(request)
            except Exception:
                _record(request, 500, started, failed=True)
                raise
            response.headers[TRACE_HEADER] = trace_id
            _record(request, response.status_code, started)
            return response
