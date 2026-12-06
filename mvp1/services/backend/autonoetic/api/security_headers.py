"""Security headers on every API response (SRS SEC-07, MVP 1 Phase 4 MC1).

The API serves JSON, server-sent events and document downloads, never pages, so its content
security policy allows nothing to load and nothing to frame it. The interactive API docs
(``/docs``, ``/redoc``) load their scripts from a CDN and keep the default policy-free page;
every other header still applies to them.

HSTS is sent only where cookies are secure (every environment except plain-HTTP local
development and tests): browsers ignore it over HTTP anyway, and sending it from localhost
would pin the developer's browser to HTTPS for that host.

A route that sets one of these headers itself keeps its own value.
"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from autonoetic.config import Settings

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
HSTS = "max-age=31536000; includeSubDomains"

BASE_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def security_headers(path: str, settings: Settings, docs_paths: frozenset[str]) -> dict[str, str]:
    headers = dict(BASE_HEADERS)
    if path not in docs_paths:
        headers["Content-Security-Policy"] = API_CSP
    if settings.secure_cookies:
        headers["Strict-Transport-Security"] = HSTS
    return headers


def install_security_headers(app: FastAPI) -> None:
    docs_paths = frozenset(
        p for p in (app.docs_url, app.redoc_url, app.swagger_ui_oauth2_redirect_url) if p
    )

    @app.middleware("http")
    async def _security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        settings: Settings = request.app.state.settings
        for name, value in security_headers(request.url.path, settings, docs_paths).items():
            response.headers.setdefault(name, value)
        return response
