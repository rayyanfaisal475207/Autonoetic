"""Mock OpenID Connect identity provider for Google Sign-In (AU1, REQ-4.1-15, ADR 008).

Google Sign-In is the authorization-code flow with PKCE against Google's OIDC endpoints, with a
sign-in OAuth client that is **not** the connector client. The mock serves the same shape:

* ``GET  /.well-known/openid-configuration``: discovery. ``issuer`` and
  ``authorization_endpoint`` use the configured issuer (what the browser reaches);
  ``token_endpoint`` and ``jwks_uri`` use the address the discovery request came in on (what
  the backend reaches), so a container can call the mock by its service name while the browser
  uses ``localhost``.
* ``GET  /oidc/authorize``: auto-consent for the configured user; redirects back with ``code``
  and ``state``. It refuses what Google would refuse or what sign-in must never ask for: another
  client, a ``response_type`` other than ``code``, no PKCE S256, no ``nonce``, a scope without
  ``openid`` or beyond ``openid email profile``.
* ``POST /oidc/token``: the code (single use, redirect URI and PKCE verifier checked) for an
  RS256 ID token signed by the key published at ``GET /oauth2/v3/certs``, plus a short-lived
  access token that the mock's Calendar, Drive and Gmail endpoints do **not** accept: sign-in
  grants no connector scope. No refresh token is ever issued.

Admin endpoints (tests only):

* ``POST /_admin/oidc/user``: who signs in next (``sub``, ``email``, ``email_verified``,
  ``name``);
* ``POST /_admin/oidc/next-token``: ``{"mode": ...}`` makes the next ID token bad in one way
  (see :data:`TOKEN_MODES`), so the backend's rejection of each can be tested end to end;
* ``POST /_admin/oidc/deny-next``: the next authorization answers ``error=access_denied``;
* ``GET  /_admin/oidc/authorizations``: every authorization request's parameters, so tests can
  assert the scopes asked for and that no connector parameter was sent.
"""

import base64
import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from autonoetic_mock_providers.signing import Signer

SIGN_IN_SCOPES = frozenset({"openid", "email", "profile"})

# Ways the next ID token can be bad. "valid" is a normal token.
TOKEN_MODES = frozenset(
    {
        "valid",
        "forged",  # signed by an unpublished key, published kid kept
        "expired",  # exp an hour ago
        "wrong_audience",  # aud is another client
        "wrong_issuer",  # iss is another provider
        "unverified_email",  # email_verified false
        "wrong_nonce",  # nonce not the one the authorization asked for
        "missing_nonce",  # no nonce claim
        "alg_none",  # unsigned token with alg "none"
    }
)


@dataclass
class OidcUser:
    sub: str = "mock-google-sub-0001"
    email: str = "ayesha.signin@example.edu"
    email_verified: bool = True
    name: str = "Ayesha Test"


@dataclass
class OidcState:
    """The sign-in client and the one Google account the mock signs in as."""

    client_id: str = "mock-signin-client-id"
    client_secret: str = "mock-signin-client-secret"  # noqa: S105 - a fixture value
    # The issuer the browser sees. None: the address the request came in on.
    issuer: str | None = None
    id_token_ttl_s: int = 3600
    user: OidcUser = field(default_factory=OidcUser)
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    next_mode: str = "valid"
    deny_next: bool = False
    authorizations: list[dict[str, str]] = field(default_factory=list)
    access_tokens: set[str] = field(default_factory=set)

    def reset(self) -> None:
        self.user = OidcUser()
        self.codes, self.authorizations, self.access_tokens = {}, [], set()
        self.next_mode, self.deny_next = "valid", False

    def issuer_for(self, request: Request) -> str:
        return (self.issuer or _base(request)).rstrip("/")

    def id_token(
        self,
        signer: Signer,
        *,
        issuer: str,
        nonce: str | None,
        now: datetime,
        mode: str = "valid",
    ) -> str:
        """An ID token for the configured user, bad in the way ``mode`` names."""
        if mode not in TOKEN_MODES:
            raise ValueError(f"unknown token mode {mode!r}")
        issued = now - timedelta(hours=2) if mode == "expired" else now
        claims: dict[str, Any] = {
            "iss": "https://other-idp.example" if mode == "wrong_issuer" else issuer,
            "aud": "another-client-id" if mode == "wrong_audience" else self.client_id,
            "azp": "another-client-id" if mode == "wrong_audience" else self.client_id,
            "sub": self.user.sub,
            "email": self.user.email,
            "email_verified": False if mode == "unverified_email" else self.user.email_verified,
            "name": self.user.name,
            "iat": int(issued.timestamp()),
            "exp": int((issued + timedelta(seconds=self.id_token_ttl_s)).timestamp()),
        }
        if mode == "wrong_nonce":
            claims["nonce"] = "not-the-nonce-that-was-asked-for"
        elif mode != "missing_nonce" and nonce is not None:
            claims["nonce"] = nonce
        if mode == "alg_none":
            return signer.unsigned(claims)
        return signer.sign(claims, forged=mode == "forged")


def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _error(error: str, description: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=status)


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def add_oidc_routes(
    app: FastAPI,
    oidc: OidcState,
    signer: Callable[[], Signer],  # keys are made on first use
    clock: Callable[[], datetime],  # the mock's clock
) -> None:
    @app.get("/.well-known/openid-configuration")
    def discovery(request: Request) -> dict[str, Any]:
        issuer, base = oidc.issuer_for(request), _base(request)
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/oidc/authorize",
            "token_endpoint": f"{base}/oidc/token",
            "jwks_uri": f"{base}/oauth2/v3/certs",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "scopes_supported": sorted(SIGN_IN_SCOPES),
            "code_challenge_methods_supported": ["S256"],
            "claims_supported": [
                "aud",
                "email",
                "email_verified",
                "exp",
                "iat",
                "iss",
                "name",
                "nonce",
                "sub",
            ],
        }

    @app.get("/oidc/authorize")
    def authorize(request: Request) -> Response:
        q = dict(request.query_params)
        oidc.authorizations.append(q)
        if q.get("client_id") != oidc.client_id:
            return _error("invalid_client", "unknown sign-in client")
        if q.get("response_type") != "code":
            return _error("unsupported_response_type", "only the code flow is supported")
        redirect_uri = q.get("redirect_uri")
        if not redirect_uri:
            return _error("invalid_request", "redirect_uri is required")
        scopes = set(q.get("scope", "").split())
        if "openid" not in scopes or not scopes <= SIGN_IN_SCOPES:
            return _error("invalid_scope", "sign-in asks for openid, email and profile only")
        if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
            return _error("invalid_request", "PKCE S256 required")
        if not q.get("nonce"):
            return _error("invalid_request", "nonce required")
        if oidc.deny_next:
            oidc.deny_next = False
            query = urlencode({"error": "access_denied", "state": q.get("state", "")})
            return RedirectResponse(f"{redirect_uri}?{query}", status_code=302)
        code = secrets.token_urlsafe(16)
        oidc.codes[code] = {
            "challenge": q["code_challenge"],
            "redirect_uri": redirect_uri,
            "nonce": q["nonce"],
            "scope": " ".join(sorted(scopes)),
            "issuer": oidc.issuer_for(request),
        }
        query = urlencode({"code": code, "state": q.get("state", "")})
        return RedirectResponse(f"{redirect_uri}?{query}", status_code=302)

    @app.post("/oidc/token")
    def token(
        grant_type: str = Form(),
        client_id: str = Form(),
        client_secret: str | None = Form(None),
        code: str | None = Form(None),
        redirect_uri: str | None = Form(None),
        code_verifier: str | None = Form(None),
    ) -> JSONResponse:
        if client_id != oidc.client_id or client_secret != oidc.client_secret:
            return _error("invalid_client", "unknown sign-in client", status=401)
        if grant_type != "authorization_code":
            return _error("unsupported_grant_type", "sign-in uses the code grant only")
        issued = oidc.codes.pop(code or "", None)  # codes are single use
        if issued is None or issued["redirect_uri"] != redirect_uri or not code_verifier:
            return _error("invalid_grant", "unknown, used or mismatched code")
        if _challenge(code_verifier) != issued["challenge"]:
            return _error("invalid_grant", "PKCE mismatch")
        mode, oidc.next_mode = oidc.next_mode, "valid"
        access = secrets.token_urlsafe(24)
        oidc.access_tokens.add(access)  # never valid at the mock's Calendar, Drive or Gmail
        return JSONResponse(
            {
                "access_token": access,
                "expires_in": 3599,
                "token_type": "Bearer",
                "scope": issued["scope"],
                "id_token": oidc.id_token(
                    signer(),
                    issuer=issued["issuer"],
                    nonce=issued["nonce"],
                    now=clock(),
                    mode=mode,
                ),
            }
        )

    # --- admin (tests only) -----------------------------------------------------------------

    @app.post("/_admin/oidc/user")
    async def admin_oidc_user(request: Request) -> dict[str, Any]:
        spec = await request.json()
        oidc.user = OidcUser(
            sub=str(spec.get("sub", oidc.user.sub)),
            email=str(spec.get("email", oidc.user.email)),
            email_verified=bool(spec.get("email_verified", True)),
            name=str(spec.get("name", oidc.user.name)),
        )
        return {"sub": oidc.user.sub, "email": oidc.user.email}

    @app.post("/_admin/oidc/next-token")
    async def admin_oidc_next_token(request: Request) -> Response:
        mode = str((await request.json()).get("mode", "valid"))
        if mode not in TOKEN_MODES:
            return JSONResponse({"error": f"unknown mode {mode!r}"}, status_code=400)
        oidc.next_mode = mode
        return JSONResponse({"mode": mode})

    @app.post("/_admin/oidc/deny-next")
    def admin_oidc_deny_next() -> dict[str, bool]:
        oidc.deny_next = True
        return {"deny_next": True}

    @app.get("/_admin/oidc/authorizations")
    def admin_oidc_authorizations() -> list[dict[str, str]]:
        return oidc.authorizations
