"""What goes when a source is deleted (REQ-4.21-06; called by the deletion coordinator before
the item's evidence is removed).

* A goal still in the wording of a source, with no other evidence left, goes with everything
  that rests on it: its milestones, checkpoints, history and check-ins.
* A goal the user restated in their own words is theirs. It stays, loses the link, and its
  history loses the text that came from the source.
* A goal with other evidence stays and loses the link.
* A verified completion that rests on the item (a Google Task) goes. The milestone keeps its
  status: deleting the record of finished work does not undo the work.

Plans citing the item's evidence, or considering a goal that goes, are deleted too (M3-08,
``autonoetic.plans.cleanup``).
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.goals import GoalOrigin
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    CheckpointRow,
    Evidence,
    ExtractionProposalRow,
    GoalEvent,
    GoalEvidence,
    GoalRow,
)
from autonoetic.goals.store import (
    evidence_ids,
    goal_milestones,
    locked_goal,
    record,
    withdraw_checkins,
)


def _rowcount(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def remove_item_goals(session: Session, *, item_id: UUID, now: datetime) -> int:
    """Rows removed. Safe to repeat."""
    gone = list(session.scalars(select(Evidence.id).where(Evidence.source_item_id == item_id)))
    count = _rowcount(
        session.execute(
            delete(CheckpointRow).where(
                or_(CheckpointRow.source_item_id == item_id, CheckpointRow.evidence_id.in_(gone))
            )
        )
    )
    if not gone:
        return count
    # Plans citing the item's evidence go first (M3-08): they rest on what is being deleted.
    from autonoetic.plans.cleanup import remove_plans

    count += remove_plans(session, evidence_ids=gone)
    proposals = set(
        session.scalars(
            select(ExtractionProposalRow.id).where(ExtractionProposalRow.evidence_id.in_(gone))
        )
    )
    touched = session.scalars(
        select(GoalEvidence.goal_id)
        .where(GoalEvidence.evidence_id.in_(gone))
        .distinct()
        .order_by(GoalEvidence.goal_id)
    )
    for goal_id in list(touched):
        goal = locked_goal(session, goal_id)
        count += _rowcount(
            session.execute(
                delete(GoalEvidence).where(
                    GoalEvidence.goal_id == goal_id, GoalEvidence.evidence_id.in_(gone)
                )
            )
        )
        supported = bool(evidence_ids(session, goal_id))
        if not supported and not goal.user_stated:
            count += _remove(session, goal, now)
            continue
        # A goal the user typed keeps its text: the source only agreed with it.
        extracted = goal.origin == GoalOrigin.EXTRACTION_CONFIRMED.value
        if extracted and (not supported or goal.proposal_id in proposals):
            _forget_source_text(session, goal)
        if goal.proposal_id in proposals:
            goal.proposal_id = None
        if extracted and not supported:
            goal.origin = GoalOrigin.USER.value
        goal.updated_at = now
        goal.row_version += 1
        session.flush()
        record(session, goal, "evidence_removed", now, actor="system")
    session.execute(
        update(GoalEvent).where(GoalEvent.evidence_id.in_(gone)).values(evidence_id=None)
    )
    session.flush()
    return count


def _remove(session: Session, goal: GoalRow, now: datetime) -> int:
    from autonoetic.plans.cleanup import remove_plans

    milestones = goal_milestones(session, goal.id)
    removed_plans = remove_plans(session, evidence_ids=(), goal_ids=[goal.id])
    withdraw_checkins(session, [goal.id, *(m.id for m in milestones)], now)
    session.flush()
    removed = _rowcount(session.execute(delete(GoalRow).where(GoalRow.id == goal.id)))
    for row in (goal, *milestones):
        session.expunge(row)
    return removed + len(milestones) + removed_plans


def _forget_source_text(session: Session, goal: GoalRow) -> None:
    """The goal's text came from what is being deleted: its description (unless the user wrote
    one) and the history of what the source said go."""
    history = list(session.scalars(select(GoalEvent).where(GoalEvent.goal_id == goal.id)))
    edits = [e for e in history if e.event == "details_changed"]
    if not any("description" in (e.after or {}) for e in edits):
        goal.description = None
    for event in history:
        if event.event == "created":
            event.after = None
        elif event.event in ("details_changed", "target_changed"):
            event.before = None


def goal_residue(session: Session, item_id: UUID) -> int:
    """Rows still resting on the deleted item (part of E12's PostgreSQL count)."""
    links = session.scalar(
        select(func.count())
        .select_from(GoalEvidence)
        .join(Evidence, Evidence.id == GoalEvidence.evidence_id)
        .where(Evidence.source_item_id == item_id)
    )
    verified = session.scalar(
        select(func.count())
        .select_from(CheckpointRow)
        .where(CheckpointRow.source_item_id == item_id)
    )
    return int(links or 0) + int(verified or 0)
