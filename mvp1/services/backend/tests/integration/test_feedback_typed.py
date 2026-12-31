"""MVP3 M3-15: typed feedback handlers through the API (REQ-4.17-02, -03, -06; REQ-4.13-14;
TC-4.17-02, TC-4.17-05).

* **TC-4.17-02**, table-driven over every feedback type the API takes: each event is submitted
  and every subsystem is inspected before and after (facts, need labels, retrieval weights,
  trust, acceptance statistics, the Timing Engine's statistics, plan-suggestion counts and the
  suggestion itself). Each type changes exactly its designated subsystems: timing feedback
  (snooze, not now) only the timing statistics, accept and reject only the acceptance
  statistics, and on a suggestion about a goal also that goal's plan-suggestion counts; none of
  them a fact, a need label or a weight.
* R2 (REQ-4.17-02): ``save`` on a fact, ``ignore`` and the action outcomes (``acted``,
  ``completed``, ``not_completed``) on a suggestion are in the table too.
* **TC-4.17-05** for the new aggregates: the timing statistics and plan-suggestion counts are
  rebuilt nightly from the feedback events and compared with the live rows; a tampered,
  missing or orphaned row is logged and repaired. A change of the user's zone after the
  feedback does not move a bin: the zone it was given in is kept with the event.
"""

import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.feedback.plan_counts import plan_deferrals
from autonoetic.feedback.store import (
    FeedbackReconciler,
    embedder_questions,
    rebuild_and_compare,
)
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_answers import (  # noqa: F401 - fixtures
    Answers,
    answers,
    ask,
    chat,
)
from tests.integration.test_feedback_rerank import QUESTION, card, feedback, setup
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    pipe,
    script,
    tenant,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

# Every subsystem a feedback event could touch, by the tables that hold it.
SUBSYSTEMS: dict[str, tuple[str, ...]] = {
    "facts": ("facts", "fact_versions"),
    "need_labels": ("need_predictions", "suggestion_candidates"),
    "weights": ("query_signatures", "query_signature_examples", "retrieval_feedback_weights"),
    "trust": ("explanation_trust",),
    "acceptance": ("suggestion_acceptance",),
    "timing": ("timing_feedback_stats",),
    "plan": ("plan_suggestion_counts",),
    "suggestion": ("suggestions",),
    "behaviour": ("activity_events",),
}


def snapshot(pipe: Pipeline, tenant: Tenant) -> dict[str, str]:
    """Each subsystem's rows, as one digest per subsystem."""
    out: dict[str, str] = {}
    for name, tables in SUBSYSTEMS.items():
        digests = [
            owner_rows(
                pipe.db,
                f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), ''))"
                f" FROM {table} t WHERE t.user_id = :u",
                u=tenant.user_id,
            )[0][0]
            for table in tables
        ]
        out[name] = ",".join(digests)
    return out


def goal(chat: TestClient) -> str:
    response = chat.post("/api/v1/goals", json={"title": "Finish the CS-401 project"})
    assert response.status_code == 201, response.text
    return str(response.json()["goal"]["goal_id"])


def plan_card(pipe: Pipeline, tenant: Tenant, goal_id: str, kind: str = "goal") -> str:
    """A shown suggestion whose need is about the goal (or a milestone of it), written
    directly: need, candidate and card, as a detection pass would leave them."""
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO config_versions (id, content, content_hash, created_by, created_at)"
                " VALUES ('suggestion-0', '{}', 'sha256:0', 'test', now())"
                " ON CONFLICT (id) DO NOTHING"
            )
        )
        run = conn.execute(
            text(
                "INSERT INTO agent_runs (id, user_id, workflow, trigger, config_version, status,"
                " steps, model_calls, limits, started_at, finished_at) VALUES"
                " (gen_random_uuid(), :u, 'suggestion', 'system', 'suggestion-0', 'succeeded',"
                " '[]', 0, '{}', now(), now()) RETURNING id"
            ),
            {"u": tenant.user_id},
        ).scalar_one()
        subject = goal_id
        if kind == "milestone":
            subject = conn.execute(
                text(
                    "INSERT INTO milestones (id, user_id, goal_id, order_index, title,"
                    " due_precision, status, status_changed_at, created_at, updated_at) VALUES"
                    " (gen_random_uuid(), :u, :g, 0, 'Draft the report', 'none', 'proposed',"
                    " now(), now(), now()) RETURNING id"
                ),
                {"u": tenant.user_id, "g": goal_id},
            ).scalar_one()
        need = conn.execute(
            text(
                "INSERT INTO need_predictions (id, user_id, run_id, need_type, topic_key,"
                " state_hash, components, due_at, status, created_at, subject_refs) VALUES"
                " (gen_random_uuid(), :u, :r, 'goal_stalled', gen_random_uuid()::text,"
                " 'sha256:g', '{}', now() + interval '3 days', 'detected', now(),"
                " jsonb_build_array(jsonb_build_object('kind', CAST(:k AS text),"
                " 'id', CAST(:s AS text)))) RETURNING id"
            ),
            {"u": tenant.user_id, "r": run, "k": kind, "s": str(subject)},
        ).scalar_one()
        candidate = conn.execute(
            text(
                "INSERT INTO suggestion_candidates (id, user_id, run_id, need_id, score,"
                " components, status, created_at) VALUES (gen_random_uuid(), :u, :r, :n, 0.7,"
                " '{}', 'eligible', now()) RETURNING id"
            ),
            {"u": tenant.user_id, "r": run, "n": need},
        ).scalar_one()
        suggestion = conn.execute(
            text(
                "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key,"
                " state_hash, title, body, why_now, score, components, status, due_at,"
                " delivered_at, updated_at, candidate_id) VALUES (gen_random_uuid(), :u,"
                " gen_random_uuid(), 'goal_stalled', gen_random_uuid()::text, 'sha256:g',"
                " 'Your project', 'Your project has had no activity.', 'Why now: 10 days.',"
                " 0.7, '{}'::jsonb, 'shown', :n, :n, :n, :c) RETURNING id"
            ),
            {"u": tenant.user_id, "n": pipe.clock.now(), "c": candidate},
        ).scalar_one()
    return str(suggestion)


Case = tuple[str, Callable[["World"], dict[str, Any]], set[str]]


class World:
    """What the cases give feedback on."""

    def __init__(self, pipe: Pipeline, tenant: Tenant, chat: TestClient) -> None:
        self.pipe, self.tenant, self.chat = pipe, tenant, chat
        self.answer = ask(chat, QUESTION)[1]
        self.goal = goal(chat)
        facts = owner_rows(
            pipe.db,
            "SELECT id FROM facts WHERE user_id = :u AND current_version_id IS NOT NULL"
            " ORDER BY created_at, id",
            u=tenant.user_id,
        )
        assert len(facts) >= 2, facts
        self.facts = [str(f[0]) for f in facts]

    def card(self) -> dict[str, Any]:
        return {
            "target_type": "suggestion",
            "target_id": card(self.pipe, self.tenant, "commitment_due"),
        }

    def plan(self, kind: str = "goal") -> dict[str, Any]:
        return {
            "target_type": "suggestion",
            "target_id": plan_card(self.pipe, self.tenant, self.goal, kind),
        }

    def message(self) -> dict[str, Any]:
        return {"target_type": "message", "target_id": self.answer["id"]}

    def citation(self) -> dict[str, Any]:
        return {
            "target_type": "citation",
            "target_id": self.answer["id"],
            "citation_ref": self.answer["citations"][0]["evidence_ref"],
        }


def _on(
    target: Callable[[World], dict[str, Any]], **extra: Any
) -> Callable[[World], dict[str, Any]]:
    return lambda w: {**target(w), **extra}


# (feedback type, target and values, the subsystems it designates). Every type the API takes,
# on every kind of target it applies to.
CASES: list[Case] = [
    ("confirm", lambda w: {"target_type": "fact", "target_id": w.facts[0]}, {"facts"}),
    (
        "correct",
        lambda w: {"target_type": "fact", "target_id": w.facts[0], "value": "Room 3.14"},
        {"facts"},
    ),
    ("relevant", World.citation, {"weights"}),
    ("not_relevant", World.citation, {"weights"}),
    ("relevant", World.message, set()),  # a whole answer's relevance is stored only
    ("not_relevant", World.message, set()),
    ("convincing", World.message, {"trust"}),
    ("partial", World.message, {"trust"}),
    ("not_convincing", World.message, {"trust"}),
    ("convincing", World.card, {"trust"}),
    ("not_convincing", World.card, {"trust"}),
    ("accept", World.card, {"acceptance", "suggestion"}),
    ("reject", _on(World.card, reason="not_relevant"), {"acceptance", "suggestion"}),
    ("dismiss", _on(World.card, reason="wrong_facts"), {"acceptance", "suggestion"}),
    ("snooze", _on(World.card, snooze_hours=4), {"timing", "suggestion"}),
    ("not_now", World.card, {"timing", "suggestion"}),
    ("accept", World.plan, {"acceptance", "plan", "suggestion"}),
    ("reject", World.plan, {"acceptance", "plan", "suggestion"}),
    ("dismiss", World.plan, {"acceptance", "plan", "suggestion"}),
    ("snooze", World.plan, {"timing", "plan", "suggestion"}),
    ("not_now", lambda w: w.plan("milestone"), {"timing", "plan", "suggestion"}),
    # R2: ignore and the action outcomes change the suggestion's engagement and write one
    # behaviour input, nothing else (no status, statistics, plan count, label, fact or weight).
    ("ignore", World.card, {"suggestion", "behaviour"}),
    ("acted", World.card, {"suggestion", "behaviour"}),
    ("completed", World.plan, {"suggestion", "behaviour"}),
    ("not_completed", World.card, {"suggestion", "behaviour"}),
    # "confirm or save": save is confirm's synonym on a fact.
    ("save", lambda w: {"target_type": "fact", "target_id": w.facts[1]}, {"facts"}),
    ("delete", lambda w: {"target_type": "fact", "target_id": w.facts[1]}, {"facts"}),
]


def test_each_feedback_type_changes_only_its_designated_subsystems(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """TC-4.17-02: table-driven over every feedback type, including MVP 3's timing feedback
    (snooze, not now) and accept or reject, every subsystem inspected each time."""
    setup(pipe, tenant, script, answers)
    world = World(pipe, tenant, chat)
    seen = set()
    for n, (kind, target, designated) in enumerate(CASES):
        body = {**target(world), "feedback_type": kind}
        seen.add(kind)
        before = snapshot(pipe, tenant)
        response = feedback(chat, f"typed-{n}", **body)
        assert response.status_code == 200, (kind, body, response.text)
        after = snapshot(pipe, tenant)
        changed = {name for name in SUBSYSTEMS if before[name] != after[name]}
        assert changed == designated, (kind, body["target_type"], changed)
    # Every type the API accepts is in the table.
    from autonoetic.api.routes_feedback import ALLOWED

    assert seen == set().union(*ALLOWED.values())

    # The aggregates the cases built equal a rebuild from the log (TC-4.17-05).
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        diff = rebuild_and_compare(
            session,
            tenant.user_id,
            embedder_questions(pipe.embedder),
            pipe.clock.now(),
            repair=False,
        )
    assert diff.mismatches == 0, diff
    plan = owner_rows(
        pipe.db,
        "SELECT goal_id::text, accepted, rejected, dismissed, deferred FROM plan_suggestion_counts"
        " WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in plan] == [(world.goal, 1, 1, 1, 2)]
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert plan_deferrals(session, [UUID(world.goal)], pipe.clock.now().date()) == {
            UUID(world.goal): 3  # REQ-4.13-14: snoozed, put off or dismissed
        }


def timing_rows(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT rule, hour_bin, snoozed, not_now FROM timing_feedback_stats WHERE user_id = :u"
            " ORDER BY rule, week, hour_bin",
            u=tenant.user_id,
        )
    ]


def test_timing_statistics_and_plan_counts_are_rebuilt_nightly_and_mismatches_logged(
    pipe: Pipeline,
    tenant: Tenant,
    script: Script,
    answers: Answers,
    chat: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """TC-4.17-05: the timing statistics and plan-suggestion counts are rebuilt from the
    feedback events nightly and compared with the live rows; drift is logged and repaired."""
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE users SET timezone = 'Asia/Karachi' WHERE id = :u"), {"u": tenant.user_id}
        )
    world_goal = goal(chat)
    local_bin = (pipe.clock.now() + timedelta(hours=5)).hour // 3  # Karachi is UTC+5
    cards = [card(pipe, tenant, "meeting_prep_due") for _ in range(3)]
    plans = [plan_card(pipe, tenant, world_goal) for _ in range(2)]

    def give(key: str, suggestion: str, kind: str, **extra: Any) -> None:
        response = feedback(
            chat, key, target_type="suggestion", target_id=suggestion, feedback_type=kind, **extra
        )
        assert response.status_code == 200, response.text

    give("t-1", cards[0], "snooze", snooze_hours=2)
    give("t-2", cards[1], "not_now")
    give("t-3", cards[1], "not_now")  # a repeat changes nothing
    give("t-4", cards[2], "snooze")
    give("t-5", cards[2], "not_now")  # a change: the latest timing feedback counts
    give("t-6", plans[0], "snooze")
    give("t-7", plans[1], "dismiss", reason="not_relevant")
    assert timing_rows(pipe, tenant) == [
        ("goal_stalled", local_bin, 1, 0),
        ("meeting_prep_due", local_bin, 1, 2),
    ]
    events = owner_rows(
        pipe.db,
        "SELECT payload->>'timezone' FROM feedback_events WHERE user_id = :u"
        " AND feedback_type IN ('snooze', 'not_now')",
        u=tenant.user_id,
    )
    assert {e[0] for e in events} == {"Asia/Karachi"}  # kept, so the rebuild bins the same way
    # The user moves zone: the bins of feedback already given stay where they were.
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE users SET timezone = 'America/New_York' WHERE id = :u"),
            {"u": tenant.user_id},
        )

    reconciler = FeedbackReconciler(pipe.db.sync, pipe.embedder)
    clean = reconciler.reconcile(tenant.user_id, pipe.clock.now())
    # 2 timing rows, 1 plan row (one goal, one day), 1 acceptance row (the dismissal).
    assert clean.drift == 0.0 and clean.checked == 4

    with pipe.db.owner.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE timing_feedback_stats SET not_now = not_now + 4 WHERE user_id = %(u)s"
            " AND rule = 'meeting_prep_due'",
            {"u": tenant.user_id},
        )
        conn.exec_driver_sql(
            "DELETE FROM plan_suggestion_counts WHERE user_id = %(u)s", {"u": tenant.user_id}
        )
        conn.exec_driver_sql(
            "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,"
            " updated_at) VALUES (%(u)s, 'commitment_due', DATE '2026-11-30', 7, 1, 0, now())",
            {"u": tenant.user_id},
        )
    with caplog.at_level(logging.WARNING, logger="autonoetic.feedback.store"):
        found = reconciler.reconcile(tenant.user_id, pipe.clock.now() + timedelta(days=1))
    assert (found.stale, found.missing, found.orphaned, found.repaired) == (1, 1, 1, 3)
    assert found.drift > 0
    logged = [
        r.getMessage() for r in caplog.records if "feedback rebuild differs" in r.getMessage()
    ]
    assert (
        logged
        and "timing_feedback_stats=2" in logged[0]
        and "plan_suggestion_counts=1" in logged[0]
    )
    assert timing_rows(pipe, tenant) == [
        ("goal_stalled", local_bin, 1, 0),
        ("meeting_prep_due", local_bin, 1, 2),
    ]
    plan = owner_rows(
        pipe.db,
        "SELECT accepted, rejected, dismissed, deferred FROM plan_suggestion_counts"
        " WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in plan] == [(0, 0, 1, 1)]
    runs = owner_rows(
        pipe.db,
        "SELECT stale, missing, orphaned FROM reconciliation_runs WHERE user_id = :u"
        " AND store = 'feedback' ORDER BY started_at",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in runs] == [(0, 0, 0), (1, 1, 1)]

    # Deleting the goal leaves no count of it, and the next rebuild agrees.
    with pipe.db.owner.begin() as conn:
        conn.execute(text("DELETE FROM goals WHERE id = :g"), {"g": world_goal})
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM plan_suggestion_counts WHERE user_id = :u", u=tenant.user_id
    ) == [(0,)]
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        diff = rebuild_and_compare(
            session,
            tenant.user_id,
            embedder_questions(pipe.embedder),
            pipe.clock.now(),
            repair=False,
        )
    assert diff.mismatches == 0, diff
