"""FastAPI application entry point."""

from functools import cache
from typing import TYPE_CHECKING, Any

import httpx
from fastapi import APIRouter, FastAPI, Response
from pydantic import BaseModel
from sqlalchemy import Engine

from autonoetic import __version__
from autonoetic.answers.service import AnswerDeps, AnswerOptions
from autonoetic.api import health as health_routes
from autonoetic.api import (
    routes_audit,
    routes_auth,
    routes_briefing,
    routes_briefs,
    routes_chat,
    routes_commitments,
    routes_conflicts,
    routes_connections,
    routes_consents,
    routes_contacts,
    routes_deletions,
    routes_digest,
    routes_documents,
    routes_drive,
    routes_eval,
    routes_evidence,
    routes_explain,
    routes_feedback,
    routes_github,
    routes_gmail,
    routes_goals,
    routes_google_auth,
    routes_identity,
    routes_memory,
    routes_notifications,
    routes_observations,
    routes_onboarding,
    routes_plans,
    routes_profile,
    routes_sources,
    routes_suggestions,
    routes_sync_failures,
    routes_tasks,
    webhooks,
)
from autonoetic.api.csrf import install_csrf_protection
from autonoetic.api.errors import install_error_handlers
from autonoetic.api.idempotency import install_idempotency
from autonoetic.api.observability import install_observability
from autonoetic.api.openapi_contracts import add_contract_components
from autonoetic.api.rate_limits import RateLimitStore, store_from
from autonoetic.api.security_headers import install_security_headers
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import Clock, system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.logging_policy import quiet_http_client_logs
from autonoetic.metrics import CONTENT_TYPE_LATEST, exposition, refresh_eval_regressions
from autonoetic.observability import configure_logging

if TYPE_CHECKING:
    from autonoetic.auth.google import GoogleSignIn
    from autonoetic.github.service import GitHubRuntime
    from autonoetic.llm_gateway import LlmGateway
    from autonoetic.plans.decompose import MilestoneModel
    from autonoetic.projection.graph.repository import GraphRepository
    from autonoetic.push.oidc import OidcVerifier


class HealthComponent(BaseModel):
    status: str
    detail: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    status: str  # "ok", or "degraded" while a component is (REQ-4.22-05)
    version: str
    environment: str
    # ``model``: the model gateway's circuits (MVP3 R1). The web shell shows a banner while
    # it is degraded.
    components: dict[str, HealthComponent] = {}


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    clock: Clock | None = None,
    object_store: ObjectStore | None = None,
    calendar: CalendarRuntime | None = None,
    github: "GitHubRuntime | None" = None,
    answers: AnswerDeps | None = None,
    eval_engine: Engine | None = None,
    rate_limits: RateLimitStore | None = None,
    google_signin: "GoogleSignIn | None" = None,
    graph: "GraphRepository | None" = None,
    brief_gateway: "LlmGateway | None" = None,
    planning_model: "MilestoneModel | None" = None,
) -> FastAPI:
    """Build the app. Tests pass their own engine and clock; production builds them lazily."""
    resolved = settings or get_settings()
    if resolved.environment != "test":
        configure_logging()  # JSON lines with trace and run IDs (MC6)
    quiet_http_client_logs()
    application = FastAPI(title="Autonoetic API", version=__version__)
    application.state.settings = resolved
    application.state.clock = clock or system_clock

    @cache
    def lazy_engine() -> Engine:
        return engine or make_engine(resolved.database_url)

    application.state.engine = lazy_engine

    @cache
    def lazy_eval_engine() -> Engine | None:
        if eval_engine is not None:
            return eval_engine
        return make_engine(resolved.eval_database_url) if resolved.eval_database_url else None

    application.state.eval_engine = lazy_eval_engine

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

    @cache
    def lazy_github() -> "GitHubRuntime | None":
        if github is not None:
            return github
        from autonoetic.connectors.config import github_runtime_from

        return github_runtime_from(resolved)

    application.state.github = lazy_github  # the GitHub App (M3-04), None if not configured

    @cache
    def lazy_answers() -> AnswerDeps:
        if answers is not None:
            return answers
        from autonoetic.llm_gateway import build_gateway
        from autonoetic.projection.embedding_versions import ActiveEmbedder
        from autonoetic.projection.embeddings import embedder_from
        from autonoetic.projection.vector_store import ChromaVectorStore

        return AnswerDeps(
            engine=lazy_engine(),
            gateway=build_gateway(resolved, clock=application.state.clock, engine=lazy_engine()),
            vectors=ChromaVectorStore(resolved.chroma_url),
            # Retrieval reads the deployment's active embedding model (REQ-4.3-13).
            embedder=ActiveEmbedder(lazy_engine(), embedder_from(resolved)),
            options=AnswerOptions.from_settings(resolved),
            graph=lazy_graph(),  # off or down: the graph retriever walks PostgreSQL (MVP2 6)
        )

    application.state.answers = lazy_answers

    @cache
    def lazy_brief_gateway() -> "LlmGateway":
        """The model gateway for meeting briefs (route ``brief``; MVP2 8)."""
        if brief_gateway is not None:
            return brief_gateway
        if answers is not None:
            return answers.gateway
        from autonoetic.llm_gateway import build_gateway

        return build_gateway(resolved, clock=application.state.clock, engine=lazy_engine())

    application.state.brief_gateway = lazy_brief_gateway

    @cache
    def lazy_planning_model() -> "MilestoneModel | None":
        """The Planning Agent's milestone model (M3-08): none unless a real model serves the
        ``planning`` route."""
        if planning_model is not None:
            return planning_model
        from autonoetic.plans.decompose import planning_model as model_for

        return model_for(lazy_brief_gateway())

    application.state.planning_model = lazy_planning_model

    @cache
    def lazy_graph() -> "GraphRepository":
        from autonoetic.projection.graph.repository import graph_repository_from

        return graph or graph_repository_from(resolved)

    application.state.graph = lazy_graph

    @cache
    def lazy_rate_limits() -> RateLimitStore:
        return rate_limits or store_from(resolved)

    application.state.rate_limits = lazy_rate_limits

    @cache
    def lazy_pubsub_verifier() -> "OidcVerifier | None":
        """The Gmail push verifier, or None while Gmail push isn't configured (MVP2 11)."""
        from autonoetic.push.channels import PushConfig
        from autonoetic.push.oidc import OidcVerifier

        config = PushConfig.from_settings(resolved)
        if config is None or not config.gmail_ready or not config.pubsub_service_account:
            return None
        return OidcVerifier(
            jwks_url=config.jwks_url,
            audience=config.pubsub_audience,
            service_account=config.pubsub_service_account,
            http=httpx.Client(timeout=resolved.provider_timeout_s),
        )

    application.state.pubsub_verifier = lazy_pubsub_verifier

    @cache
    def lazy_google_signin() -> "GoogleSignIn | None":
        """Google Sign-In (AU1), or None while it isn't configured (routes answer 503)."""
        if google_signin is not None:
            return google_signin
        from autonoetic.auth.google import google_signin_from

        return google_signin_from(resolved)

    application.state.google_signin = lazy_google_signin

    health_router = APIRouter(prefix="/api/v1")

    @health_router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        from autonoetic.llm_gateway.breaker import model_health

        model = model_health()
        return HealthResponse(
            status=model.status,
            version=__version__,
            environment=resolved.environment,
            components={"model": HealthComponent(status=model.status, detail=model.detail())},
        )

    application.include_router(health_router)
    # Liveness and readiness at the root (TC-QUAL-06; MVP3 M3-01). Tests replace the ping.
    application.state.redis_ping = health_routes.redis_ping_from(resolved.redis_url)
    application.include_router(health_routes.router)

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        """Prometheus scrape endpoint. Served on the API port only; the web app's /api proxy
        does not forward it."""
        if not resolved.metrics_enabled:
            return Response(status_code=404)
        refresh_eval_regressions(lazy_eval_engine())
        return Response(exposition(), media_type=CONTENT_TYPE_LATEST)

    application.include_router(routes_auth.router)
    application.include_router(routes_audit.router)
    application.include_router(routes_google_auth.router)  # Google Sign-In (AU1)
    application.include_router(routes_consents.router)
    application.include_router(routes_profile.router)
    application.include_router(routes_sources.router)
    application.include_router(routes_documents.router)
    application.include_router(routes_deletions.router)
    application.include_router(routes_sync_failures.router)
    # Before routes_connections: /connections/google_drive/... must not be read as an account ID.
    application.include_router(routes_drive.router)
    application.include_router(routes_gmail.router)
    application.include_router(routes_tasks.router)  # Google Tasks and tasks (M3-02)
    application.include_router(routes_contacts.router)  # Google Contacts (M3-03)
    application.include_router(routes_github.router)  # the GitHub App, read only (M3-04)
    application.include_router(routes_connections.router)
    application.include_router(routes_memory.router)
    application.include_router(routes_identity.router)  # people and review (MVP2 1)
    application.include_router(routes_commitments.router)  # commitments (MVP2 7)
    application.include_router(routes_briefing.router)  # daily briefing (MVP3 M3-18)
    application.include_router(routes_conflicts.router)  # conflict cards (MVP2 7)
    application.include_router(routes_briefs.router)  # meeting briefs (MVP2 8)
    application.include_router(routes_goals.router)  # goals, milestones, checkpoints (M3-05)
    application.include_router(routes_onboarding.router)  # the onboarding interview (M3-05)
    application.include_router(routes_observations.router)  # behaviour observations (M3-07)
    application.include_router(routes_plans.router)  # plan proposals (M3-08)
    application.include_router(routes_chat.router)
    application.include_router(routes_eval.router)
    application.include_router(routes_evidence.router)
    application.include_router(routes_explain.router)  # Why and Why-not (MVP2 6)
    application.include_router(routes_feedback.router)
    application.include_router(routes_suggestions.router)
    application.include_router(routes_notifications.router)
    application.include_router(routes_digest.router)  # the email digest switch (MVP3 M3-14)
    application.include_router(webhooks.router)  # Google and GitHub call these; no session
    install_error_handlers(application)
    install_idempotency(application)  # inside the CSRF check: refused requests claim nothing
    install_csrf_protection(application)
    install_security_headers(application)  # also covers CSRF refusals
    install_observability(application)  # outermost: times and counts every response
    install_contract_components(application)  # MVP 3 contracts in the client (M3-00)
    return application


def install_contract_components(application: FastAPI) -> None:
    """Add the shared MVP 3 contracts to the app's OpenAPI document (``openapi_contracts``)."""
    routes_only = application.openapi

    def openapi() -> dict[str, Any]:
        if application.openapi_schema is None:
            application.openapi_schema = add_contract_components(routes_only())
        return application.openapi_schema

    application.openapi = openapi  # type: ignore[method-assign]


app = create_app()
