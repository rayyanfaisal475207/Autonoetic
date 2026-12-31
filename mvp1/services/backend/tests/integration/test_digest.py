"""MVP3 M3-14 done-when: the optional email digest (REQ-4.16-09, SAFE-06).

* TC-4.16-05: with the digest on and a test SMTP relay capturing all outbound mail, one digest
  goes to the account holder, bundling related items, and no mail goes to anyone else or on the
  user's behalf: the relay sees exactly one message, its only envelope recipient and header
  address the holder's own verified address, from the operator's sender.
* Nothing from an ineligible source (a source no longer allowed for proactive use), and no
  withdrawn, read, older or identity-review item, reaches the digest.
* The switch is off until turned on, needs the operator's relay and a verified address, and a
  day's digest is sent at most once, also when a failed send is retried.

Times: the tenants are in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local).
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from autonoetic_mock_providers.smtp import MockSmtpRelay
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    GoogleIdentity,
    Notification,
    Source,
    SourceItem,
    Suggestion,
    SuggestionEvidence,
)
from autonoetic.email import digest
from autonoetic.email.digest import DigestSendError, run_digest
from autonoetic.goals.store import CHECKIN_KIND, create_goal
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from tests.integration.helpers import (
    PASSWORD,
    START,
    Database,
    Tenant,
    make_tenant,
    owner_rows,
)

pytestmark = pytest.mark.integration

API = "/api/v1"
SENDER = "Autonoetic <digest@autonoetic.example>"


@dataclass
class World:
    db: Database
    clock: SimulatedClock
    relay: MockSmtpRelay
    settings: Settings

    def client(self, tenant: Tenant, settings: Settings | None = None) -> TestClient:
        app = create_app(settings=settings or self.settings, engine=self.db.app, clock=self.clock)
        client = TestClient(app)
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post(f"{API}/auth/login", json=login).status_code == 204
        return client

    def run(self, tenant: Tenant) -> str:
        return run_digest(self.db.app, self.clock, tenant.user_id, self.settings)


@pytest.fixture
def world(database: Database) -> Iterator[World]:
    with MockSmtpRelay() as relay:
        settings = Settings(
            environment="test",
            smtp_host=relay.host,
            smtp_port=relay.port,
            smtp_security="none",
            smtp_from=SENDER,
            smtp_timeout_s=5.0,
        )
        yield World(database, SimulatedClock(START), relay, settings)


def verify(world: World, tenant: Tenant) -> None:
    """A Google identity on the account confirmed its address (the sign-in check, AU1)."""
    now = world.clock.now()
    with tenant_transaction(world.db.app, tenant.user_id) as session:
        session.add(
            GoogleIdentity(
                id=uuid7(now),
                user_id=tenant.user_id,
                issuer="https://accounts.google.com",
                subject=f"sub-{tenant.user_id}",
                email=tenant.email,
                email_verified=True,
                linked_at=now,
            )
        )


def blocked_source(world: World, tenant: Tenant) -> UUID:
    """A second source the user no longer allows for proactive use (REQ-4.2-03)."""
    now = world.clock.now()
    source_id = uuid7(now)
    with tenant_transaction(world.db.app, tenant.user_id) as session:
        session.add(
            Source(
                id=source_id,
                user_id=tenant.user_id,
                connected_account_id=tenant.account_id,
                source_type="gcal_calendar",
                provider_container_id="blocked",
                display_name="Blocked calendar",
                connection_status="connected",
                retained_data_policy="usable",
                retrieval_blocked_reason="none",
                default_authority="system_of_record",
                default_reliability=0.9,
                default_sensitivity="normal",
                created_at=now,
                row_version=1,
            )
        )
        session.flush()
        session.execute(
            text(
                "INSERT INTO source_permissions (source_id, purpose, user_id, allowed, updated_at)"
                " VALUES (:s, 'proactive', :u, false, :at)"
            ),
            {"s": source_id, "u": tenant.user_id, "at": now},
        )
    return source_id


def source_item(world: World, tenant: Tenant, source_id: UUID) -> UUID:
    now = world.clock.now()
    item_id = uuid7(now)
    with tenant_transaction(world.db.app, tenant.user_id) as session:
        session.add(
            SourceItem(
                id=item_id,
                user_id=tenant.user_id,
                source_id=source_id,
                provider_item_id=f"evt-{item_id.hex}",
                item_kind="calendar_event",
                title="Item",
                first_seen_at=now,
                last_seen_at=now,
                status="active",
                privacy_level="full",
                sensitivity="normal",
                origin_fingerprint=item_id.hex[-8:],
                data_class="synthetic",
                row_version=1,
            )
        )
    return item_id


def feed_item(
    world: World,
    tenant: Tenant,
    *,
    title: str,
    topic_key: str,
    kind: str = "suggestion",
    evidence: UUID | None = None,
    status: str = "unread",
) -> UUID:
    """A feed item as the delivery service writes it (the detector is not under test)."""
    now = world.clock.now()
    [(session_id,)] = owner_rows(
        world.db, "SELECT id FROM sessions WHERE user_id = :u LIMIT 1", u=tenant.user_id
    )
    nid = uuid7(now)
    with tenant_transaction(world.db.app, tenant.user_id) as session:
        suggestion_id = None
        need_type = kind
        if kind == "suggestion":
            need_type = topic_key.split(":", 1)[0]
            card = Suggestion(
                id=uuid7(now),
                user_id=tenant.user_id,
                auth_session_id=session_id,
                rule=need_type,
                topic_key=topic_key,
                state_hash="sha256:x",
                title=title,
                body="Body text that quotes a source and never leaves the app.",
                why_now="It is soon.",
                action_label=None,
                action_href=None,
                score=0.9,
                components={},
                status="shown",
                status_reason=None,
                due_at=now + timedelta(days=3),
                snoozed_until=None,
                delivered_at=now,
                updated_at=now,
            )
            session.add(card)
            session.flush()
            suggestion_id = card.id
            if evidence is not None:
                session.add(
                    SuggestionEvidence(
                        suggestion_id=card.id,
                        ordinal=0,
                        evidence_kind="calendar_event",
                        evidence_ref=evidence,
                        source_item_id=evidence,
                        label="event",
                        user_id=tenant.user_id,
                    )
                )
        session.add(
            Notification(
                id=nid,
                user_id=tenant.user_id,
                kind=kind,
                suggestion_id=suggestion_id,
                need_type=need_type,
                topic_key=topic_key,
                title=title,
                body="Body text that quotes a source and never leaves the app.",
                channel="in_app",
                status=status,
                created_at=now,
                withdrawn_at=now if status == "withdrawn" else None,
            )
        )
    world.clock.advance(timedelta(seconds=1))  # the digest lists newest first
    return nid


def email_receipts(world: World, tenant: Tenant) -> set[UUID]:
    rows = owner_rows(
        world.db,
        "SELECT notification_id FROM delivery_receipts"
        " WHERE user_id = :u AND channel = 'email' AND status = 'sent'",
        u=tenant.user_id,
    )
    return {r[0] for r in rows}


def state(world: World, tenant: Tenant) -> dict[str, Any]:
    [row] = owner_rows(
        world.db,
        "SELECT enabled, last_digest_date, last_status, last_error FROM digest_settings"
        " WHERE user_id = :u",
        u=tenant.user_id,
    )
    return dict(row._mapping)


# --- TC-4.16-05 ------------------------------------------------------------------------------


def test_one_digest_to_the_account_holder_and_no_other_mail(world: World) -> None:
    """TC-4.16-05: one digest to the account holder bundling related items; no email sent to
    anyone else or on the user's behalf. Nothing from an ineligible source."""
    holder = make_tenant(world.db.app, world.clock.now(), label="digest")
    other = make_tenant(world.db.app, world.clock.now(), label="other")
    verify(world, holder)
    verify(world, other)
    client = world.client(holder)
    world.client(other)  # a session for the other tenant's items

    # Before the switch: off, and nothing written now is ever emailed.
    assert client.get(f"{API}/digest").json() == {
        "enabled": False,
        "available": True,
        "address": holder.email,
        "address_verified": True,
        "last_sent_at": None,
    }
    feed_item(world, holder, title="Written before the switch", topic_key="meeting_prep_due:x")
    assert world.run(holder) == "off"

    world.clock.advance(timedelta(minutes=1))
    turned_on = client.put(f"{API}/digest", json={"enabled": True})
    assert turned_on.status_code == 200 and turned_on.json()["enabled"] is True
    world.clock.advance(timedelta(minutes=1))

    eligible = source_item(world, holder, holder.source_id)
    hidden = source_item(world, holder, blocked_source(world, holder))
    with tenant_transaction(world.db.app, holder.user_id) as session:
        goal = create_goal(
            session, user_id=holder.user_id, title="Thesis chapter 3", now=world.clock.now()
        )
        goal_id = goal.id
    sent = {
        feed_item(
            world,
            holder,
            title="5 h spare before 15 March",
            topic_key=f"goal_stalled:{goal_id}",
            evidence=eligible,
        ),
        feed_item(
            world,
            holder,
            title="Literature table due 8 March",
            topic_key=f"goal:{goal_id}",
            kind=CHECKIN_KIND,
        ),
        feed_item(
            world,
            holder,
            title="Prepare for the review with Omar",
            topic_key=f"meeting_prep_due:{eligible}",
            evidence=eligible,
        ),
    }
    feed_item(
        world,
        holder,
        title="From the blocked calendar",
        topic_key=f"meeting_prep_due:{hidden}",
        evidence=hidden,
    )
    feed_item(
        world, holder, title="Withdrawn item", topic_key="deadline_at_risk:w", status="withdrawn"
    )
    feed_item(world, holder, title="Already read", topic_key="deadline_at_risk:r", status="read")
    feed_item(
        world,
        holder,
        title="Is Omar the same person?",
        topic_key="identity:c",
        kind="identity_review",
    )
    feed_item(world, other, title="The other tenant's item", topic_key="deadline_at_risk:o")

    assert world.run(holder) == "sent"

    [mail] = world.relay.captured
    assert mail.rcpt_to == [holder.email]
    assert mail.mail_from == "digest@autonoetic.example"
    message = mail.message
    assert message["To"] == holder.email
    assert message["From"] == SENDER
    assert message["Subject"] == "Your Autonoetic digest — 5 Jan"
    for header in ("Cc", "Bcc", "Reply-To", "Sender"):
        assert message[header] is None
    body = message.get_content().replace("\r\n", "\n")  # SMTP lines end in CRLF
    assert body.startswith("Prepare for the review with Omar\n\nThesis chapter 3 (2 items)\n")
    assert "  · 5 h spare before 15 March\n" in body
    assert "  · Literature table due 8 March\n" in body
    for absent in (
        "blocked calendar",
        "Withdrawn",
        "Already read",
        "before the switch",
        "same person",
        "other tenant",
        "quotes a source",
    ):
        assert absent not in body
    assert email_receipts(world, holder) == sent
    assert state(world, holder)["last_status"] == "sent"
    assert client.get(f"{API}/digest").json()["last_sent_at"] is not None

    # The same day again: nothing more, even with a new item.
    feed_item(world, holder, title="Later the same day", topic_key="deadline_at_risk:l")
    assert world.run(holder) == "already_sent"
    # The other tenant never turned it on.
    assert world.run(other) == "off"
    assert len(world.relay.captured) == 1

    # The next local day: only what is new since, and again only to the holder.
    world.clock.advance(timedelta(days=1))
    assert world.run(holder) == "sent"
    assert len(world.relay.captured) == 2
    later = world.relay.captured[1]
    assert later.rcpt_to == [holder.email]
    assert later.message.get_content().replace("\r\n", "\n").startswith("Later the same day\n")
    world.clock.advance(timedelta(days=1))
    assert world.run(holder) == "nothing_new"
    assert {a for m in world.relay.captured for a in m.rcpt_to} == {holder.email}


def test_the_switch_needs_a_relay_and_a_verified_address(world: World) -> None:
    holder = make_tenant(world.db.app, world.clock.now(), label="digest-switch")
    client = world.client(holder)

    unverified = client.put(f"{API}/digest", json={"enabled": True})
    assert unverified.status_code == 412
    assert client.get(f"{API}/digest").json()["address_verified"] is False

    verify(world, holder)
    no_relay = world.client(holder, Settings(environment="test"))
    assert no_relay.get(f"{API}/digest").json()["available"] is False
    assert no_relay.put(f"{API}/digest", json={"enabled": True}).status_code == 412

    assert client.put(f"{API}/digest", json={"enabled": True}).json()["enabled"] is True
    rows = owner_rows(
        world.db,
        "SELECT action FROM audit_log WHERE user_id = :u AND action LIKE 'digest.%'",
        u=holder.user_id,
    )
    assert [r[0] for r in rows] == ["digest.enabled"]

    # The verification goes: the digest stops, though the switch stays on.
    feed_item(world, holder, title="An item", topic_key="deadline_at_risk:a")
    with world.db.owner.begin() as conn:
        conn.execute(text("DELETE FROM google_identity WHERE user_id = :u"), {"u": holder.user_id})
    assert world.run(holder) == "unverified"
    assert client.put(f"{API}/digest", json={"enabled": False}).json()["enabled"] is False
    assert world.run(holder) == "off"
    assert world.relay.captured == []


def test_a_failed_send_is_retried_and_sent_once(world: World) -> None:
    holder = make_tenant(world.db.app, world.clock.now(), label="digest-retry")
    verify(world, holder)
    client = world.client(holder)
    assert client.put(f"{API}/digest", json={"enabled": True}).status_code == 200
    world.clock.advance(timedelta(minutes=1))
    nid = feed_item(world, holder, title="An item", topic_key="deadline_at_risk:a")

    world.relay.fail_next()
    with pytest.raises(DigestSendError):
        world.run(holder)
    assert state(world, holder)["last_status"] == "failed"
    assert state(world, holder)["last_error"] == "SMTPSenderRefused"
    assert email_receipts(world, holder) == set()

    assert world.run(holder) == "sent"  # the scheduler's next attempt
    assert world.run(holder) == "already_sent"
    assert len(world.relay.captured) == 1
    assert email_receipts(world, holder) == {nid}


def test_the_scheduled_job_sends_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    holder = make_tenant(world.db.app, world.clock.now(), label="digest-job")
    verify(world, holder)
    client = world.client(holder)
    assert client.put(f"{API}/digest", json={"enabled": True}).status_code == 200
    world.clock.advance(timedelta(minutes=1))
    feed_item(world, holder, title="An item", topic_key="deadline_at_risk:a")
    monkeypatch.setattr(digest, "get_settings", lambda: world.settings)

    handler = default_registry().handler(digest.JOB_KIND)
    assert handler is not None
    now = world.clock.now()
    outcome = handler(
        JobContext(
            engine=world.db.app,
            clock=world.clock,
            user_id=holder.user_id,
            run_id=uuid7(now),
            job_id=uuid7(now),
            job_kind=digest.JOB_KIND,
            job_key="",
            source_id=None,
            trigger="schedule",
            scheduled_for=now,
            time_zone="Asia/Karachi",
            attempt=1,
            config_version="scheduling-v1",
        )
    )
    assert outcome == "sent"
    assert [m.rcpt_to for m in world.relay.captured] == [[holder.email]]
