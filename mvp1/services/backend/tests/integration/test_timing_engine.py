# ruff: noqa: F811 - the fixtures imported from test_memory are parameters here
"""MVP3 M3-12 done-when, on the Timing Engine (``AUTONOETIC_TIMING_ENGINE=v1``): TC-4.15-04
("Suggest now", "Fewer suggestions", act, snooze and dismiss) and TC-4.16-01 (a snoozed item
re-enters timing at the snooze end, through the scheduler, and is gated again), plus the
migration's constraints and a pass held back by quiet hours.

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local). The proposal's deadline is Thursday 8 January, 17:00 local.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from autonoetic.db.engine import tenant_transaction
from autonoetic.scheduling.config import load_config as schedules
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import claim_due, execute_run
from autonoetic.suggestions.detector import V0
from autonoetic.suggestions.service import reenter
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    pipe,
    script,
    tenant,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_suggestions import (
    add_event,
    current,
    feedback,
    sign_in,
    suggest_now,
    with_proposal,
)

pytestmark = pytest.mark.integration

V1 = {"timing_engine": "v1"}


def decisions(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    """Every v1 timing decision, oldest first: kind, primary reason, reason codes, whether a
    card was shown for it, and the re-entry key."""
    return owner_rows(
        pipe.db,
        "SELECT decision, reason, reason_codes, suggestion_id IS NOT NULL, reentry_key"
        " FROM timing_decisions WHERE user_id = :u AND engine = 'v1'"
        " ORDER BY decided_at, id",
        u=tenant.user_id,
    )


def test_the_migration_replaces_mvp1s_constraint_by_name(pipe: Pipeline) -> None:
    """0041 drops ``timing_decisions_check`` (MVP 1's deliver-now rule) and adds the v0 and v1
    rules; the five kinds are accepted."""
    names = {
        r[0]
        for r in owner_rows(
            pipe.db,
            "SELECT conname FROM pg_constraint WHERE conrelid = 'timing_decisions'::regclass"
            " AND contype = 'c'",
        )
    }
    assert "timing_decisions_check" not in names
    assert {
        "timing_decisions_decision_check",
        "timing_decisions_v0_check",
        "timing_decisions_v1_check",
    } <= names
    [definition] = owner_rows(
        pipe.db,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'timing_decisions_decision_check'",
    )[0]
    for kind in ("deliver_now", "schedule_at", "bundle_into", "in_app_only", "suppress"):
        assert kind in definition


def test_tc_4_15_04_suggest_now_fewer_and_outcomes_on_v1(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """Suggest now skips timing but not the gates or the budget; Fewer suggestions sets
    Minimal; act, snooze and dismiss are each kept in history."""
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **V1) as first:
        # 75 h ahead: outside the detector's window, so a normal pass has nothing.
        assert current(first) == {"suggestion": None, "reason": "nothing_due"}
        snoozed = suggest_now(first)["suggestion"]
        assert snoozed["rule"] == "deadline_at_risk" and snoozed["requested"]
        # The timing stage was bypassed: shown in the app now, never an interruption.
        assert decisions(pipe, tenant) == [
            ("in_app_only", "SUGGEST_NOW", ["SUGGEST_NOW"], True, None)
        ]
        assert feedback(first, snoozed["id"], "snooze", snooze_hours=2).status_code == 200
        # The session's one card is used: the budget gate holds even for Suggest now.
        assert suggest_now(first) == {"suggestion": None, "reason": "budget"}

    pipe.clock.advance(timedelta(minutes=5))
    add_event(pipe, tenant, "FYP proposal review", "2026-01-06T09:00:00Z", "2026-01-06T10:00:00Z")
    with sign_in(pipe, tenant, **V1) as second:
        dismissed = suggest_now(second)["suggestion"]  # the deadline is still snoozed
        assert dismissed["rule"] == "meeting_prep_due"
        assert feedback(second, dismissed["id"], "dismiss").status_code == 200
        assert second.post("/api/v1/suggestions/fewer").json() == {"notification_mode": "minimal"}

    pipe.clock.advance(timedelta(hours=3))  # the snooze is over
    with sign_in(pipe, tenant, **V1) as third:
        # Minimal: the budget gate still shows only what is due within a day.
        assert suggest_now(third) == {"suggestion": None, "reason": "budget"}
    pipe.clock.advance(timedelta(hours=50))  # the deadline is 17 h away
    with sign_in(pipe, tenant, **V1) as fourth:
        accepted = suggest_now(fourth)["suggestion"]
        assert accepted["rule"] == "deadline_at_risk" and accepted["id"] != snoozed["id"]
        assert feedback(fourth, accepted["id"], "accept").status_code == 200
        history = fourth.get("/api/v1/suggestions").json()
    assert [(h["id"], h["status"]) for h in history] == [
        (accepted["id"], "accepted"),
        (dismissed["id"], "dismissed"),
        (snoozed["id"], "snoozed"),
    ]
    shown = [d for d in decisions(pipe, tenant) if d[3]]
    assert [d[:2] for d in shown] == [("in_app_only", "SUGGEST_NOW")] * 3


def test_quiet_hours_hold_a_pass_back_until_they_end(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    pipe.clock.advance(timedelta(hours=10))  # Tuesday 00:00 local, the deadline 65 h away
    with sign_in(pipe, tenant, **V1) as client:
        profile = {"quiet_hours": {"start": "22:00", "end": "07:00"}}
        assert client.patch("/api/v1/profile", json=profile).status_code == 200
        got = current(client)
        [(kind, reason, codes, shown, _)] = decisions(pipe, tenant)
        [(score,)] = owner_rows(
            pipe.db, "SELECT score FROM suggestion_candidates WHERE user_id = :u", u=tenant.user_id
        )
        if score >= 0.65:  # a normal interruption: rescheduled to the end of quiet hours
            assert got == {"suggestion": None, "reason": "timing"}
            assert (kind, codes, shown) == ("schedule_at", ["QUIET_HOURS"], False)
            [(at,)] = owner_rows(
                pipe.db,
                "SELECT scheduled_for FROM timing_decisions WHERE user_id = :u",
                u=tenant.user_id,
            )
            assert at == datetime(2026, 1, 6, 2, 0, tzinfo=UTC)  # 07:00 local
        else:  # an insight: shown in the app, never an interruption
            assert got["reason"] == "shown"
            assert (kind, reason, shown) == ("in_app_only", "INSIGHT_BAND", True)
        [(confidence, components, version)] = owner_rows(
            pipe.db,
            "SELECT timing_confidence, components, config_version FROM timing_decisions"
            " WHERE user_id = :u",
            u=tenant.user_id,
        )
        assert version.startswith("timing-") and 0 <= confidence <= 1
        assert set(components) == {"window_fit", "receptiveness_prior", "conflict_penalty"}
        assert owner_rows(pipe.db, "SELECT 1 FROM config_versions WHERE id = :v", v=version)


def test_tc_4_16_01_a_snoozed_topic_re_enters_timing_at_its_end_and_is_gated_again(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    config = schedules()
    registry = default_registry(V0, "v1")

    def tick() -> list[str]:
        outcomes = []
        for claimed in claim_due(pipe.db.sync, config, now=pipe.clock.now()):
            if claimed.user_id != tenant.user_id:
                continue  # another test's user in the same database
            assert claimed.job_kind == "snooze_reentry"
            status = execute_run(
                pipe.db.sync,
                registry,
                pipe.clock,
                config,
                user_id=claimed.user_id,
                run_id=claimed.run_id,
            )
            assert status == "succeeded"
            [(outcome,)] = owner_rows(
                pipe.db, "SELECT outcome FROM scheduled_job_runs WHERE id = :r", r=claimed.run_id
            )
            outcomes.append(str(outcome))
        return outcomes

    def next_run() -> datetime:
        [(at,)] = owner_rows(
            pipe.db,
            "SELECT next_run_at FROM scheduled_jobs"
            " WHERE user_id = :u AND job_kind = 'snooze_reentry'",
            u=tenant.user_id,
        )
        return at  # type: ignore[no-any-return]

    with sign_in(pipe, tenant, **V1) as client:
        card = suggest_now(client)["suggestion"]
        [topic] = owner_rows(
            pipe.db, "SELECT topic_key FROM suggestions WHERE id = :s", s=card["id"]
        )[0]
        pipe.clock.advance(timedelta(minutes=30))
        held = client.post("/api/v1/snoozes", json={"scope": "topic", "target": topic, "hours": 2})
        assert held.status_code == 201, held.text
        snooze_id = held.json()["id"]
    until = pipe.clock.now() + timedelta(hours=2)
    # The job was created with its hourly sweep, which comes before the snooze ends.
    assert next_run() == pipe.clock.now() + timedelta(hours=1)

    pipe.clock.advance(timedelta(hours=1))
    assert tick() == ["none_due"]  # the sweep: nothing has ended yet
    # The next run is the snooze's end (sooner than the next sweep), not an hour later.
    assert next_run() == until
    pipe.clock.advance(timedelta(hours=1))
    # The topic's own card is still shown in its session, so the duplicate gate holds the need
    # back: it re-entered at the snooze end and was gated again, with the snooze's key.
    assert tick() == ["reentered:1"]
    reentered = [d for d in decisions(pipe, tenant) if d[4]]
    assert reentered == [
        (
            "suppress",
            "GATE_DUPLICATE",
            ["SNOOZE_ENDED", "GATE_DUPLICATE"],
            False,
            f"snooze:{snooze_id}",
        )
    ]
    [(trigger,)] = owner_rows(
        pipe.db,
        "SELECT trigger FROM agent_runs WHERE user_id = :u"
        " AND termination_reason = 'snooze_reentry'",
        u=tenant.user_id,
    )
    assert trigger == "system"

    # Once only: the same snooze does not re-enter again.
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert reenter(session, user_id=tenant.user_id, now=pipe.clock.now()) == "none_due"


def test_a_snoozed_card_re_enters_and_may_be_shown_again(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """The card snoozed from its own controls: at the end it passes every gate again, and the
    Timing Engine decides it may be shown now (its decision carries the card's key)."""
    with_proposal(pipe, tenant, script)
    pipe.clock.advance(timedelta(hours=40))  # Wednesday 06:00 local, the deadline 35 h away
    with sign_in(pipe, tenant, **V1) as client:
        card = current(client)["suggestion"]
        assert card is not None
        assert feedback(client, card["id"], "snooze", snooze_hours=1).status_code == 200
    pipe.clock.advance(timedelta(hours=1, minutes=1))
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert reenter(session, user_id=tenant.user_id, now=pipe.clock.now()) == "reentered:1"
    [row] = [d for d in decisions(pipe, tenant) if d[4]]
    kind, _, codes, shown, key = row
    assert key == f"suggestion:{card['id']}" and not shown
    assert codes[0] == "SNOOZE_ENDED" and kind in ("deliver_now", "in_app_only")
