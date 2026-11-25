"""FastAPI application entry point."""

from functools import cache

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from sqlalchemy import Engine

from autonoetic import __version__
from autonoetic.api import (
    routes_auth,
    routes_connections,
    routes_consents,
    routes_deletions,
    routes_documents,
    routes_memory,
    routes_profile,
    routes_sources,
)
from autonoetic.api.errors import install_error_handlers
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import Clock, system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine
from autonoetic.ingestion.objects import ObjectStore


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    clock: Clock | None = None,
    object_store: ObjectStore | None = None,
    calendar: CalendarRuntime | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own engine and clock; production builds them lazily."""
    resolved = settings or get_settings()
    application = FastAPI(title="Autonoetic API", version=__version__)
    application.state.settings = resolved
    application.state.clock = clock or system_clock

    @cache
    def lazy_engine() -> Engine:
        return engine or make_engine(resolved.database_url)

    application.state.engine = lazy_engine

    @cache
    def lazy_store() -> ObjectStore:
        return object_store or routes_documents.filesystem_store(resolved.object_store_root)

    application.state.object_store = lazy_store

    @cache
    def lazy_calendar() -> CalendarRuntime | None:
        if calendar is not None:
            return calendar
        from autonoetic.connectors.config import calendar_runtime_from

        return calendar_runtime_from(resolved)

    application.state.calendar = lazy_calendar

    health_router = APIRouter(prefix="/api/v1")

    @health_router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, environment=resolved.environment)

    application.include_router(health_router)
    application.include_router(routes_auth.router)
    application.include_router(routes_consents.router)
    application.include_router(routes_profile.router)
    application.include_router(routes_sources.router)
    application.include_router(routes_documents.router)
    application.include_router(routes_deletions.router)
    application.include_router(routes_connections.router)
    application.include_router(routes_memory.router)
    install_error_handlers(application)
    return application


app = create_app()
