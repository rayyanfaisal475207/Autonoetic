"""Google Sign-In endpoints (AU1, REQ-4.1-15, ADR 008); the flow is in ``autonoetic.auth.google``.

* ``POST /auth/google/start``: the provider's authorization URL; sets the flow cookie.
* ``POST /auth/google/link/start``: the same, from Settings, after the account's password.
* ``POST /auth/google``: the callback page posts ``code`` and ``state``; answers what happened
  (``signed_in``, ``linked``, ``signup_required`` or ``link_required``) and, when signed in,
  sets the session cookie.
* ``POST /auth/google/signup``: a new person accepts the product terms; creates the account.
* ``POST /auth/google/link``: the existing account's password links Google and signs in.
* ``GET  /auth/sign-in-methods``: whether the account has a password, and its Google identity.
* ``POST /auth/google/identities/{identity_id}/unlink``: removes it, after the password, only
  when a password exists.

Sign-in grants no connector scope: these routes never create a connection, a source beyond the
upload source every account gets, or a stored token. Every route is in the ``auth_google`` rate
limit class (SEC-08): per client IP before sign-in, per user after.
"""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.errors import ErrorCode, ProblemDetails
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from autonoetic.api.csrf import new_csrf_token, set_csrf_cookie
from autonoetic.api.deps import (
    AuthDep,
    ClockDep,
    EngineDep,
    SettingsDep,
    require_auth,
    set_session_cookie,
)
from autonoetic.api.errors import ProblemError, problem_response
from autonoetic.api.fields import IanaTimezone
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.rate_limits import client_ip, limit_by_ip
from autonoetic.api.routes_auth import terms_problem
from autonoetic.auth import google
from autonoetic.auth.google import (
    COOKIE_PATH,
    FLOW_COOKIE,
    PENDING_COOKIE,
    AlreadyLinkedError,
    FlowError,
    GoogleRegistration,
    GoogleSignIn,
    Intent,
    NoPasswordError,
    Outcome,
    PendingKind,
)
from autonoetic.auth.oidc import (
    ProviderRefusedError,
    ProviderUnavailableError,
    TokenRejectedError,
    VerifiedIdentity,
)
from autonoetic.auth.service import (
    EmailTakenError,
    IssuedSession,
    LockoutPolicy,
    RealDataNotAllowedError,
)
from autonoetic.auth.terms import OutdatedTermsError, current_terms
from autonoetic.config import Settings

router = APIRouter(prefix="/api/v1", tags=["auth"])

Password = Annotated[str, Field(min_length=1, max_length=1024)]


def get_google(request: Request) -> GoogleSignIn:
    configured: GoogleSignIn | None = request.app.state.google_signin()
    if configured is None:
        raise ProblemError(
            503, ErrorCode.SERVICE_UNAVAILABLE, "Google Sign-In isn't set up on this server yet."
        )
    return configured


GoogleDep = Annotated[GoogleSignIn, Depends(get_google)]


def _lockout(settings: Settings) -> LockoutPolicy:
    return LockoutPolicy(
        max_failures=settings.login_max_failures,
        window=timedelta(minutes=settings.login_failure_window_minutes),
        lock=timedelta(minutes=settings.login_lockout_minutes),
    )


def _set_flow_cookie(response: Response, settings: Settings, name: str, value: str) -> None:
    # Lax, HttpOnly and scoped to these routes: the callback page posts here from the web
    # origin after the provider's cross-site redirect.
    response.set_cookie(
        name,
        value,
        max_age=int(
            (google.PENDING_TTL if name == PENDING_COOKIE else google.FLOW_TTL).total_seconds()
        ),
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path=COOKIE_PATH,
    )


def _clear(response: Response, settings: Settings, name: str) -> None:
    response.delete_cookie(
        name, path=COOKIE_PATH, httponly=True, secure=settings.secure_cookies, samesite="lax"
    )


def _signed_in(response: Response, settings: Settings, issued: IssuedSession) -> None:
    set_session_cookie(response, settings, issued.token)
    set_csrf_cookie(response, settings, new_csrf_token())


def _problem(request: Request, exc: ProblemError, settings: Settings, *clear: str) -> JSONResponse:
    """The problem response for ``exc``, also deleting the named sign-in cookies (an error
    raised from a route would lose the cookies set on the injected response)."""
    response = problem_response(
        ProblemDetails.build(exc.status, exc.code, detail=exc.detail, instance=request.url.path)
    )
    for name in clear:
        _clear(response, settings, name)
    return response


# --- models -----------------------------------------------------------------------------------


class GoogleStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    next: Annotated[str | None, Field(max_length=512)] = None  # same-site path after sign-in


class GoogleLinkStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Password  # reauthentication before linking (ADR 008)


class GoogleStartOut(BaseModel):
    authorization_url: str


class GoogleCallbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, Field(min_length=1, max_length=2048)]
    state: Annotated[str, Field(min_length=1, max_length=512)]


class GoogleSignInOut(BaseModel):
    outcome: Literal["signed_in", "linked", "signup_required", "link_required"]
    # signup_required and link_required: the verified Google email the next screen names.
    email: str | None = None
    # signup_required: the name Google gave, to prefill the display name.
    display_name: str | None = None
    # signed_in: where the web app goes next (a same-site path).
    next: str | None = None


class GoogleSignupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str, Field(min_length=1, max_length=200)]
    timezone: IanaTimezone = "UTC"
    accept_product_consent: Literal[True]
    # As at email sign-up: the version the page showed; the server records its own terms.
    product_consent_version: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    product_consent_text: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=20000,
            description="Not needed: the server records its own current terms.",
            # Deprecated in the OpenAPI document only: Field(deprecated=True) would warn on
            # every read, and the route still reads it to refuse outdated text.
            json_schema_extra={"deprecated": True},
        ),
    ] = None
    data_class: DataClass = DataClass.SYNTHETIC


class GoogleSignupOut(BaseModel):
    user_id: UUID


class GoogleLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Password  # the existing account's password (reauthentication)


class GoogleIdentityOut(BaseModel):
    id: UUID
    email: str
    linked_at: datetime
    last_sign_in_at: datetime | None


class SignInMethodsOut(BaseModel):
    password_set: bool
    google: list[GoogleIdentityOut]


class GoogleUnlinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Optional so that an unknown or foreign identity is a 404 before the body is checked.
    password: Annotated[str | None, Field(min_length=1, max_length=1024)] = None


# --- starting ---------------------------------------------------------------------------------


@router.post("/auth/google/start", dependencies=[Depends(limit_by_ip)])
def start_google_sign_in(
    body: GoogleStartIn,
    response: Response,
    clock: ClockDep,
    settings: SettingsDep,
    flow: GoogleDep,
) -> GoogleStartOut:
    """Sign in or sign up with Google: the browser goes to ``authorization_url``."""
    try:
        url, cookie = flow.start(Intent.SIGN_IN, now=clock.now(), next_path=body.next)
    except ProviderUnavailableError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic can't reach Google right now. Try again in a few minutes.",
        ) from exc
    _set_flow_cookie(response, settings, FLOW_COOKIE, cookie)
    return GoogleStartOut(authorization_url=url)


@router.post("/auth/google/link/start")
def start_google_link(
    body: GoogleLinkStartIn,
    request: Request,
    response: Response,
    ctx: AuthDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    flow: GoogleDep,
) -> GoogleStartOut:
    """Link Google to the signed-in account. The account's password is asked for first; the
    link must then complete within the flow's ten minutes, in this session."""
    now = clock.now()
    if google.has_google_identity(engine, ctx):
        raise ProblemError(
            409, ErrorCode.CONFLICT, "this account already has a linked Google account"
        )
    if not google.reauthenticate(
        engine,
        ctx,
        body.password,
        now=now,
        lockout=_lockout(settings),
        ip=client_ip(request, settings),
    ):
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the password is incorrect")
    try:
        url, cookie = flow.start(
            Intent.LINK, now=now, user_id=ctx.user_id, next_path="/settings#sign-in-methods"
        )
    except ProviderUnavailableError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic can't reach Google right now. Try again in a few minutes.",
        ) from exc
    _set_flow_cookie(response, settings, FLOW_COOKIE, cookie)
    return GoogleStartOut(authorization_url=url)


# --- the callback -----------------------------------------------------------------------------


@router.post(
    "/auth/google",
    response_model=GoogleSignInOut,
    dependencies=[Depends(limit_by_ip)],
    responses={400: {}, 401: {}, 409: {}, 429: {}, 503: {}},
)
def complete_google_sign_in(
    body: GoogleCallbackIn,
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    flow: GoogleDep,
) -> GoogleSignInOut | JSONResponse:
    """The OIDC code from the callback page → a session cookie, or the next step.

    Refused: a missing or expired flow cookie or a ``state`` that doesn't match it (400), and an
    ID token that fails any check (forged, expired, wrong audience or issuer, wrong nonce,
    unverified email: 401, audited with the reason only). The flow cookie is single use."""
    try:
        return _complete(body, request, response, engine, clock, settings, flow)
    except ProblemError as exc:
        return _problem(request, exc, settings, FLOW_COOKIE)


def _complete(
    body: GoogleCallbackIn,
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: Settings,
    flow: GoogleSignIn,
) -> GoogleSignInOut:
    now = clock.now()
    ip = client_ip(request, settings)
    _clear(response, settings, FLOW_COOKIE)  # single use, whatever happens
    try:
        started, identity = flow.complete(
            request.cookies.get(FLOW_COOKIE), code=body.code, state=body.state, now=now
        )
    except FlowError as exc:
        google.audit_rejection(engine, exc.code, now=now, user_id=None, ip=ip)
        raise ProblemError(
            400, ErrorCode.VALIDATION_FAILED, "this sign-in attempt expired; start again"
        ) from exc
    except TokenRejectedError as exc:
        google.audit_rejection(engine, exc.code, now=now, user_id=None, ip=ip)
        raise ProblemError(
            401, ErrorCode.UNAUTHENTICATED, "Google sign-in didn't work. Try again."
        ) from exc
    except ProviderRefusedError as exc:
        google.audit_rejection(engine, f"provider_{exc.error}", now=now, user_id=None, ip=ip)
        raise ProblemError(
            401, ErrorCode.UNAUTHENTICATED, "Google sign-in didn't work. Try again."
        ) from exc
    except ProviderUnavailableError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic can't reach Google right now. Try again in a few minutes.",
        ) from exc

    if started.intent is Intent.LINK:
        return _complete_link(request, response, engine, clock, settings, started, identity, ip)

    result = google.sign_in(
        engine,
        identity,
        now=now,
        ttl=timedelta(hours=settings.session_ttl_hours),
        ip=ip,
        user_agent=request.headers.get("user-agent"),
    )
    if result.outcome is Outcome.SIGNED_IN and result.session is not None:
        _signed_in(response, settings, result.session)
        return GoogleSignInOut(outcome="signed_in", next=started.next_path)
    kind = PendingKind.SIGNUP if result.outcome is Outcome.SIGNUP_REQUIRED else PendingKind.LINK
    _set_flow_cookie(response, settings, PENDING_COOKIE, flow.seal_pending(kind, identity, now=now))
    return GoogleSignInOut(
        outcome=result.outcome.value,
        email=identity.email,
        display_name=identity.name if kind is PendingKind.SIGNUP else None,
    )


def _complete_link(
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: Settings,
    started: google.Flow,
    identity: VerifiedIdentity,
    ip: str,
) -> GoogleSignInOut:
    """Settings → Link Google: the same signed-in user who reauthenticated must finish it."""
    ctx = require_auth(request, response, settings, clock, engine)
    if ctx.user_id != started.user_id:
        google.audit_rejection(
            engine, "link_user_mismatch", now=clock.now(), user_id=ctx.user_id, ip=ip
        )
        raise ProblemError(
            400, ErrorCode.VALIDATION_FAILED, "this link attempt belongs to another session"
        )
    try:
        google.link_signed_in(engine, ctx, identity, now=clock.now(), ip=ip)
    except AlreadyLinkedError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    return GoogleSignInOut(outcome="linked", email=identity.email, next=started.next_path)


# --- the next step: sign-up or link -----------------------------------------------------------


def _pending(
    request: Request, flow: GoogleSignIn, kind: PendingKind, now: datetime
) -> VerifiedIdentity:
    identity = flow.open_pending(request.cookies.get(PENDING_COOKIE), kind, now=now)
    if identity is None:
        raise ProblemError(
            400, ErrorCode.VALIDATION_FAILED, "this sign-in attempt expired; start again"
        )
    return identity


@router.post(
    "/auth/google/signup",
    status_code=201,
    response_model=GoogleSignupOut,
    dependencies=[Depends(limit_by_ip)],
    responses={400: {}, 409: {}, 422: {}, 429: {}, 503: {}},
)
def google_sign_up(
    body: GoogleSignupIn,
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    flow: GoogleDep,
) -> GoogleSignupOut | JSONResponse:
    """A new person signed in with Google accepts the product terms, shown in full as at email
    sign-up; the account is created (with no password) and signed in."""
    now = clock.now()
    try:
        identity = _pending(request, flow, PendingKind.SIGNUP, now)
        try:
            current_terms(body.product_consent_version, body.product_consent_text)
        except OutdatedTermsError as exc:
            raise terms_problem(exc) from exc
        try:
            issued = google.register(
                engine,
                identity,
                GoogleRegistration(
                    display_name=body.display_name,
                    timezone=body.timezone,
                    data_class=body.data_class,
                ),
                now=now,
                ttl=timedelta(hours=settings.session_ttl_hours),
                allow_real_data=settings.allow_real_data,
                ip=client_ip(request, settings),
                user_agent=request.headers.get("user-agent"),
            )
        except RealDataNotAllowedError as exc:
            raise ProblemError(422, ErrorCode.REAL_DATA_BLOCKED, str(exc)) from exc
        except EmailTakenError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    except ProblemError as exc:
        # Only a taken email ends the pending sign-up; a fixable answer (422) or a pending
        # link presented here (400) keeps the cookie as it is.
        clear = (PENDING_COOKIE,) if exc.status == 409 else ()
        return _problem(request, exc, settings, *clear)
    _clear(response, settings, PENDING_COOKIE)
    _signed_in(response, settings, issued)
    return GoogleSignupOut(user_id=issued.context.user_id)


@router.post(
    "/auth/google/link",
    status_code=204,
    dependencies=[Depends(limit_by_ip)],
    responses={400: {}, 401: {}, 409: {}, 429: {}, 503: {}},
)
def google_link_existing(
    body: GoogleLinkIn,
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    flow: GoogleDep,
) -> None:
    """The Google email already has an account: its password links Google to it and signs in.
    A wrong password counts towards the sign-in lockout and keeps the pending link, so the
    user can try again within its fifteen minutes."""
    now = clock.now()
    identity = _pending(request, flow, PendingKind.LINK, now)
    try:
        issued = google.link_with_password(
            engine,
            identity,
            body.password,
            now=now,
            ttl=timedelta(hours=settings.session_ttl_hours),
            lockout=_lockout(settings),
            ip=client_ip(request, settings),
            user_agent=request.headers.get("user-agent"),
        )
    except AlreadyLinkedError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    if issued is None:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the password is incorrect")
    _clear(response, settings, PENDING_COOKIE)
    _signed_in(response, settings, issued)


# --- linked identities ------------------------------------------------------------------------


@router.get("/auth/sign-in-methods")
def get_sign_in_methods(ctx: AuthDep, engine: EngineDep) -> SignInMethodsOut:
    """How this account can sign in: a password, and the linked Google account (if any)."""
    methods = google.sign_in_methods(engine, ctx)
    return SignInMethodsOut(
        password_set=methods.password_set,
        google=[
            GoogleIdentityOut(
                id=g.id, email=g.email, linked_at=g.linked_at, last_sign_in_at=g.last_sign_in_at
            )
            for g in methods.google
        ],
    )


@router.post(
    "/auth/google/identities/{identity_id}/unlink",
    status_code=204,
    dependencies=[IdempotentDep],
    responses={401: {}, 404: {}, 409: {}, 422: {}, 429: {}},
)
def unlink_google(
    identity_id: UUID,
    body: GoogleUnlinkIn,
    request: Request,
    ctx: AuthDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> None:
    """Unlink Google, after the account's password. Only when the account has a password, so
    it can still sign in (409 otherwise)."""
    mine, password_set = google.find_identity(engine, ctx, identity_id)
    if not mine:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    if not password_set:
        raise ProblemError(
            409, ErrorCode.CONFLICT, "this account has no password; Google is its only sign-in"
        )
    if body.password is None:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter your password.")
    now = clock.now()
    ip = client_ip(request, settings)
    if not google.reauthenticate(
        engine, ctx, body.password, now=now, lockout=_lockout(settings), ip=ip
    ):
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the password is incorrect")
    try:
        google.unlink(engine, ctx, identity_id, now=now, ip=ip)
    except NoPasswordError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
