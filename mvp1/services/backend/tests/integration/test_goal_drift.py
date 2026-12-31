"""M3-09: drift check-ins, cross-goal conflicts and the goal needs against PostgreSQL and the API.

TC-4.13-06 (REQ-4.13-13, -14, -15): a passed milestone date makes the milestone overdue and
asks a check-in without completing it; 10 days without linked activity, or 3 plan suggestions
put off in 14 days, ask "Still on track?" with archive, adjust and re-commit; two goals that
need more than their shared free time are a conflict with a suggested resolution, in the need
and in the plan. The part of TC-4.15-06 that M3-09 owns (REQ-4.15-11): a changed or abandoned
goal gets a check-in only, never a deadline-risk nudge.

Times: the tenant is in Asia/Karachi (UTC+5); the clock starts on Monday 5 January 2026, 09:00
UTC (14:00 local).
"""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.planning import PlanTrigger
from autonoetic_contracts.proactive import NeedStatus, NeedType
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.goals import drift as goal_drift
from autonoetic.planning import drift as rules
from autonoetic.planning.config import default_config as planning_config
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from autonoetic.suggestions.needs.engine import Evaluated, context, evaluate
from autonoetic.suggestions.needs.triggers import run_pass
from tests.integration.helpers import START, Database, make_tenant, owner_rows
from tests.integration.test_goals import Api

pytestmark = pytest.mark.integration

DAY = timedelta(days=1)
TOMORROW = (START + DAY).date().isoformat()  # Tuesday 6 January


class DriftApi(Api):
    def drift_job(self) -> str | None:
        handler = default_registry().handler("goal_drift")
        assert handler is not None
        return handler(
            JobContext(
                engine=self.database.sync,
                clock=self.clock,
                user_id=self.owner.user_id,
                run_id=uuid4(),
                job_id=uuid4(),
                job_kind="goal_drift",
                job_key="",
                source_id=None,
                trigger="schedule",
                scheduled_for=self.clock.now(),
                time_zone="Asia/Karachi",
                attempt=1,
                config_version="scheduling-v1",
            )
        )

    def drift_items(self) -> list[tuple[str, str, str]]:
        """(status, title, body) of the drift check-ins, oldest first."""
        return [
            (r[0], r[1], r[2])
            for r in owner_rows(
                self.database,
                "SELECT status, title, body FROM notifications WHERE user_id = :u"
                " AND kind = 'goal_checkin' AND (title LIKE 'Still on track?%'"
                " OR status = 'withdrawn') ORDER BY created_at, title",
                u=self.owner.user_id,
            )
        ]

    def check_in(self, goal_id: str, body: dict[str, Any], *, status: int = 200) -> Any:
        return self.call("POST", f"/goals/{goal_id}/check-in", body, status=status)

    def evaluate(self, need_type: NeedType) -> list[Evaluated]:
        with tenant_transaction(self.database.app, self.owner.user_id) as session:
            ctx = context(
                session,
                user_id=self.owner.user_id,
                now=self.clock.now(),
                timezone="Asia/Karachi",
                graph=None,
            )
            return evaluate(ctx, {need_type})


@pytest.fixture
def api(database: Database, clock: SimulatedClock) -> Iterator[DriftApi]:
    yield DriftApi(database, make_tenant(database.app, START, label="drift"), clock)


def history(api: Api, goal_id: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    detail = api.call("GET", f"/goals/{goal_id}")
    return [(h["event"], h["actor"], h["after"]) for h in reversed(detail["history"])]


def put_off(api: Api, goal_id: str, day: date, deferred: int, dismissed: int = 0) -> None:
    """What M3-15's handlers count when a plan suggestion about the goal is put off."""
    with api.database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO plan_suggestion_counts (user_id, goal_id, day, accepted, rejected,"
                " dismissed, deferred, updated_at) VALUES (:u, :g, :d, 0, 0, :x, :n, now())"
            ),
            {"u": api.owner.user_id, "g": goal_id, "d": day, "x": dismissed, "n": deferred},
        )


# --- TC-4.13-06: drift and check-ins ------------------------------------------------------------


def test_a_passed_milestone_date_asks_a_check_in_and_never_completes_it(api: DriftApi) -> None:
    goal_id = api.goal("Pass the mock exam")
    api.milestone(goal_id, "Practice paper done", due=TOMORROW, estimate_hours=3)
    assert api.drift_job() == "raised:0,withdrawn:0"
    api.clock.advance(2 * DAY)  # Wednesday: Tuesday ended in Karachi
    assert api.drift_job() == "raised:1,withdrawn:0"
    ((status, title, body),) = api.drift_items()
    assert status == "unread" and title == "Still on track? Pass the mock exam"
    assert "1 milestone date passed without completion" in body
    assert "archive it, adjust its dates, re-commit" in body
    detail = api.call("GET", f"/goals/{goal_id}")
    assert detail["goal"]["status"] == "active"
    assert detail["milestones"][0]["milestone"]["status"] == "planned"  # never completed
    assert detail["milestones"][0]["overdue"] is True
    assert api.drift_job() == "raised:0,withdrawn:0"  # one check-in, however often it runs


def test_ten_days_without_linked_activity_ask_with_the_three_options(api: DriftApi) -> None:
    goal_id = api.goal("Write the literature review")
    later = (START + 30 * DAY).date().isoformat()
    api.milestone(goal_id, "Chapter draft", due=later, estimate_hours=10)
    api.clock.advance(9 * DAY)
    assert api.drift_job() == "raised:0,withdrawn:0"
    api.clock.advance(DAY + timedelta(minutes=1))
    assert api.drift_job() == "raised:1,withdrawn:0"
    ((_, title, body),) = api.drift_items()
    assert title == "Still on track? Write the literature review"
    assert body.startswith("Nothing has happened on it for 10 days")
    # Re-commit: the goal stays as it is, the answer is the user's history record, and the
    # idle clock starts again from it.
    detail = api.check_in(goal_id, {"option": "recommit"})
    assert detail["goal"]["status"] == "active"
    event, actor, after = history(api, goal_id)[-1]
    assert (event, actor) == ("checkin_answered", "user")
    assert after is not None and after["option"] == "recommit"
    assert after["signals"] == [rules.INACTIVE]
    assert after["config_version"] == rules.default_config().version
    assert [s for s, _, _ in api.drift_items()] == ["read"]
    api.clock.advance(DAY)
    assert api.drift_job() == "raised:0,withdrawn:0"


def test_three_plan_suggestions_put_off_in_14_days_are_drift(api: DriftApi) -> None:
    goal_id = api.goal("Ship the portfolio")
    later = (START + 30 * DAY).date().isoformat()
    api.milestone(goal_id, "Case studies", due=later, estimate_hours=6)
    today = START.date()
    put_off(api, goal_id, today - 20 * DAY, deferred=5)  # outside the window
    put_off(api, goal_id, today - DAY, deferred=1, dismissed=1)
    assert api.drift_job() == "raised:0,withdrawn:0"
    put_off(api, goal_id, today, deferred=1)
    assert api.drift_job() == "raised:1,withdrawn:0"
    ((_, _, body),) = api.drift_items()
    assert body.startswith("3 plan suggestions were put off")


def test_adjust_and_archive_answer_the_check_in(api: DriftApi) -> None:
    goal_id = api.goal("Pass the mock exam")
    milestone_id = api.milestone(goal_id, "Practice paper done", due=TOMORROW, estimate_hours=3)
    api.clock.advance(2 * DAY)
    assert api.drift_job() == "raised:1,withdrawn:0"
    refused = api.check_in(goal_id, {"option": "adjust"}, status=422)
    assert "NOTHING_TO_ADJUST" in refused["detail"]
    other = api.goal("Another goal")
    stranger = api.milestone(other, "Not this goal's", estimate_hours=1)
    bad = {"option": "adjust", "milestones": [{"milestone_id": stranger, "estimate_hours": 2}]}
    assert "UNKNOWN_MILESTONE" in api.check_in(goal_id, bad, status=422)["detail"]
    new_due = (START + 5 * DAY).date().isoformat()
    body = {
        "option": "adjust",
        "target_date": (START + 20 * DAY).date().isoformat(),
        "milestones": [{"milestone_id": milestone_id, "due": new_due, "estimate_hours": 4}],
    }
    detail = api.check_in(goal_id, body)
    (milestone,) = detail["milestones"]
    assert milestone["milestone"]["due"] == new_due and milestone["overdue"] is False
    assert milestone["milestone"]["estimate_hours"] == 4
    assert detail["goal"]["target_date"] == body["target_date"]
    assert history(api, goal_id)[-1][0] == "checkin_answered"
    # Answered: the job asks nothing more and withdraws nothing it has not raised.
    assert api.drift_job() == "raised:0,withdrawn:0"
    # Archive: the goal is abandoned (it keeps its history); it is never asked again.
    api.clock.advance(10 * DAY)
    assert api.drift_job() == "raised:2,withdrawn:0"  # and the other goal, idle as long
    archived = api.check_in(goal_id, {"option": "archive"})
    assert archived["goal"]["status"] == "abandoned"
    assert [e for e, _, _ in history(api, goal_id)][-2:] == ["status_changed", "checkin_answered"]
    assert api.check_in(goal_id, {"option": "recommit"}, status=409)["detail"].startswith(
        "NOT_ASKED"
    )
    api.clock.advance(20 * DAY)
    assert api.drift_job() == "raised:0,withdrawn:0"


def test_a_changed_goal_is_asked_after_ten_days_and_cannot_be_archived_from_it(
    api: DriftApi,
) -> None:
    goal_id = api.goal("Finish the thesis")
    later = (START + 40 * DAY).date().isoformat()
    api.milestone(goal_id, "Chapter 1", due=later, estimate_hours=8)
    api.call("PUT", f"/goals/{goal_id}", {"completion_condition": "Accepted by the committee"})
    assert api.call("GET", f"/goals/{goal_id}")["goal"]["status"] == "changed"
    api.clock.advance(9 * DAY)
    assert api.drift_job() == "raised:0,withdrawn:0"
    api.clock.advance(2 * DAY)
    assert api.drift_job() == "raised:1,withdrawn:0"
    ((_, _, body),) = api.drift_items()
    assert "waiting for your confirmation" in body and "archive" not in body
    refused = api.check_in(goal_id, {"option": "archive"}, status=409)
    assert refused["detail"].startswith("OPTION_NOT_OFFERED")
    detail = api.check_in(goal_id, {"option": "recommit"})
    assert detail["goal"]["status"] == "active"  # confirmed again


def test_the_drift_job_withdraws_a_check_in_whose_drift_is_gone(api: DriftApi) -> None:
    goal_id = api.goal("Pass the mock exam")
    milestone_id = api.milestone(goal_id, "Practice paper done", due=TOMORROW, estimate_hours=3)
    api.clock.advance(2 * DAY)
    assert api.drift_job() == "raised:1,withdrawn:0"
    api.call("POST", f"/milestones/{milestone_id}/status", {"status": "done"})
    assert api.drift_job() == "raised:0,withdrawn:1"
    assert [s for s, _, _ in api.drift_items()] == ["withdrawn"]


def test_only_the_user_answers_a_check_in(api: DriftApi) -> None:
    goal_id = api.goal()
    sql = (
        "INSERT INTO goal_events (id, user_id, goal_id, event, after, actor, created_at)"
        " VALUES (:i, :u, :g, 'checkin_answered', '{}'::jsonb, :a, now())"
    )
    with pytest.raises(IntegrityError), api.database.owner.begin() as conn:
        conn.execute(text(sql), {"i": uuid4(), "u": api.owner.user_id, "g": goal_id, "a": "agent"})
    with api.database.owner.begin() as conn:
        conn.execute(text(sql), {"i": uuid4(), "u": api.owner.user_id, "g": goal_id, "a": "user"})
    # The decisions M3-05 kept for the user still are.
    status_sql = sql.replace("'checkin_answered'", "'status_changed'")
    with pytest.raises(IntegrityError), api.database.owner.begin() as conn:
        conn.execute(
            text(status_sql), {"i": uuid4(), "u": api.owner.user_id, "g": goal_id, "a": "agent"}
        )


# --- TC-4.13-06: cross-goal conflicts -----------------------------------------------------------


def competing_goals(api: DriftApi) -> tuple[str, str]:
    """Two goals due tomorrow: 20 hours each fits the free time alone, 40 do not."""
    first = api.goal("Machine learning assignment", priority="high")
    second = api.goal("Group report")
    api.milestone(first, "Assignment 2", due=TOMORROW, estimate_hours=20)
    api.milestone(second, "Report merged", due=TOMORROW, estimate_hours=20)
    return first, second


def test_two_goals_short_of_shared_time_are_a_conflict_with_a_resolution(api: DriftApi) -> None:
    first, second = competing_goals(api)
    with tenant_transaction(api.database.app, api.owner.user_id) as session:
        now = api.clock.now()
        request = goal_drift.planning_request(
            session,
            user_id=api.owner.user_id,
            now=now,
            timezone="Asia/Karachi",
            horizon_end=now + 7 * DAY,
        )
    (found,) = rules.competitions(request, planning_config())
    assert set(found.goal_ids) == {UUID(first), UUID(second)}
    assert found.remaining_hours == 40 and found.shortfall_hours > 0
    assert found.resolution.value == "defer_other" and found.deferred_goal_id == UUID(second)
    (need,) = [e for e in api.evaluate(NeedType.SCHEDULE_CONFLICT) if e.finding.topic_key]
    assert need.status is not NeedStatus.NO_NEED
    assert need.finding.topic_key == "schedule_conflict:goals:" + ":".join(sorted((first, second)))
    assert "RESOLUTION_DEFER_OTHER" in need.reasons
    # The proposal shows it too: the plan the Planning Agent drafts lists the conflict.
    conflicts = rules.plan_conflicts(request, planning_config())
    (conflict,) = conflicts
    assert conflict.kind.value == "goal_competition"
    assert conflict.suggested_resolution.value == "defer_other"


def test_a_detected_goal_need_asks_the_planning_agent_for_a_plan(api: DriftApi) -> None:
    competing_goals(api)
    run_pass(api.database.sync, user_id=api.owner.user_id, now=api.clock.now())
    rows = owner_rows(
        api.database,
        "SELECT trigger, subject_id IS NOT NULL, dedup_key LIKE 'need:%' FROM plan_triggers"
        " WHERE user_id = :u ORDER BY requested_at, trigger",
        u=api.owner.user_id,
    )
    assert (PlanTrigger.SCHEDULE_CONFLICT.value, True, True) in [tuple(r) for r in rows]
    # Once per need: another pass asks nothing more.
    run_pass(api.database.sync, user_id=api.owner.user_id, now=api.clock.now() + timedelta(hours=1))
    again = owner_rows(
        api.database, "SELECT count(*) FROM plan_triggers WHERE user_id = :u", u=api.owner.user_id
    )
    assert again[0][0] == len(rows)


# --- TC-4.15-06 (M3-09's part): check-ins only for changed and abandoned goals ------------------


def short_goal(api: DriftApi, title: str) -> str:
    goal_id = api.goal(title)
    api.milestone(goal_id, f"{title}: the big part", due=TOMORROW, estimate_hours=60)
    return goal_id


def at_risk(api: DriftApi) -> dict[str, Evaluated]:
    out = {}
    for e in api.evaluate(NeedType.DEADLINE_AT_RISK):
        if e.finding.topic_key.startswith("deadline_at_risk:milestone:"):
            out[e.finding.state["goal_status"]] = e
    return out


def test_a_changed_or_abandoned_goal_gets_no_deadline_risk_nudge(api: DriftApi) -> None:
    short_goal(api, "Active")
    changed = short_goal(api, "Changed")
    abandoned = short_goal(api, "Abandoned")
    api.call("PUT", f"/goals/{changed}", {"completion_condition": "Something else"})
    api.call("POST", f"/goals/{abandoned}/status", {"status": "abandoned"})
    found = at_risk(api)
    assert set(found) == {"active", "changed", "abandoned"}
    assert found["active"].status is not NeedStatus.NO_NEED
    for status in ("changed", "abandoned"):
        assert found[status].status is NeedStatus.NO_NEED
        assert "CHECK_IN_ONLY" in found[status].reasons
        assert found[status].finding.check_in_only
    # A pass records them that way and asks no plan for them.
    run_pass(api.database.sync, user_id=api.owner.user_id, now=api.clock.now())
    rows = owner_rows(
        api.database,
        "SELECT status, count(*) FROM need_predictions WHERE user_id = :u AND detector = 'v1'"
        " AND need_type = 'deadline_at_risk' GROUP BY status ORDER BY status",
        u=api.owner.user_id,
    )
    assert dict((r[0], r[1]) for r in rows).get("no_need") == 2
    # The changed goal's check-in is the drift job's, in time (above).
    api.clock.advance(11 * DAY)
    stalled = [e for e in api.evaluate(NeedType.GOAL_STALLED) if changed in e.finding.topic_key]
    assert stalled and stalled[0].status is not NeedStatus.NO_NEED
    assert stalled[0].finding.check_in_only
    assert not [e for e in api.evaluate(NeedType.GOAL_STALLED) if abandoned in e.finding.topic_key]
