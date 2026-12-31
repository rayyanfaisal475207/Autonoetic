"""Drift's read of the plan-suggestion counts (REQ-4.13-14; MVP3 M3-15, M3-09).

Kept apart from ``feedback.store`` so that the drift rules, which the need detector imports, read
the counts without importing what the feedback handlers need (retrieval and embeddings).
"""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


def plan_deferrals(session: Session, goal_ids: Sequence[UUID], since: date) -> dict[UUID, int]:
    """Drift's input (REQ-4.13-14): per goal, the plan suggestions snoozed, put off or
    dismissed on or after ``since`` (a UTC day)."""
    if not goal_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT goal_id, sum(deferred + dismissed) FROM plan_suggestion_counts"
            " WHERE goal_id = ANY(:g) AND day >= :d GROUP BY goal_id"
        ),
        {"g": list(goal_ids), "d": since},
    )
    return {goal: int(n) for goal, n in rows}
