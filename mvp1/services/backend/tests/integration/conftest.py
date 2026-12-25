"""PostgreSQL fixtures for integration tests.

The server is either ``AUTONOETIC_TEST_OWNER_URL`` (an owner/superuser URL, for example the local
Compose database) or a throwaway ``postgres:16-alpine`` container started with testcontainers.
Each test session creates a fresh database, runs every migration as the owner and creates the
login roles with random passwords. Tests then connect exactly as the services do.
"""

import os
import secrets
import time
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, make_url, pool, text

from autonoetic.clock import SimulatedClock
from autonoetic.db.bootstrap import bootstrap
from autonoetic.db.roles import (
    API_LOGIN,
    EVAL_LOGIN,
    LOGIN_ROLES,
    RELAY_LOGIN,
    SYNC_LOGIN,
    LoginRole,
)
from autonoetic.projection.graph.repository import GraphRepository
from tests.integration.helpers import START, Database
from tests.integration.neo4j_helpers import (
    Neo4jServer,
    configured_neo4j,
    connect,
    start_neo4j,
)


@pytest.fixture(scope="session")
def server_owner_url() -> Iterator[str]:
    configured = os.environ.get("AUTONOETIC_TEST_OWNER_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from testcontainers.community.postgres import PostgresContainer

    container = PostgresContainer("postgres:16-alpine", driver="psycopg")
    container.start()
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


def _url_for(
    base: str, *, database: str, user: str | None = None, password: str | None = None
) -> str:
    url = make_url(base).set(database=database)
    if user is not None:
        url = url.set(username=user, password=password)
    return url.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def database(server_owner_url: str) -> Iterator[Database]:
    name = f"autonoetic_test_{secrets.token_hex(4)}"
    admin = create_engine(server_owner_url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    owner_url = _url_for(server_owner_url, database=name)
    passwords: dict[LoginRole, str] = {role: secrets.token_urlsafe(18) for role in LOGIN_ROLES}
    bootstrap(owner_url, passwords)

    def login_engine(role: LoginRole) -> Engine:
        return create_engine(
            _url_for(server_owner_url, database=name, user=role.login, password=passwords[role]),
            poolclass=pool.NullPool,
        )

    db = Database(
        owner=create_engine(owner_url, poolclass=pool.NullPool),
        app=login_engine(API_LOGIN),
        eval=login_engine(EVAL_LOGIN),
        relay=login_engine(RELAY_LOGIN),
        sync=login_engine(SYNC_LOGIN),
    )
    try:
        yield db
    finally:
        for engine in (db.owner, db.app, db.eval, db.relay, db.sync):
            engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def clock() -> SimulatedClock:
    return SimulatedClock(START)


CHROMA_IMAGE = "chromadb/chroma:1.5.9"


@pytest.fixture(scope="session")
def chroma_url() -> Iterator[str]:
    """A Chroma server: ``AUTONOETIC_TEST_CHROMA_URL`` or a throwaway container."""
    configured = os.environ.get("AUTONOETIC_TEST_CHROMA_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    import time

    import httpx
    from testcontainers.core.container import DockerContainer

    container = (
        DockerContainer(CHROMA_IMAGE)
        .with_env("ANONYMIZED_TELEMETRY", "FALSE")
        .with_exposed_ports(8000)
    )
    container.start()
    try:
        url = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(8000)}"
        deadline = time.monotonic() + 60
        while True:
            try:
                if httpx.get(f"{url}/api/v2/heartbeat", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Chroma did not start")
            time.sleep(0.5)
        yield url
    finally:
        container.stop()


@pytest.fixture(scope="session")
def neo4j_server() -> Iterator[Neo4jServer]:
    """A Neo4j server (MVP2 3): ``AUTONOETIC_TEST_NEO4J_URL`` or a throwaway container,
    started only when a test asks for the graph."""
    configured = configured_neo4j()
    if configured is not None:
        yield configured
        return
    container, server = start_neo4j()
    try:
        yield server
    finally:
        container.stop()


@pytest.fixture
def graph(neo4j_server: Neo4jServer) -> Iterator[GraphRepository]:
    """A repository on the shared server with the schema in place. Tests use fresh user and
    canonical IDs, so they never see each other's nodes."""
    repository = connect(neo4j_server)
    assert repository.ensure_schema() == "ok"
    try:
        yield repository
    finally:
        repository.close()


REDIS_IMAGE = "redis:7"


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    """A Redis server: ``AUTONOETIC_TEST_REDIS_URL`` or a throwaway container."""
    configured = os.environ.get("AUTONOETIC_TEST_REDIS_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from redis import Redis
    from redis.exceptions import ConnectionError as RedisConnectionError
    from testcontainers.core.container import DockerContainer

    container = DockerContainer(REDIS_IMAGE).with_exposed_ports(6379)
    container.start()
    try:
        url = f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
        deadline = time.monotonic() + 30
        while True:
            try:
                if Redis.from_url(url).ping():
                    break
            except RedisConnectionError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Redis did not start")
            time.sleep(0.3)
        yield url
    finally:
        container.stop()
