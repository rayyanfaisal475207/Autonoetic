"""Migration 0037_feedback_undo_stats on an existing database (MVP2 10).

A fresh database is migrated to the revision before 0037 (read from the script), given a user
with suggestion outcomes over three weeks (a change of mind and a repeat included) and a
rating, then upgraded:

* the acceptance statistics of the existing outcomes are filled by the same rule the API and
  the nightly rebuild apply (``model.apply_outcome``), so the first rebuild finds no drift;
* ``suggestion_acceptance`` has RLS and its checks hold;
* an undo must name a rating of its own user, once.
"""

import secrets
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, make_url, pool, text
from sqlalchemy.exc import IntegrityError

from autonoetic.db.bootstrap import alembic_config
from autonoetic.feedback.model import FeedbackState, apply_outcome, week_of

pytestmark = pytest.mark.integration

REVISION = "0037_feedback_undo_stats"
MONDAY = datetime(2026, 11, 30, 10, tzinfo=UTC)


@pytest.fixture
def owner_url(server_owner_url: str) -> Iterator[str]:
    name = f"autonoetic_mig_{secrets.token_hex(4)}"
    admin = create_engine(server_owner_url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(server_owner_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


SUGGESTION = (
    "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key, state_hash, title,"
    " body, why_now, score, components, status, due_at, delivered_at, updated_at) VALUES"
    " (gen_random_uuid(), :u, gen_random_uuid(), :r, gen_random_uuid()::text, 'sha256:x', 'Card',"
    " 'Card', 'Why now: soon.', 0.7, '{}'::jsonb, 'shown', now(), now(), now()) RETURNING id"
)
EVENT = (
    "INSERT INTO feedback_events (id, user_id, client_event_id, target_type, target_id,"
    " feedback_type, handler_status, response, created_at) VALUES (gen_random_uuid(), :u, :k,"
    " :tt, :t, :f, 'applied', '{}'::jsonb, :at) RETURNING id"
)


def test_existing_outcomes_are_counted_and_undo_checks_hold(owner_url: str) -> None:
    config = alembic_config(owner_url)
    before_rev = ScriptDirectory.from_config(config).get_revision(REVISION).down_revision
    assert before_rev == "0036_feedback_rerank"
    command.upgrade(config, before_rev)
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            user = conn.execute(
                text(
                    "INSERT INTO users (id, email, display_name, data_class, created_at) VALUES"
                    " (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'synthetic', now())"
                    " RETURNING id"
                )
            ).scalar_one()
            prep, other, due = (
                conn.execute(text(SUGGESTION), {"u": user, "r": rule}).scalar_one()
                for rule in ("meeting_prep_due", "meeting_prep_due", "deadline_at_risk")
            )
            week = 7 * 24 * 3600
            log = [  # (suggestion, outcome, seconds after the first Monday)
                (prep, "snooze", 0),
                (prep, "snooze", week),  # a repeat: stays in the first week
                (other, "dismiss", 3600),
                (due, "accept", week),
                (due, "dismiss", 2 * week),  # a change of mind: moves to the third week
                (other, "accept", 2 * week + 60),
            ]
            for i, (target, outcome, at) in enumerate(log):
                conn.execute(
                    text(EVENT),
                    {
                        "u": user,
                        "k": f"k-{i}",
                        "tt": "suggestion",
                        "t": target,
                        "f": outcome,
                        "at": datetime.fromtimestamp(MONDAY.timestamp() + at, UTC),
                    },
                )
            rating = conn.execute(
                text(EVENT),
                {
                    "u": user,
                    "k": "rating",
                    "tt": "message",
                    "t": prep,
                    "f": "relevant",
                    "at": MONDAY,
                },
            ).scalar_one()

        command.upgrade(config, REVISION)

        expected = FeedbackState()
        rules = {prep: "meeting_prep_due", other: "meeting_prep_due", due: "deadline_at_risk"}
        for target, outcome, at in log:
            moment = datetime.fromtimestamp(MONDAY.timestamp() + at, UTC)
            apply_outcome(expected, target, rules[target], outcome, week_of(moment))
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT rule, week, accepted, snoozed, dismissed FROM suggestion_acceptance"
                    " WHERE user_id = :u"
                ),
                {"u": user},
            ).all()
            assert {(r, w): (a, s, d) for r, w, a, s, d in rows} == expected.acceptance
            assert expected.acceptance == {
                ("meeting_prep_due", date(2026, 11, 30)): (0, 1, 0),
                ("meeting_prep_due", date(2026, 12, 14)): (1, 0, 0),
                ("deadline_at_risk", date(2026, 12, 14)): (0, 0, 1),
            }
            assert conn.execute(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = 'suggestion_acceptance'")
            ).scalar_one()
            assert conn.execute(text("SELECT count(*) FROM feedback_events")).scalar_one() == 7

        bad = (
            # the week must be a Monday; counts can't all be zero
            (
                "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, snoozed,"
                " dismissed, updated_at) VALUES (:u, 'x', DATE '2026-12-01', 1, 0, 0, now())",
                {"u": user},
            ),
            (
                "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, snoozed,"
                " dismissed, updated_at) VALUES (:u, 'x', DATE '2026-11-30', 0, 0, 0, now())",
                {"u": user},
            ),
            # an undo names a rating; nothing else does; one undo per rating
            (EVENT, {"u": user, "k": "u-1", "tt": "message", "t": prep, "f": "undo", "at": MONDAY}),
            (
                EVENT.replace("created_at)", "created_at, undoes)").replace(":at)", ":at, :r)"),
                {
                    "u": user,
                    "k": "u-2",
                    "tt": "message",
                    "t": prep,
                    "f": "relevant",
                    "at": MONDAY,
                    "r": rating,
                },
            ),
        )
        for statement, params in bad:
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(statement), params)
        undo = EVENT.replace("created_at)", "created_at, undoes)").replace(":at)", ":at, :r)")
        with engine.begin() as conn:
            conn.execute(
                text(undo),
                {
                    "u": user,
                    "k": "u-3",
                    "tt": "message",
                    "t": prep,
                    "f": "undo",
                    "at": MONDAY,
                    "r": rating,
                },
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text(undo),
                {
                    "u": user,
                    "k": "u-4",
                    "tt": "message",
                    "t": prep,
                    "f": "undo",
                    "at": MONDAY,
                    "r": rating,
                },
            )
    finally:
        engine.dispose()
