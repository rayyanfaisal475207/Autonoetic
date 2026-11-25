"""Docker-backed fixtures for the harness integration tests (PostgreSQL and Chroma).

Mirrors the backend's integration fixtures: a fresh database per session with every migration
and the login roles, and a throwaway Chroma server. ``AUTONOETIC_TEST_OWNER_URL`` and
``AUTONOETIC_TEST_CHROMA_URL`` point at existing servers instead.
"""

import os
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pytest
from autonoetic.db.bootstrap import bootstrap
from autonoetic.db.roles import (
    API_LOGIN,
    EVAL_LOGIN,
    LOGIN_ROLES,
    RELAY_LOGIN,
    SYNC_LOGIN,
    LoginRole,
)
from sqlalchemy import Engine, create_engine, make_url, pool, text


@dataclass(frozen=True)
class Database:
    owner: Engine
    app: Engine
    eval: Engine
    relay: Engine
    sync: Engine


def _url(base: str, *, database: str, user: str | None = None, password: str | None = None) -> str:
    url = make_url(base).set(database=database)
    if user is not None:
        url = url.set(username=user, password=password)
    return url.render_as_string(hide_password=False)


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


@pytest.fixture(scope="session")
def database(server_owner_url: str) -> Iterator[Database]:
    name = f"autonoetic_eval_{secrets.token_hex(4)}"
    admin = create_engine(server_owner_url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    owner_url = _url(server_owner_url, database=name)
    passwords: dict[LoginRole, str] = {role: secrets.token_urlsafe(18) for role in LOGIN_ROLES}
    bootstrap(owner_url, passwords)

    def login(role: LoginRole) -> Engine:
        return create_engine(
            _url(server_owner_url, database=name, user=role.login, password=passwords[role]),
            poolclass=pool.NullPool,
        )

    db = Database(
        owner=create_engine(owner_url, poolclass=pool.NullPool),
        app=login(API_LOGIN),
        eval=login(EVAL_LOGIN),
        relay=login(RELAY_LOGIN),
        sync=login(SYNC_LOGIN),
    )
    try:
        yield db
    finally:
        for engine in (db.owner, db.app, db.eval, db.relay, db.sync):
            engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def chroma_url() -> Iterator[str]:
    configured = os.environ.get("AUTONOETIC_TEST_CHROMA_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from testcontainers.core.container import DockerContainer

    container = (
        DockerContainer("chromadb/chroma:1.5.9")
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
