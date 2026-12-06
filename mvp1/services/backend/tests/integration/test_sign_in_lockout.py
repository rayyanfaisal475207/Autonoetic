"""MC1: sign-in lockout (SRS REQ-4.1-05) and sliding session expiry (SRS REQ-4.1-04)."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.auth.service import LockoutPolicy, login
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

TTL = timedelta(days=14)
POLICY = LockoutPolicy(max_failures=10, window=timedelta(minutes=15), lock=timedelta(minutes=15))
WRONG = "not the right password"


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="lockout")


def _fail(database: Database, email: str, times: int, *, at: datetime = START) -> None:
    for _ in range(times):
        assert login(database.app, email, WRONG, now=at, ttl=TTL, lockout=POLICY) is None


def _audit(database: Database, tenant: Tenant, action: str) -> int:
    return int(
        owner_rows(
            database,
            "SELECT count(*) FROM audit_log WHERE user_id = :u AND action = :a",
            u=tenant.user_id,
            a=action,
        )[0][0]
    )


def test_ten_failures_lock_the_account_even_for_the_right_password(
    database: Database, tenant: Tenant
) -> None:
    _fail(database, tenant.email, 9)
    assert login(database.app, tenant.email, PASSWORD, now=START, ttl=TTL, lockout=POLICY)
    # the success cleared the counter: nine more failures do not lock
    _fail(database, tenant.email, 9)
    assert _audit(database, tenant, "account.locked") == 0
    _fail(database, tenant.email, 1)  # the tenth inside the window
    assert _audit(database, tenant, "account.locked") == 1
    assert login(database.app, tenant.email, PASSWORD, now=START, ttl=TTL, lockout=POLICY) is None
    # further failures while locked neither extend the lock nor audit again
    _fail(database, tenant.email, 5, at=START + timedelta(minutes=10))
    assert _audit(database, tenant, "account.locked") == 1
    later = START + timedelta(minutes=15)
    assert login(database.app, tenant.email, PASSWORD, now=later, ttl=TTL, lockout=POLICY)


def test_failures_outside_the_window_do_not_add_up(database: Database, tenant: Tenant) -> None:
    _fail(database, tenant.email, 9)
    _fail(database, tenant.email, 9, at=START + timedelta(minutes=16))
    assert _audit(database, tenant, "account.locked") == 0
    assert login(
        database.app,
        tenant.email,
        PASSWORD,
        now=START + timedelta(minutes=16),
        ttl=TTL,
        lockout=POLICY,
    )


def test_unknown_email_changes_nothing(database: Database) -> None:
    before = owner_rows(database, "SELECT count(*) FROM audit_log")[0][0]
    _fail(database, "nobody-here@example.edu", 12)
    assert owner_rows(database, "SELECT count(*) FROM audit_log")[0][0] == before


def test_the_api_answers_a_locked_account_like_a_wrong_password(
    database: Database, tenant: Tenant
) -> None:
    settings = Settings(environment="test", login_max_failures=3)
    with TestClient(
        create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    ) as client:
        for _ in range(3):
            wrong = client.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": WRONG}
            )
            assert wrong.status_code == 401
        locked = client.post(
            "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
        )
        unknown = client.post(
            "/api/v1/auth/login", json={"email": "ghost@example.edu", "password": PASSWORD}
        )
    assert locked.status_code == unknown.status_code == 401
    assert locked.json()["detail"] == unknown.json()["detail"] == wrong.json()["detail"]


def test_the_api_cannot_read_the_lockout_counters(database: Database) -> None:
    with database.app.connect() as conn, pytest.raises(Exception, match="permission denied"):
        conn.execute(text("SELECT failed_attempts, locked_until FROM auth_identities"))


def test_each_request_slides_the_session_and_renews_the_cookie(
    database: Database, tenant: Tenant
) -> None:
    clock = SimulatedClock(START)
    settings = Settings(environment="test")
    with TestClient(create_app(settings=settings, engine=database.app, clock=clock)) as client:
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        clock.advance(timedelta(days=10))
        me = client.get("/api/v1/me")
        assert me.status_code == 200
        assert "max-age=1209600" in me.headers["set-cookie"].lower()
        clock.advance(timedelta(days=10))  # 20 days after sign-in, 10 after the last use
        assert client.get("/api/v1/me").status_code == 200
        clock.advance(timedelta(days=15))  # 15 days without use
        assert client.get("/api/v1/me").status_code == 401
