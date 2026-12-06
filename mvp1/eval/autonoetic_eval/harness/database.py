"""A throwaway Autonoetic database and Chroma readiness, for harness runs outside Compose.

Used by the integration tests and the scheduled evaluation (MC2): a fresh database on a
PostgreSQL server, with every migration and the login roles (random passwords), dropped
afterwards.
"""

import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import httpx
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


@contextmanager
def fresh_database(server_owner_url: str, *, prefix: str = "autonoetic_eval") -> Iterator[Database]:
    """Create a database on the server, migrate it and yield an engine per login role."""
    name = f"{prefix}_{secrets.token_hex(4)}"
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


def wait_for_chroma(url: str, *, timeout_s: float = 60) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            if httpx.get(f"{url}/api/v2/heartbeat", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("Chroma did not start")
        time.sleep(0.5)
