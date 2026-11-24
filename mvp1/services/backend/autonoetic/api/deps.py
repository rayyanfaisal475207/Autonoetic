"""Request dependencies: settings, clock, database engine and the authenticated context."""

from typing import Annotated

from autonoetic_contracts.errors import ErrorCode
from fastapi import Depends, Request
from sqlalchemy import Engine

from autonoetic.api.errors import ProblemError
from autonoetic.auth.service import resolve_session
from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.policy.context import AuthContext


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine()
    return engine


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]
EngineDep = Annotated[Engine, Depends(get_engine)]


def require_auth(
    request: Request, settings: SettingsDep, clock: ClockDep, engine: EngineDep
) -> AuthContext:
    token = request.cookies.get(settings.session_cookie_name)
    ctx = resolve_session(engine, token, now=clock.now()) if token else None
    if ctx is None:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "sign in to continue")
    return ctx


AuthDep = Annotated[AuthContext, Depends(require_auth)]
