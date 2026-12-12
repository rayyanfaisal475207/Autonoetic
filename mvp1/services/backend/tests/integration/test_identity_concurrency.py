"""Per-user serialization of identity resolution (MVP2 1, R3; ``identity.lock``).

Two workers resolving the same new person at the same moment (a calendar sync and a Gmail
sync, each in its own transaction) must not create the person twice. The first holds the
user's identity lock until it commits; the second waits, then sees the first's alias and links
to it. Another user's resolution never waits.
"""

import threading
from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.identity.lock import lock_identity
from autonoetic.identity.resolver import intake_item
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows
from tests.integration.identity_helpers import item, observe, source

pytestmark = pytest.mark.integration

NAME, EMAIL = "Nadia Rahman", "nadia.rahman@example.edu"
WAIT = 10.0  # seconds: the longest any step of these tests may take


def _item_of(session: Session, tenant: Tenant, kind: str) -> UUID:
    """A calendar event (the tenant's calendar) or an uploaded ``.eml`` (an upload source)."""
    if kind == "calendar_event":
        return item(session, tenant.user_id, tenant.source_id, START, kind)
    uploads = source(session, tenant.user_id, "upload", START)
    return item(session, tenant.user_id, uploads, START, "upload")


def _observed_item(
    database: Database, tenant: Tenant, kind: str, *, name: str = NAME, email: str = EMAIL
) -> UUID:
    """A committed item whose only observation is the same new person."""
    with tenant_transaction(database.app, tenant.user_id) as session:
        item_id = _item_of(session, tenant, kind)
        observe(session, tenant.user_id, item_id, START, name=name, email=email,
                role="attendee" if kind == "calendar_event" else "sender")  # fmt: skip
    return item_id


class Worker(threading.Thread):
    """Resolves one item in its own transaction; ``hold`` keeps it open before the commit."""

    def __init__(
        self, database: Database, tenant: Tenant, item_id: UUID, *, hold: threading.Event | None
    ) -> None:
        super().__init__(daemon=True)
        self.database, self.tenant, self.item_id, self.hold = database, tenant, item_id, hold
        self.resolved = threading.Event()  # intake_item returned (still inside the transaction)
        self.done = threading.Event()  # committed
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            now = START + timedelta(minutes=1)
            with tenant_transaction(self.database.app, self.tenant.user_id) as session:
                intake_item(session, self.tenant.user_id, self.item_id, now)
                self.resolved.set()
                if self.hold is not None:
                    assert self.hold.wait(WAIT)  # noqa: S101 - the test releases it
        except BaseException as exc:  # pragma: no cover - reported by the test
            self.error = exc
        finally:
            self.done.set()


def _entities_holding(database: Database, tenant: Tenant) -> list[UUID]:
    rows = owner_rows(
        database,
        "SELECT DISTINCT a.entity_id FROM entity_aliases a JOIN entities e ON e.id = a.entity_id"
        " WHERE a.user_id = :u AND a.alias_type = 'email' AND a.value_normalized = :e"
        " AND e.status = 'active'",
        u=tenant.user_id,
        e=EMAIL,
    )
    return [r.entity_id for r in rows]


def _decisions(database: Database, tenant: Tenant) -> list[tuple[str, str]]:
    rows = owner_rows(
        database,
        "SELECT decision, reason_code FROM identity_decisions WHERE user_id = :u"
        " ORDER BY created_at, id",
        u=tenant.user_id,
    )
    return [(r.decision, r.reason_code) for r in rows]


def _join(*workers: Worker) -> None:
    for worker in workers:
        worker.join(WAIT)
        assert not worker.is_alive()
        if worker.error is not None:
            raise worker.error


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="idn-lock")


def test_two_concurrent_resolutions_of_a_new_person_create_it_once(
    database: Database, tenant: Tenant
) -> None:
    invite = _observed_item(database, tenant, "calendar_event")
    message = _observed_item(database, tenant, "upload")
    release = threading.Event()
    first = Worker(database, tenant, invite, hold=release)
    second = Worker(database, tenant, message, hold=None)

    first.start()
    assert first.resolved.wait(WAIT)  # created the person; its transaction is still open
    second.start()
    # The second resolution waits on the user's identity lock: without it, it would find no
    # one holding the address (the first's alias is not committed) and create the person too.
    assert not second.done.wait(1.0)
    assert not second.resolved.is_set()
    release.set()
    _join(first, second)

    holders = _entities_holding(database, tenant)
    assert len(holders) == 1
    # One creation. The second resolution linked by the exact address; it records no "link"
    # decision because the person's cluster already knew both the name and the address.
    assert _decisions(database, tenant) == [("create", "NO_CANDIDATE")]
    items = owner_rows(
        database,
        "SELECT source_item_id, entity_id FROM entity_aliases WHERE user_id = :u"
        " AND alias_type = 'email' ORDER BY source_item_id",
        u=tenant.user_id,
    )
    assert {r.source_item_id for r in items} == {invite, message}
    assert {r.entity_id for r in items} == set(holders)
    pairs = owner_rows(
        database, "SELECT count(*) AS n FROM identity_candidates WHERE user_id = :u",
        u=tenant.user_id,
    )  # fmt: skip
    assert pairs[0].n == 0  # nothing for the user to review: there was only ever one person


def test_racing_resolutions_with_no_hold_still_give_one_person(
    database: Database, tenant: Tenant
) -> None:
    """Both workers start together, several times over: always one entity per address."""
    for round_no in range(4):
        email = f"racer{round_no}@example.edu"
        ids = [
            _observed_item(database, tenant, kind, name=f"Racer {round_no}", email=email)
            for kind in ("calendar_event", "upload")
        ]
        gate = threading.Barrier(2)

        def run(item_id: UUID, gate: threading.Barrier = gate) -> Callable[[], None]:
            def body() -> None:
                gate.wait(WAIT)
                with tenant_transaction(database.app, tenant.user_id) as session:
                    intake_item(session, tenant.user_id, item_id, START + timedelta(minutes=1))

            return body

        threads = [threading.Thread(target=run(i), daemon=True) for i in ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(WAIT)
            assert not thread.is_alive()
        holders = owner_rows(
            database,
            "SELECT count(DISTINCT entity_id) AS n FROM entity_aliases"
            " WHERE user_id = :u AND alias_type = 'email' AND value_normalized = :e",
            u=tenant.user_id,
            e=email,
        )
        assert holders[0].n == 1, f"round {round_no}: the same person was created twice"


def test_another_users_resolution_does_not_wait(database: Database, tenant: Tenant) -> None:
    other = make_tenant(database.app, START, label="idn-lock-other")
    mine = _observed_item(database, tenant, "calendar_event")
    theirs = _observed_item(database, other, "calendar_event")
    release = threading.Event()
    first = Worker(database, tenant, mine, hold=release)
    first.start()
    assert first.resolved.wait(WAIT)
    second = Worker(database, other, theirs, hold=None)
    second.start()
    try:
        assert second.done.wait(WAIT)  # never blocked by the first user's lock
    finally:
        release.set()
        _join(first, second)
    assert len(_entities_holding(database, tenant)) == 1
    assert len(_entities_holding(database, other)) == 1


def test_the_lock_is_held_until_the_transaction_ends(database: Database, tenant: Tenant) -> None:
    """A merge or a deletion waits for an open resolution the same way: the lock is the
    transaction's, taken by every identity writer, and released at commit or rollback."""
    probe = "SELECT pg_try_advisory_xact_lock(CAST(:k AS integer), hashtext(:u))"
    from autonoetic.identity.lock import IDENTITY_LOCK_CLASS

    params = {"k": IDENTITY_LOCK_CLASS, "u": str(tenant.user_id)}
    with tenant_transaction(database.app, tenant.user_id) as session:
        lock_identity(session, tenant.user_id)
        lock_identity(session, tenant.user_id)  # re-entrant within one transaction
        with database.owner.connect() as other:
            assert other.execute(text(probe), params).scalar() is False
            other.rollback()
    with database.owner.connect() as other:
        assert other.execute(text(probe), params).scalar() is True  # released at commit
        other.rollback()
