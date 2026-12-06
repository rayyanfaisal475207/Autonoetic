"""Cross-site request forgery protection (SRS SEC-07, MVP 1 Phase 4 MC1).

Two checks on every unsafe request (POST, PUT, PATCH, DELETE) that carries the session cookie:

1. **Origin.** If the browser sent ``Origin`` (or, failing that, ``Referer``), it must be one of
   the configured web origins. A request with neither header comes from a non-browser client
   and is left to the token check.
2. **Double-submit token.** Sign-in sets a random token in a readable cookie; the web client
   echoes it in the ``X-CSRF-Token`` header. Another site can make the browser send cookies
   but cannot read this one, so it cannot set the header.

Requests without the session cookie (sign-in, registration, health) are not checked: there is
no session to ride on. Failures answer 403 ``csrf_failed``.
"""

import secrets
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from autonoetic_contracts.errors import ErrorCode, ProblemDetails
from fastapi import FastAPI, Request, Response

from autonoetic.api.errors import problem_response
from autonoetic.config import Settings

if TYPE_CHECKING:
    import httpx

CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_csrf_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        settings.csrf_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=False,  # the web client must read it to echo it in the header
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )


def _origin_of(value: str) -> str | None:
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def origin_allowed(request: Request, settings: Settings) -> bool:
    allowed = {o.rstrip("/").lower() for o in settings.web_origins}
    origin = request.headers.get("origin")
    if origin is not None:
        return origin.lower() != "null" and _origin_of(origin) in allowed
    referer = request.headers.get("referer")
    if referer is not None:
        return _origin_of(referer) in allowed
    return True  # not a browser request: the token check decides


def csrf_failure(request: Request) -> Response | None:
    """Return the 403 response for a failing request, or None when it passes."""
    settings: Settings = request.app.state.settings
    if request.method.upper() not in UNSAFE_METHODS:
        return None
    if settings.session_cookie_name not in request.cookies:
        return None
    cookie = request.cookies.get(settings.csrf_cookie_name, "")
    header = request.headers.get(CSRF_HEADER, "")
    if (
        origin_allowed(request, settings)
        and cookie
        and header
        and secrets.compare_digest(cookie.encode(), header.encode())
    ):
        return None
    return problem_response(
        ProblemDetails.build(
            403,
            ErrorCode.CSRF_FAILED,
            detail="the request did not come from the Autonoetic web app; reload and try again",
            instance=request.url.path,
        )
    )


def install_csrf_protection(app: FastAPI) -> None:
    @app.middleware("http")
    async def _csrf(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        failure = csrf_failure(request)
        if failure is not None:
            return failure
        return await call_next(request)


def attach_csrf_header(client: Any, cookie_name: str = "autonoetic_csrf") -> None:
    """For non-browser API clients (tests, the evaluation harness): echo the CSRF cookie.

    ``client`` is an ``httpx.Client`` (FastAPI's ``TestClient`` is one).

    A request that already sets the header, or sets ``X-Test-No-CSRF``, is left alone; the
    second header is removed before sending (tests use it to check the refusal).
    """

    def _hook(request: "httpx.Request") -> None:
        if request.headers.pop("X-Test-No-CSRF", None) is not None:
            return
        if request.method.upper() in UNSAFE_METHODS and CSRF_HEADER not in request.headers:
            token = client.cookies.get(cookie_name)
            if token:
                request.headers[CSRF_HEADER] = token

    hooks = client.event_hooks
    hooks["request"] = [*hooks.get("request", []), _hook]
    client.event_hooks = hooks
