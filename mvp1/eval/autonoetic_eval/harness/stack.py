"""The system under evaluation: API, workers and a mock Google provider on one simulated clock.

Everything runs in-process and synchronously: the API through FastAPI's test client, the outbox
relay and worker dispatcher called directly (no Celery), and the mock Google provider on a
local port loaded with the world's calendars (and, for MVP 2 worlds, its mailbox and Drive:
the workers' Gmail and Drive runtimes talk to the same mock). The database and Chroma are real.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx
from autonoetic.answers.service import AnswerDeps, AnswerOptions
from autonoetic.api.app import create_app
from autonoetic.api.csrf import attach_csrf_header
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.config.settings import DEFAULT_RATE_LIMITS, RateLimitSetting
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.drive.service import DriveRuntime
from autonoetic.gmail.service import GmailRuntime
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.llm_gateway import LlmGateway
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.graph.repository import GraphRepository, graph_repository_from
from autonoetic.projection.vector_store import VectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import GRAPH_EVENTS, WorkerDeps, dispatch, dispatch_graph
from autonoetic_contracts.events import EventEnvelope
from autonoetic_mock_providers import MockServer
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine


def harness_settings() -> Settings:
    """The API's settings for a replay. The harness is a machine client: it asks a world's
    questions back to back under a simulated clock that barely moves, so product rate limits
    (SEC-08) would refuse most of them. Every route class gets a bucket no replay can empty.

    It also reads the OAuth callback's JSON, so the callback must not redirect to the web app:
    ``connections_return_url`` is always off here, even when the environment sets it (as a
    developer's ``.env`` does for the browser flow). Otherwise the connection fails and a
    replay quietly runs without its calendar."""
    unlimited = RateLimitSetting(capacity=1_000_000, per_minute=1_000_000)
    return Settings(
        environment="test",
        rate_limits=dict.fromkeys(DEFAULT_RATE_LIMITS, unlimited),
        connections_return_url=None,
    )


@dataclass
class Engines:
    app: Engine  # the API's role (RLS applies)
    sync: Engine  # the worker role
    relay: Engine  # the outbox relay role
    eval: Engine | None = None  # the evaluation role; None: runs are not recorded


@dataclass
class Stack:
    engines: Engines
    objects_root: Path
    vectors: VectorStore
    embedder: Embedder
    gateway: LlmGateway
    clock: SimulatedClock
    mock: MockServer
    settings: Settings = field(default_factory=harness_settings)

    def __post_init__(self) -> None:
        self.objects = FilesystemObjectStore(self.objects_root)
        self.http = httpx.Client(timeout=5.0)
        self.runtime = CalendarRuntime(
            keyring=Keyring.from_spec(f"k1:{new_key()}", "k1"),
            oauth=OAuthClientConfig(
                provider="google",
                client_id="mock-client-id",
                client_secret=SecretStr("mock-client-secret"),
                authorize_url=f"{self.mock.base_url}/o/oauth2/v2/auth",
                token_url=f"{self.mock.base_url}/token",
                revoke_url=f"{self.mock.base_url}/revoke",
                redirect_uri="http://testserver/api/v1/connections/google/callback",
            ),
            http=self.http,
            api_base=f"{self.mock.base_url}/calendar/v3",
            sleep=lambda _seconds: None,
        )
        # MVP 2 sources (R10): one keyring and OAuth client for every Google product, as in a
        # deployment, so a Gmail or Drive grant stored by the API is readable by the workers.
        self.gmail = GmailRuntime(
            keyring=self.runtime.keyring,
            oauth=self.runtime.oauth,
            http=self.http,
            api_base=f"{self.mock.base_url}/gmail/v1",
            sleep=lambda _seconds: None,
        )
        self.drive = DriveRuntime(
            keyring=self.runtime.keyring,
            oauth=self.runtime.oauth,
            http=self.http,
            api_base=f"{self.mock.base_url}/drive/v3",
            sleep=lambda _seconds: None,
        )
        # The derived graph store (ADR 006): None unless ``graph_enabled`` is set, as in a
        # deployment. With it on, the drain also runs the graph worker, so Neo4j holds what the
        # projector writes and the graph retriever reads it instead of the PostgreSQL walk.
        self.graph: GraphRepository | None = (
            graph_repository_from(self.settings) if self.settings.graph_enabled else None
        )
        self.deps = WorkerDeps(
            self.engines.sync,
            self.objects,
            self.vectors,
            self.embedder,
            self.clock,
            calendar=self.runtime,
            drive=self.drive,
            gmail=self.gmail,
            gateway=self.gateway,
            injection_scan=self.settings.injection_scan,
            extraction_prompt_version=self.settings.extraction_prompt_version,
            extraction_steps=frozenset(self.settings.extraction_steps),
            extraction_value_pass=self.settings.extraction_value_pass,
            extraction_email_section=self.settings.extraction_email_section,
            extraction_relations=self.settings.extraction_relations,
            extraction_commitments=self.settings.extraction_commitments,
            graph=self.graph,
            # The proactive pipeline's versions, as worker_deps() reads them in a deployment:
            # the workers' detector, timing stage and generator are the API's.
            need_detector=self.settings.need_detector,
            timing_engine=self.settings.timing_engine,
            suggestion_generator=self.settings.suggestion_generator,
        )
        self.consumers_run: list[str] = []

    def client(self) -> TestClient:
        app = create_app(
            settings=self.settings,
            engine=self.engines.app,
            clock=self.clock,
            object_store=self.objects,
            calendar=self.runtime,
            answers=AnswerDeps(
                engine=self.engines.app,
                gateway=self.gateway,
                vectors=self.vectors,
                embedder=self.embedder,
                options=AnswerOptions.from_settings(self.settings),
                graph=self.graph,
            ),
            graph=self.graph,
        )
        client = TestClient(app)
        attach_csrf_header(client, self.settings.csrf_cookie_name)
        return client

    def drain(self, max_rounds: int = 50) -> None:
        """Deliver outbox events to the workers until nothing is left."""
        for _ in range(max_rounds):
            result = relay_once(
                self.engines.relay,
                self._deliver,
                now=self.clock.now(),
            )
            if result.published == 0:
                return
        raise RuntimeError("the outbox did not drain")

    def _deliver(self, event: EventEnvelope) -> None:
        self.consumers_run.extend(dispatch(self.deps, event))
        if self.graph is not None and event.event_type in GRAPH_EVENTS:
            self.consumers_run.extend(dispatch_graph(self.deps, event))

    def move_to(self, moment: datetime) -> None:
        if moment > self.clock.now():
            self.clock.set(moment)

    def close(self) -> None:
        self.http.close()
        if self.graph is not None:
            self.graph.close()
