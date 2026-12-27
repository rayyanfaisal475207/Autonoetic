"""Plans resting on deleted data (REQ-4.21-06, which names plans; WORK_PLAN G-09).

A plan cites evidence in its sessions, runner-up and infeasible items (``evidence_ids``).
When a source item is deleted, every plan that cites any of its evidence is deleted with its
sessions: a plan is a proposal, cheap to make again, and a partial plan would cite what no
longer exists. A goal removed with its source takes its sessions by cascade, and the plans that
considered it go here too. Called by M3-05's ``goals.cleanup.remove_item_goals``, before the
evidence itself is removed.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from autonoetic.db.models import Evidence, PlanProposalRow


def remove_plans(
    session: Session, *, evidence_ids: Collection[UUID], goal_ids: Collection[UUID] = ()
) -> int:
    """Delete the plans citing any of ``evidence_ids`` or considering any of ``goal_ids``."""
    conditions = []
    if evidence_ids:
        conditions.append(PlanProposalRow.evidence_ids.overlap(list(evidence_ids)))
    if goal_ids:
        conditions.append(PlanProposalRow.goal_ids.overlap(list(goal_ids)))
    if not conditions:
        return 0
    result = session.execute(delete(PlanProposalRow).where(or_(*conditions)))
    return int(getattr(result, "rowcount", 0) or 0)


def plan_residue(session: Session, item_id: UUID) -> int:
    """Plans still citing evidence of the deleted item (part of E12's PostgreSQL count)."""
    gone = list(session.scalars(select(Evidence.id).where(Evidence.source_item_id == item_id)))
    if not gone:
        return 0
    found = session.scalar(
        select(func.count())
        .select_from(PlanProposalRow)
        .where(PlanProposalRow.evidence_ids.overlap(gone))
    )
    return int(found or 0)
