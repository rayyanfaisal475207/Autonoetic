"""Migration 0046_feedback_timing_stats on an existing database (MVP3 M3-15).

A fresh database is migrated to the revision before 0046 (read from the script), given a user
in Karachi with suggestion outcomes over three weeks (snoozes, a change of mind, a repeat) and a
suggestion about a goal, then upgraded:

* ``suggestion_acceptance`` is recounted without snoozes, and ``timing_feedback_stats`` and
  ``plan_suggestion_counts`` are filled, each by the rule the API and the nightly rebuild apply
  (``model.apply_suggestion_outcome``), so the first rebuild finds no drift;
* the new tables have RLS and their checks hold; ``reject``, ``not_now`` and ``rejected`` are
  accepted; deleting the goal deletes its counts.
"""

import secrets
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, make_url, pool, text
from sqlalchemy.exc import IntegrityError

from autonoetic.db.bootstrap import alembic_config
from autonoetic.feedback.model import FeedbackState, apply_suggestion_outcome

pytestmark = pytest.mark.integration

REVISION = "0046_feedback_timing_stats"
MONDAY = datetime(2026, 11, 30, 4, tzinfo=UTC)  # 09:00 in Karachi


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
    " body, why_now, score, components, status, due_at, delivered_at, updated_at, candidate_id)"
    " VALUES (gen_random_uuid(), :u, gen_random_uuid(), :r, gen_random_uuid()::text, 'sha256:x',"
    " 'Card', 'Card', 'Why now: soon.', 0.7, '{}'::jsonb, 'shown', now(), now(), now(), :c)"
    " RETURNING id"
)
EVENT = (
    "INSERT INTO feedback_events (id, user_id, client_event_id, target_type, target_id,"
    " feedback_type, handler_status, response, created_at) VALUES (gen_random_uuid(), :u, :k,"
    " 'suggestion', :t, :f, 'applied', '{}'::jsonb, :at)"
)


def _goal_card(conn: Connection, user: object) -> tuple[object, object]:
    """A goal and a suggestion whose need is about it."""
    run_sql = conn.execute
    run_sql(
        text(
            "INSERT INTO config_versions (id, content, content_hash, created_by, created_at)"
            " VALUES ('suggestion-0', '{}', 'sha256:0', 'test', now()) ON CONFLICT DO NOTHING"
        )
    )
    goal = run_sql(
        text(
            "INSERT INTO goals (id, user_id, title, goal_type, status, priority, origin,"
            " user_stated, created_at, updated_at) VALUES (gen_random_uuid(), :u, 'Thesis',"
            " 'one_off', 'draft', 'normal', 'user', true, now(), now()) RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    run = run_sql(
        text(
            "INSERT INTO agent_runs (id, user_id, workflow, trigger, config_version, status, steps,"
            " model_calls, limits, started_at, finished_at) VALUES (gen_random_uuid(), :u,"
            " 'suggestion', 'system', 'suggestion-0', 'succeeded', '[]', 0, '{}', now(), now())"
            " RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    need = run_sql(
        text(
            "INSERT INTO need_predictions (id, user_id, run_id, need_type, topic_key, state_hash,"
            " components, due_at, status, created_at, subject_refs) VALUES (gen_random_uuid(),"
            " :u, :r, 'goal_stalled', 'goal:t', 'sha256:g', '{}', now(), 'detected', now(),"
            " jsonb_build_array(jsonb_build_object('kind', 'goal', 'id', CAST(:g AS text))))"
            " RETURNING id"
        ),
        {"u": user, "r": run, "g": goal},
    ).scalar_one()
    candidate = run_sql(
        text(
            "INSERT INTO suggestion_candidates (id, user_id, run_id, need_id, score, components,"
            " status, created_at) VALUES (gen_random_uuid(), :u, :r, :n, 0.7, '{}', 'eligible',"
            " now()) RETURNING id"
        ),
        {"u": user, "r": run, "n": need},
    ).scalar_one()
    card = run_sql(text(SUGGESTION), {"u": user, "r": "goal_stalled", "c": candidate}).scalar_one()
    return goal, card


def test_existing_outcomes_are_recounted_into_their_own_aggregates(owner_url: str) -> None:
    config = alembic_config(owner_url)
    before_rev = ScriptDirectory.from_config(config).get_revision(REVISION).down_revision
    assert before_rev == "0044_suggestion_generator"
    command.upgrade(config, before_rev)
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            user = conn.execute(
                text(
                    "INSERT INTO users (id, email, display_name, timezone, data_class, created_at)"
                    " VALUES (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'Asia/Karachi',"
                    " 'synthetic', now()) RETURNING id"
                )
            ).scalar_one()
            prep, due = (
                conn.execute(text(SUGGESTION), {"u": user, "r": rule, "c": None}).scalar_one()
                for rule in ("meeting_prep_due", "deadline_at_risk")
            )
            goal, plan = _goal_card(conn, user)
            log = [  # (suggestion, outcome, hours after the first Monday 09:00 in Karachi)
                (prep, "snooze", 0),
                (prep, "snooze", 24 * 7),  # a repeat: stays where it was
                (prep, "accept", 24 * 7 + 1),
                (due, "dismiss", 2),
                (due, "snooze", 24 * 14 + 10),  # 19:00 in Karachi: bin 6
                (plan, "snooze", 5),
                (plan, "dismiss", 24 * 2),  # a change of mind: one dismissal, on day 3
            ]
            for i, (target, outcome, hours) in enumerate(log):
                conn.execute(
                    text(EVENT),
                    {
                        "u": user,
                        "k": f"k-{i}",
                        "t": target,
                        "f": outcome,
                        "at": MONDAY + timedelta(hours=hours),
                    },
                )

        command.upgrade(config, REVISION)

        expected = FeedbackState()
        rules = {prep: "meeting_prep_due", due: "deadline_at_risk", plan: "goal_stalled"}
        for target, outcome, hours in log:
            apply_suggestion_outcome(
                expected,
                target,
                rules[target],
                [goal] if target == plan else [],
                outcome,
                MONDAY + timedelta(hours=hours),
                "Asia/Karachi",
            )
        with engine.begin() as conn:

            def rows(sql: str) -> dict[tuple[object, ...], tuple[int, ...]]:
                found = conn.execute(text(sql), {"u": user}).all()
                return {tuple(r[:-1]): tuple(r[-1]) for r in found}

            acceptance = rows(
                "SELECT rule, week, ARRAY[accepted, rejected, dismissed]"
                " FROM suggestion_acceptance WHERE user_id = :u"
            )
            timing = rows(
                "SELECT rule, week, hour_bin, ARRAY[snoozed, not_now]"
                " FROM timing_feedback_stats WHERE user_id = :u"
            )
            counts = rows(
                "SELECT goal_id, day, ARRAY[accepted, rejected, dismissed, deferred]"
                " FROM plan_suggestion_counts WHERE user_id = :u"
            )
            assert acceptance == expected.acceptance
            assert timing == expected.timing
            assert counts == expected.plan
            assert expected.timing == {
                ("meeting_prep_due", MONDAY.date(), 3): (1, 0),
                ("deadline_at_risk", (MONDAY + timedelta(days=14)).date(), 6): (1, 0),
                ("goal_stalled", MONDAY.date(), 4): (1, 0),
            }
            assert expected.plan == {(goal, (MONDAY + timedelta(days=2)).date()): (0, 0, 1, 0)}
            for table in ("timing_feedback_stats", "plan_suggestion_counts"):
                assert conn.execute(
                    text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": table}
                ).scalar_one()
            # The new types and status are accepted.
            conn.execute(
                text(EVENT), {"u": user, "k": "new-1", "t": due, "f": "not_now", "at": MONDAY}
            )
            conn.execute(
                text(EVENT), {"u": user, "k": "new-2", "t": prep, "f": "reject", "at": MONDAY}
            )
            conn.execute(
                text("UPDATE suggestions SET status = 'rejected' WHERE id = :s"), {"s": due}
            )

        bad = (
            # a bin is one of eight; counts can't all be zero; a week is a Monday
            "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,"
            " updated_at) VALUES (:u, 'x', DATE '2026-11-30', 8, 1, 0, now())",
            "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,"
            " updated_at) VALUES (:u, 'x', DATE '2026-11-30', 1, 0, 0, now())",
            "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,"
            " updated_at) VALUES (:u, 'x', DATE '2026-12-01', 1, 1, 0, now())",
            "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, rejected,"
            " dismissed, updated_at) VALUES (:u, 'x', DATE '2026-11-30', 0, 0, 0, now())",
            # a count names a goal of its own user
            "INSERT INTO plan_suggestion_counts (user_id, goal_id, day, accepted, rejected,"
            " dismissed, deferred, updated_at) VALUES (:u, gen_random_uuid(), DATE '2026-11-30',"
            " 1, 0, 0, 0, now())",
        )
        for statement in bad:
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(statement), {"u": user})
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM goals WHERE id = :g"), {"g": goal})
            assert (
                conn.execute(text("SELECT count(*) FROM plan_suggestion_counts")).scalar_one() == 0
            )
    finally:
        engine.dispose()
