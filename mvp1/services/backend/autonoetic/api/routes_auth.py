"""Account and session endpoints (skeleton for MVP1 1)."""

from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autonoetic.api.csrf import new_csrf_token, set_csrf_cookie
from autonoetic.api.deps import AuthDep, ClockDep, EngineDep, SettingsDep, set_session_cookie
from autonoetic.api.errors import ProblemError
from autonoetic.api.fields import IanaTimezone
from autonoetic.api.rate_limits import client_ip, limit_by_ip
from autonoetic.auth.passwords import WeakPasswordError
from autonoetic.auth.service import (
    EmailTakenError,
    LockoutPolicy,
    RealDataNotAllowedError,
    Registration,
    login,
    logout,
    register,
)
from autonoetic.auth.terms import OutdatedTermsError, current_terms, product_terms
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DemoAccount, User, UserRole

router = APIRouter(prefix="/api/v1")

Email = Annotated[str, Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Annotated[str, Field(min_length=1, max_length=1024)]
    display_name: Annotated[str, Field(min_length=1, max_length=200)]
    timezone: IanaTimezone = "UTC"
    accept_product_consent: Literal[True]
    # The version of the terms the form showed (GET /terms/product). The server records its
    # own current terms; a version or text other than those is refused with 412 (REQ-4.1-01).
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


class ProductTermsOut(BaseModel):
    version: str
    text: str


def terms_problem(exc: OutdatedTermsError) -> ProblemError:
    return ProblemError(412, ErrorCode.PRECONDITION_FAILED, str(exc))


class RegisterResponse(BaseModel):
    user_id: UUID


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Annotated[str, Field(min_length=1, max_length=1024)]


class MeResponse(BaseModel):
    id: UUID
    email: str
    display_name: str
    timezone: str
    data_class: DataClass
    roles: list[Literal["evaluator"]] = []  # internal roles (the evaluation view)
    demo_world: str | None = None  # set for a demo-data account: the world it was loaded from


@router.get("/terms/product")
def get_product_terms() -> ProductTermsOut:
    """The current product terms, as the server records them when they are accepted."""
    terms = product_terms()
    return ProductTermsOut(version=terms.version, text=terms.text)


@router.post("/auth/register", status_code=201, dependencies=[Depends(limit_by_ip)])
def register_account(
    body: RegisterRequest, engine: EngineDep, clock: ClockDep, settings: SettingsDep
) -> RegisterResponse:
    try:
        current_terms(body.product_consent_version, body.product_consent_text)
    except OutdatedTermsError as exc:
        raise terms_problem(exc) from exc
    try:
        user_id = register(
            engine,
            Registration(
                email=body.email,
                password=body.password,
                display_name=body.display_name,
                timezone=body.timezone,
                data_class=body.data_class,
            ),
            now=clock.now(),
            allow_real_data=settings.allow_real_data,
        )
    except WeakPasswordError as exc:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, str(exc)) from exc
    except RealDataNotAllowedError as exc:
        raise ProblemError(422, ErrorCode.REAL_DATA_BLOCKED, str(exc)) from exc
    except EmailTakenError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    return RegisterResponse(user_id=user_id)


@router.post("/auth/login", status_code=204, dependencies=[Depends(limit_by_ip)])
def login_session(
    body: LoginRequest,
    request: Request,
    response: Response,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> None:
    issued = login(
        engine,
        body.email,
        body.password,
        now=clock.now(),
        ttl=timedelta(hours=settings.session_ttl_hours),
        lockout=LockoutPolicy(
            max_failures=settings.login_max_failures,
            window=timedelta(minutes=settings.login_failure_window_minutes),
            lock=timedelta(minutes=settings.login_lockout_minutes),
        ),
        ip=client_ip(request, settings),
        user_agent=request.headers.get("user-agent"),
    )
    if issued is None:
        # The same answer for a wrong password, an unknown email and a locked account.
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "email or password is incorrect")
    set_session_cookie(response, settings, issued.token)
    set_csrf_cookie(response, settings, new_csrf_token())


@router.post("/auth/logout", status_code=204)
def logout_session(
    ctx: AuthDep, response: Response, engine: EngineDep, clock: ClockDep, settings: SettingsDep
) -> None:
    logout(engine, ctx, now=clock.now())
    # Drop the renewals require_auth added: a response must not both renew and delete a cookie.
    del response.headers["set-cookie"]
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


@router.get("/me")
def me(ctx: AuthDep, engine: EngineDep) -> MeResponse:
    with tenant_transaction(engine, ctx.user_id) as session:
        user = session.scalar(select(User))
        roles = sorted(session.scalars(select(UserRole.role)))
        demo = session.get(DemoAccount, ctx.user_id)
    if user is None:  # cannot happen with a valid session; fail closed
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED)
    return MeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        timezone=user.timezone,
        data_class=DataClass(user.data_class),
        roles=roles,
        demo_world=demo.world_id if demo else None,
    )
