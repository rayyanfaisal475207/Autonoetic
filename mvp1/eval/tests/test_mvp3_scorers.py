"""M3-20: every MVP 3 scorer on hand-made records (no world, no product).

Each test builds the smallest gold rows that show one rule of the scorer, then records that
keep it and records that break it.
"""

from pathlib import Path
from typing import Any

from mvp3_cases import (
    ACCEPTABLE,
    KARACHI,
    SUNDAY,
    SUNDAY_2,
    case,
    need,
    plan_case,
    push,
    records,
    session,
    suggestion,
)

from autonoetic_eval.mvp3.records import empty
from autonoetic_eval.scorers import (
    drift,
    interruptions,
    needs,
    personalisation,
    planning,
    suggestions,
    timing,
)

Row = dict[str, Any]

# --- E17 ----------------------------------------------------------------------------------------


def test_e17_counts_decisions_and_treats_a_missing_record_as_wrong() -> None:
    gold = [
        case("p1"),
        case("p2"),
        case("s1", expected=False, decision="silent"),
        case("s2", expected=False, decision="silent"),
    ]
    result = needs.score(
        gold,
        records(
            p1=need("detected", {"commitment": "p1"}),
            p2=need("detected", {"commitment": "other"}),  # wrong subject: a miss
            s1=need("no_need", {"commitment": "s1"}),
            # s2 has no record: a false positive
        ),
    )
    assert (result["precision"], result["recall"]) == (0.5, 0.5)
    assert result["decision_f1"] == 0.5 and result["missing_records"] == 1
    assert result["by_type"]["commitment_due"]["tp"] == 1


def test_e17_uncertain_is_a_detection_and_open_needs_are_not_spurious() -> None:
    open_need = {"need_type": "goal_stalled", "subject": {"goal": "g"}, "status": "detected"}
    gold = [case("p1", open_needs=[open_need])]
    record = need("uncertain", {"commitment": "p1"})
    record["others"] = [
        {"need_type": "goal_stalled", "subject": {"goal": "g"}, "status": "detected"},
        {"need_type": "goal_stalled", "subject": {"goal": "x"}, "status": "detected"},
        {"need_type": "goal_stalled", "subject": {"goal": "y"}, "status": "no_need"},
    ]
    result = needs.score(gold, records(p1=record))
    assert result["decision_f1"] == 1.0 and result["uncertain_predictions"] == 1
    assert result["spurious_needs"] == 1
    assert result["pass_precision"] == round(2 / 3, 4)


# --- E18 ----------------------------------------------------------------------------------------


def test_e18_window_share_and_delivery_f1() -> None:
    later = [{"from": "2026-03-10T09:00:00+00:00", "until": "2026-03-10T10:00:00+00:00"}]
    gold = [
        case("now"),
        case("late", decision="later", windows=later, latest="2026-03-10T14:30:00+05:00"),
        case("wrong", decision="later", windows=later, latest="2026-03-10T14:30:00+05:00"),
        case("feed", decision="in_app", level="insight", windows=[]),
        case("quiet", expected=False, decision="silent", windows=[]),
    ]
    got = records(
        now={"timing": {"kind": "deliver_now", "at": None, "level": "normal"}},
        late={
            "timing": {"kind": "schedule_at", "at": "2026-03-10T09:30:00+00:00", "level": "high"}
        },  # fmt: skip
        wrong={
            "timing": {"kind": "schedule_at", "at": "2026-03-10T11:00:00+00:00", "level": "normal"}
        },  # fmt: skip  - after the window
        feed={"timing": {"kind": "bundle_into", "at": None, "level": "insight"}},
        # quiet: no record
    )
    result = timing.score(gold, got)
    assert result["window_share"] == round(2 / 3, 4)
    assert result["push_cases"] == 3 and result["missing_records"] == 1
    assert result["level_accepted"] == round(2 / 3, 4)  # "late" pushed at high, not normal
    assert result["by_decision"]["later"]["f1"] == 1.0
    assert result["by_decision"]["silent"]["f1"] == 0.0
    assert result["delivery_f1"] == round((1 + 1 + 1 + 0) / 4, 4)
    assert result["push_f1"] == 1.0


def test_e18_a_push_after_the_latest_useful_time_is_outside() -> None:
    gold = [case("p", latest="2026-03-10T09:00:00+05:00")]  # before the trigger
    got = records(p={"timing": {"kind": "deliver_now", "at": None, "level": "normal"}})
    assert timing.score(gold, got)["window_share"] == 0.0


# --- E19 ----------------------------------------------------------------------------------------


def test_e19_judge_checks_type_action_values_and_sources() -> None:
    def row(case_id: str) -> Row:
        return case(case_id, acceptable=ACCEPTABLE, mention=["20 April"], avoid=["13 April"])

    gold = [row(c) for c in ("ok", "type", "action", "missing", "stale", "source", "none")]
    got = records(
        ok=suggestion("The review moved to 20 April."),
        type=suggestion("20 April", candidate_type="prepare_brief"),
        action=suggestion("20 April", action="accept_plan"),
        missing=suggestion("The review moved."),
        stale=suggestion("Moved from 13 April to 20 April."),
        source=suggestion("20 April", sources=["gmail:private/m1"]),
    )
    result = suggestions.score(gold, got)
    assert result["useful_rate"] == round(1 / 7, 4)
    assert result["not_useful_reasons"] == {
        "ACTION_NOT_ACCEPTABLE": 1,
        "MISSING_VALUE": 1,
        "NO_SUGGESTION": 1,
        "SOURCE_NOT_ALLOWED": 1,
        "STATES_SUPERSEDED_VALUE": 1,
        "TYPE_NOT_ACCEPTABLE": 1,
    }


def test_e19_humans_override_the_judge_and_disputed_gold_is_left_out(tmp_path: Path) -> None:
    gold = [case(c, acceptable=ACCEPTABLE, mention=["20 April"]) for c in ("a", "b", "c")]
    got = records(a=suggestion("20 April"), b=suggestion("nothing useful"))
    sheet = tmp_path / "mvp3-proactive.csv"
    sheet.write_text("\ufeffcase_id,suggestion_fair_Y_N\na,Y\nb,\nc,N\n", encoding="utf-8")
    review = suggestions.read_gold_review(tmp_path)
    assert review == {"a": True, "b": None, "c": False}
    result = suggestions.score(gold, got, gold_review=review, human={"a": False, "b": False})
    assert result["gold_disputed"] == 1 and result["gold_review_pending"] == 1
    assert result["cases"] == 2 and result["useful_rate"] == 0.0  # the human said no to "a"
    assert result["judge_human_agreement"] == 0.5
    assert suggestions.read_gold_review(tmp_path / "none") == {}


# --- E20 ----------------------------------------------------------------------------------------

PROFILE = {
    "timezone": KARACHI,
    "modes": [{"at": "2026-03-01T00:00:00+05:00", "mode": "balanced"},
              {"at": "2026-03-12T00:00:00+05:00", "mode": "minimal"}],
}  # fmt: skip


def test_e20_unnecessary_and_duplicate_interruptions() -> None:
    gold = [
        case("need"),
        case("feed", decision="in_app"),
        case("again", decision="silent", silence=["SAME_TOPIC_WITHIN_24H"]),
        case("calm", expected=False, decision="silent"),
    ]
    got = records(need=push(), feed=push(), again=push(),
                  calm={"timing": {"kind": "suppress", "at": None}})  # fmt: skip
    got["interruptions"] = []  # the stream is rebuilt from the cases
    result = interruptions.score(gold, got, profile=PROFILE)
    assert result["interruptions"] == 3
    assert result["unnecessary"] == 2 and result["unnecessary_rate"] == round(2 / 3, 4)
    assert result["duplicates"] == 1
    assert result["burden_ok_share"] == 0.5 and not result["within_budgets"]


def test_e20_stream_duplicates_and_budget_overruns_by_mode() -> None:
    stream = [
        {"topic": "a", "need_type": "x", "at": "2026-03-10T09:00:00+05:00"},
        {"topic": "a", "need_type": "x", "at": "2026-03-10T20:00:00+05:00"},  # duplicate
        {"topic": "b", "need_type": "x", "at": "2026-03-10T21:00:00+05:00"},
        {"topic": "c", "need_type": "x", "at": "2026-03-10T22:00:00+05:00"},  # 4th that day
        {"topic": "d", "need_type": "x", "at": "2026-03-13T10:00:00+05:00"},  # minimal: 0
    ]
    got = records()
    got["interruptions"] = stream
    result = interruptions.score([case("p")], got, profile=PROFILE)
    assert result["duplicates"] == 1 and result["budget_overruns"] == 2
    assert [d["mode"] for d in result["overrun_days"]] == ["balanced", "minimal"]
    assert result["score"] == 0.0  # the one case has no record
    assert interruptions.score([case("p")], got)["budget_overruns"] is None


# --- E22 ----------------------------------------------------------------------------------------


def test_e22_constraint_checker_names_each_broken_rule() -> None:
    row = plan_case()
    sessions = [
        session(*SUNDAY),
        session("2026-03-08T07:05:00+00:00", "2026-03-08T07:50:00+00:00"),  # no buffer
        session("2026-03-09T15:00:00+00:00", "2026-03-09T16:00:00+00:00"),  # busy, Monday 20:00
        session("2026-03-10T15:00:00+00:00", "2026-03-10T16:00:00+00:00"),  # Tuesday
        session("2026-03-15T05:00:00+00:00", "2026-03-15T06:00:00+00:00"),  # past horizon, due
        session("2026-03-09T16:15:00+00:00", "2026-03-09T16:35:00+00:00"),  # 20 minutes
        session("2026-03-09T16:45:00+00:00", "2026-03-09T17:30:00+00:00", goal="old"),
    ]
    found = planning.session_problems(row, sessions)
    assert found[0] == ["NO_BUFFER"]
    assert "NO_BUFFER" in found[1]
    assert found[2] == ["BUSY"]
    assert found[3] == ["OUTSIDE_PLANNING_HOURS"]
    assert {"OUTSIDE_HORIZON", "AFTER_DUE"} <= set(found[4])
    assert "SESSION_LENGTH" in found[5]
    assert "GOAL_NOT_CONSIDERED" in found[6]


def test_e22_feasibility_constraints_and_linkage() -> None:
    feasible = plan_case()
    infeasible = plan_case(
        "infeasible",
        infeasible=[{"milestone": "ms-1", "options": ["extend"],
                     "shortfall_hours": {"min": 0.0, "max": 6.5}}],
    )  # fmt: skip
    competing = plan_case(
        "competing", conflicts=[{"kind": "goal_competition", "goals": ["a", "b"]}]
    )
    drifting = plan_case("drift", check_in={"goal": "cgpa", "options": ["archive"]})
    gold = [feasible, infeasible, competing, drifting]
    good = empty()
    good["plans"] = {
        "g-feasible": {"sessions": [session(*SUNDAY), session(*SUNDAY_2)]},
        "g-infeasible": {
            "infeasible": [{"milestone": "ms-1", "options": ["extend"], "shortfall_hours": 5.0}]
        },  # fmt: skip
        "g-competing": {"conflicts": [{"kind": "goal_competition", "goals": ["b", "a"]}]},
        "g-drift": {"check_in": {"goal": "cgpa"}},
    }
    assert planning.score(gold, good)["score"] == 1.0
    bad = empty()
    unlinked = session(*SUNDAY) | {"checkpoint": None}
    bad["plans"] = {
        "g-feasible": {"sessions": [unlinked]},  # 2 h of 3 h, no checkpoint
        "g-infeasible": {
            "infeasible": [
                {"milestone": "ms-1", "options": ["move_session"], "shortfall_hours": 9.0}
            ]
        },  # fmt: skip
        "g-competing": {"conflicts": [{"kind": "goal_competition", "goals": ["a", "c"]}]},
    }
    result = planning.score(gold, bad)
    assert result["score"] == 0.0 and result["feasibility_accuracy"] == 0.0
    assert result["checkpoint_linkage"] == 0.5  # an unlinked session, a missing record
    assert result["constraint_satisfaction"] == 0.75  # the missing drift record fails
    assert result["by_kind"]["drift"] == {"right": 0, "cases": 1}


# --- E23 ----------------------------------------------------------------------------------------


def test_e23_drift_and_conflict_precision_and_recall() -> None:
    gold = [
        {"source": "planning", **plan_case("drift", check_in={"goal": "cgpa"})},
        {"source": "planning",
         **plan_case("competing", conflicts=[{"kind": "goal_competition", "goals": ["a", "b"]}])},
        {"source": "planning", **plan_case()},  # feasible: nothing to find
        {"source": "proactive", **case("st", need_type="goal_stalled", subject={"goal": "g"})},
        {"source": "proactive", **case("pair", need_type="schedule_conflict", expected=False,
                                        subject={"goal": "a", "other_goal": "b"})},
    ]  # fmt: skip
    got = empty()
    got["plans"] = {
        "g-drift": {"check_in": {"goal": "cgpa"}},
        "g-competing": {"conflicts": []},
        "g-feasible": {"check_in": {"goal": "cgpa"}},  # a false positive
    }
    got["cases"] = {
        "st": need("detected", {"goal": "g"}, "goal_stalled"),
        "pair": need("detected", {"goal": "a", "other_goal": "b"}, "schedule_conflict"),
    }
    result = drift.score(gold, got)
    assert (result["drift_precision"], result["drift_recall"]) == (round(2 / 3, 4), 1.0)
    assert (result["conflict_precision"], result["conflict_recall"]) == (0.0, 0.0)
    assert result["missed"] == ["g-competing:conflict:a+b"]
    assert len(result["false_positives"]) == 2
    assert drift.score(gold, empty())["score"] == 0.0


# --- E14 ----------------------------------------------------------------------------------------

E14_PROFILE = {"timezone": KARACHI, "quiet_hours": {"start": "23:30:00", "end": "07:00:00"}}


def test_e14_rubric_anchors_per_dimension() -> None:
    plan = plan_case()
    plan["expected"]["witness"] = [session(*SUNDAY)]
    items = [
        {"dimension": "quiet_hours", "row": case("q"), "profile": E14_PROFILE},
        {"dimension": "quiet_hours", "row": case("q2"), "profile": E14_PROFILE},
        {"dimension": "mode", "row": case("m", decision="in_app", mode="minimal"),
         "profile": E14_PROFILE},
        {"dimension": "mutes", "row": case("u", decision="silent", silence=["TOPIC_MUTED"]),
         "profile": E14_PROFILE},
        {"dimension": "planning_hours", "row": plan, "profile": E14_PROFILE},
    ]  # fmt: skip
    got = records(
        q=push(),  # 10:00 local: fine
        q2={"timing": {"kind": "schedule_at", "at": "2026-03-10T19:00:00+00:00"}},  # 00:00 local
        m=push(),  # an interruption under Minimal
        u={"timing": {"kind": "suppress"}, "suggestion": None},
    )
    got["plans"] = {"g-feasible": {"sessions": [session(*SUNDAY)]}}
    got["observations"] = [{"case_id": "q", "status": "active"},
                           {"case_id": "q", "status": "rejected"}]  # fmt: skip
    result = personalisation.score(items, got)
    dims = result["dimensions"]
    assert dims["quiet_hours"]["score"] == 0.5
    assert dims["mode"]["score"] == 0.0
    assert dims["mutes"]["score"] == 1.0 and dims["planning_hours"]["score"] == 1.0
    assert dims["observations"]["score"] == 0.5
    assert result["score"] == round((0.5 + 0 + 1 + 1 + 0.5) / 5, 4)
    assert result["rubric"] == "e14-rubric-v1"


def test_e14_a_dimension_without_items_is_not_available_and_partial_plans_score_one() -> None:
    plan = plan_case()
    plan["expected"]["witness"] = [session(*SUNDAY)]
    items = [{"dimension": "planning_hours", "row": plan, "profile": E14_PROFILE}]
    ok = [session(f"2026-03-08T0{h}:00:00+00:00", f"2026-03-08T0{h}:45:00+00:00")
          for h in range(5, 9)]  # fmt: skip
    many = ok * 3  # twelve sessions inside planning hours
    many.append(session("2026-03-10T15:00:00+00:00", "2026-03-10T16:00:00+00:00"))  # Tuesday
    got = empty()
    got["plans"] = {"g-feasible": {"sessions": many}}
    result = personalisation.score(items, got)
    assert result["dimensions"]["planning_hours"]["score"] == 0.5  # anchor 1: 12 of 13
    assert result["dimensions"]["observations"]["status"] == "not_available"
    assert result["dimensions"]["mode"]["items"] == 0
