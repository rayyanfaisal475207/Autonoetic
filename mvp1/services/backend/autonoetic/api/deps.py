"""Request dependencies: settings, clock, database engine and the authenticated context."""

from datetime import timedelta
from typing import Annotated

from autonoetic_contracts.errors import ErrorCode
from fastapi import Depends, Request, Response
from sqlalchemy import Engine

from autonoetic.api.csrf import new_csrf_token, set_csrf_cookie
from autonoetic.api.errors import ProblemError
from autonoetic.api.rate_limits import enforce_rate_limit
from autonoetic.auth.service import resolve_session
from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.suggestions.detector import Detection
from autonoetic.suggestions.generator import GeneratorVersion
from autonoetic.timing.config import TimingVersion


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine()
    return engine


def get_graph(request: Request) -> GraphRepository:
    """The graph repository (MVP2 3): disabled unless the capability is on; never connects
    until used, so a stopped Neo4j cannot stop the API."""
    graph: GraphRepository = request.app.state.graph()
    return graph


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]
EngineDep = Annotated[Engine, Depends(get_engine)]
GraphDep = Annotated[GraphRepository, Depends(get_graph)]


def get_detection(settings: SettingsDep, graph: GraphDep) -> Detection:
    """The Need Detector in use (AUTONOETIC_NEED_DETECTOR) and the graph v1 reads."""
    return Detection(settings.need_detector, graph)


DetectionDep = Annotated[Detection, Depends(get_detection)]


def get_timing(settings: SettingsDep) -> TimingVersion:
    """The timing stage in use (AUTONOETIC_TIMING_ENGINE)."""
    return settings.timing_engine


TimingDep = Annotated[TimingVersion, Depends(get_timing)]


def get_generator(settings: SettingsDep) -> GeneratorVersion:
    """The suggestion generator in use (AUTONOETIC_SUGGESTION_GENERATOR)."""
    return settings.suggestion_generator


GeneratorDep = Annotated[GeneratorVersion, Depends(get_generator)]


def set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )


def require_auth(
    request: Request,
    response: Response,
    settings: SettingsDep,
    clock: ClockDep,
    engine: EngineDep,
) -> AuthContext:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "sign in to continue")
    resolved = resolve_session(
        engine, token, now=clock.now(), ttl=timedelta(hours=settings.session_ttl_hours)
    )
    if resolved is None:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "sign in to continue")
    # SRS SEC-08: one token from this user's bucket for the route's class.
    enforce_rate_limit(request, f"u:{resolved.context.user_id}", now=clock.now())
    set_session_cookie(response, settings, token)  # sliding expiry: renew the cookie too
    csrf = request.cookies.get(settings.csrf_cookie_name)
    set_csrf_cookie(response, settings, csrf or new_csrf_token())
    return resolved.context


AuthDep = Annotated[AuthContext, Depends(require_auth)]


def require_product_consent(ctx: AuthDep, engine: EngineDep) -> AuthContext:
    """For data endpoints: refuse while product-use consent is withdrawn.

    Account, session, profile and consent endpoints use ``AuthDep`` instead, so a user can
    always manage their account and give consent again.
    """
    with tenant_transaction(engine, ctx.user_id) as session:
        if not PolicyEnforcer(session, ctx).product_consent_active():
            raise ProblemError(
                403, ErrorCode.CONSENT_REQUIRED, "accept the product-use terms to continue"
            )
    return ctx


ConsentedDep = Annotated[AuthContext, Depends(require_product_consent)]
