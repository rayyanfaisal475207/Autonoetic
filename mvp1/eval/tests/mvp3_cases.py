"""Hand-made MVP 3 gold rows and records for the M3-20 scorer and adapter tests."""

from typing import Any

from autonoetic_eval.mvp3.records import empty

Row = dict[str, Any]
T0 = "2026-03-10T10:00:00+05:00"  # 05:00 UTC
KARACHI = "Asia/Karachi"


def case(
    case_id: str,
    *,
    need_type: str = "commitment_due",
    subject: Row | None = None,
    expected: bool = True,
    decision: str = "now",
    level: str = "normal",
    windows: list[Row] | None = None,
    latest: str | None = "2026-03-11T00:00:00+05:00",
    silence: list[str] | None = None,
    acceptable: list[Row] | None = None,
    mention: list[str] | None = None,
    avoid: list[str] | None = None,
    mode: str = "balanced",
    open_needs: list[Row] | None = None,
    at: str = T0,
    reasons: list[str] | None = None,
) -> Row:
    kinds = {
        "now": ["deliver_now", "schedule_at"],
        "later": ["schedule_at"],
        "in_app": ["in_app_only"],
        "silent": ["suppress"],
    }[decision]
    return {
        "case_id": case_id,
        "at": at,
        "subject": subject or {"commitment": case_id},
        "need": {"type": need_type, "expected": expected, "reason_codes": reasons or []},
        "open_needs": open_needs or [],
        "delivery": {
            "decision": decision,
            "level": level if decision != "silent" else "silent",
            "acceptable_levels": [level] if decision != "silent" else ["silent"],
            "gate": None,
        },
        "timing": {
            "acceptable_kinds": kinds,
            "windows": windows
            if windows is not None
            else [{"from": "2026-03-10T05:00:00+00:00", "until": "2026-03-10T12:00:00+00:00"}],
            "latest_useful_at": latest,
        },
        "silence": {"reasons": silence or [], "silent": decision == "silent"},
        "recommendation": {
            "acceptable": acceptable or [],
            "should_mention": mention or [],
            "must_not_state": avoid or [],
            "example": None,
        },
        "allowed_evidence": {"sources": ["doc@1", "calendar:standup"]},
        "evidence": [{"source": "doc@1"}],
        "world_state": {"notification_mode": mode, "timezone": KARACHI},
    }


def records(**cases: Row) -> Row:
    out = empty()
    out["cases"] = dict(cases)
    return out


def need(status: str, subject: Row, need_type: str = "commitment_due") -> Row:
    return {"need": {"status": status, "need_type": need_type, "subject": subject}, "others": []}


ACCEPTABLE = [{"candidate_type": "confirm_deadline", "actions": ["draft_task", "none"]}]


def suggestion(text: str, **extra: Any) -> Row:
    return {"suggestion": {"candidate_type": "confirm_deadline", "action": "none", "text": text,
                           "sources": ["doc@1"], **extra}}  # fmt: skip


def push(at: str | None = None) -> Row:
    return {"timing": {"kind": "deliver_now", "at": at, "level": "normal"}}


def plan_case(kind: str = "feasible", **expected: Any) -> Row:
    return {
        "case_id": f"g-{kind}",
        "kind": kind,
        "at": "2026-03-08T09:45:00+05:00",
        "world_state": {"timezone": KARACHI},
        "constraints": {
            "buffer_minutes": 15,
            "hours_per_goal_per_day": 4.0,
            "sessions_per_goal_per_day": 2,
            "session_minutes": [45, 120],
            "planning_hours": [
                {"days": ["sun"], "start": "10:00:00", "end": "14:00:00"},
                {"days": ["mon"], "start": "20:00:00", "end": "22:30:00"},
            ],
            "quiet_hours": {"start": "23:30", "end": "07:00"},
        },  # fmt: skip
        "busy": [{"from": "2026-03-09T15:00:00+00:00", "until": "2026-03-09T15:30:00+00:00"}],
        "horizon": {"from": "2026-03-08T04:45:00+00:00", "until": "2026-03-15T04:45:00+00:00"},
        "goals": [
            {"goal": "cgpa", "milestone": "ms-1", "remaining_hours": 3.0, "due": "2026-03-13"}
        ],  # fmt: skip
        "excluded_goals": [{"goal": "old", "status": "abandoned"}],
        "expected": {
            "check_in": None,
            "conflicts": [],
            "infeasible": [],
            "witness": [],
            **expected,
        },  # fmt: skip
    }


def session(start: str, end: str, goal: str = "cgpa", milestone: str = "ms-1") -> Row:
    return {"goal": goal, "milestone": milestone, "start": start, "end": end,
            "checkpoint": milestone}  # fmt: skip


SUNDAY = ("2026-03-08T05:00:00+00:00", "2026-03-08T07:00:00+00:00")  # 10:00-12:00 local
SUNDAY_2 = ("2026-03-08T07:15:00+00:00", "2026-03-08T08:15:00+00:00")  # after the buffer
