"""PostgreSQL fixtures for integration tests.

The server is either ``AUTONOETIC_TEST_OWNER_URL`` (an owner/superuser URL, for example the local
Compose database) or a throwaway ``postgres:16-alpine`` container started with testcontainers.
Each test session creates a fresh database, runs every migration as the owner and creates the
login roles with random passwords. Tests then connect exactly as the services do.
"""

import os
import secrets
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
from tests.integration.helpers import START, Database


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
