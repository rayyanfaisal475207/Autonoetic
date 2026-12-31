"""A commitment's status from evidence, and its links (REQ-4.19-04; MVP3 M3-18).

Evidence that settles an open commitment as ``done``:

* ``task_completed``: the task linked to it was completed (at Google, or marked done here).
* ``reply_sent``: the user sent a message in the email thread the commitment came from, after
  the message it came from. Only for a commitment the user owns: someone else's reply settles
  nothing for the user.
* ``user_mark``: the user marked it (``actions.set_status``); recorded as such.

A status the user set is never changed by evidence, and evidence never reopens anything. Each
change is audited (IDs and codes only). Nothing here contacts anyone.

Links: a commitment may be linked to a goal, a project (an entity of type ``project``) and a task
of the user's. Linking a task that rests on a goal links that goal too, unless one is chosen.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.commitments import views
from autonoetic.db.models import (
    Commitment,
    CommitmentEvidence,
    Entity,
    Evidence,
    GmailMessage,
    GoalRow,
    TaskRow,
)
from autonoetic.identity.features import canonical_id
from autonoetic.policy.audit import Actor, write_audit

TASK_COMPLETED = "task_completed"
REPLY_SENT = "reply_sent"
USER_MARK = "user_mark"
SENT_LABEL = "SENT"


class UnknownLinkError(Exception):
    """Not one of the user's goals, projects or tasks."""


def _settle(session: Session, commitment: Commitment, kind: str, ref: UUID, now: datetime) -> bool:
    if commitment.status != "open" or commitment.status_set_by == "user":
        return False
    commitment.status = "done"
    commitment.status_set_by = "evidence"
    commitment.status_evidence = kind
    commitment.status_evidence_ref = ref
    commitment.status_changed_at = now
    commitment.updated_at = now
    commitment.row_version += 1
    write_audit(
        session,
        at=now,
        actor=Actor.SYSTEM,
        action="commitment.status_from_evidence",
        user_id=commitment.user_id,
        target_type="commitment",
        target_id=str(commitment.id),
        details={"status": "done", "evidence": kind},
    )
    return True


def task_completed(session: Session, task: TaskRow, now: datetime) -> int:
    """The linked task was completed: its open commitments are done."""
    if task.status != "done":
        return 0
    settled = 0
    for c in session.scalars(
        select(Commitment)
        .where(Commitment.task_id == task.id, Commitment.confirmation != "rejected")
        .with_for_update()
    ):
        settled += _settle(session, c, TASK_COMPLETED, task.id, now)
    return settled


def _owned_by_user(session: Session, commitment: Commitment) -> bool:
    if commitment.owner_entity_id is None:
        return False
    owner = session.get(Entity, canonical_id(session, commitment.owner_entity_id))
    return owner is not None and views.state(commitment, owner.is_self) == "mine"


def reply_sent(session: Session, message: GmailMessage, now: datetime) -> int:
    """The user sent ``message``: open commitments of theirs that came from an earlier message
    of the same thread are done."""
    if SENT_LABEL not in (message.label_ids or []):
        return 0
    earlier = select(GmailMessage.source_item_id).where(
        GmailMessage.thread_id == message.thread_id,
        GmailMessage.source_id == message.source_id,
        GmailMessage.source_item_id != message.source_item_id,
    )
    if message.internal_at is not None:
        earlier = earlier.where(GmailMessage.internal_at < message.internal_at)
    rows = session.scalars(
        select(Commitment)
        .join(CommitmentEvidence, CommitmentEvidence.commitment_id == Commitment.id)
        .join(Evidence, Evidence.id == CommitmentEvidence.evidence_id)
        .where(
            Evidence.source_item_id.in_(earlier),
            Commitment.status == "open",
            Commitment.confirmation != "rejected",
        )
        .distinct()
    )
    settled = 0
    for c in rows:
        if _owned_by_user(session, c):
            settled += _settle(session, c, REPLY_SENT, message.source_item_id, now)
    return settled


def link(
    session: Session,
    *,
    commitment: Commitment,
    now: datetime,
    goal_id: UUID | None,
    project_entity_id: UUID | None,
    task_id: UUID | None,
) -> Commitment:
    """Replace the commitment's links (``None`` clears one). A completed linked task settles it
    at once, as later completions do."""
    task = session.get(TaskRow, task_id) if task_id else None
    if task_id is not None and task is None:
        raise UnknownLinkError("task")
    if goal_id is not None and session.get(GoalRow, goal_id) is None:
        raise UnknownLinkError("goal")
    if project_entity_id is not None:
        project = session.get(Entity, canonical_id(session, project_entity_id))
        if project is None or project.entity_type != "project" or project.status != "active":
            raise UnknownLinkError("project")
        project_entity_id = project.id
    if goal_id is None and task is not None:
        goal_id = task.goal_id
    commitment.goal_id, commitment.project_entity_id = goal_id, project_entity_id
    commitment.task_id = task_id
    commitment.updated_at = now
    commitment.row_version += 1
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="commitment.linked",
        user_id=commitment.user_id,
        target_type="commitment",
        target_id=str(commitment.id),
        details={
            "goal": goal_id is not None,
            "project": project_entity_id is not None,
            "task": task_id is not None,
        },
    )
    if task is not None:
        _settle_on_link(session, commitment, task, now)
    return commitment


def _settle_on_link(session: Session, commitment: Commitment, task: TaskRow, now: datetime) -> None:
    if task.status == "done":
        _settle(session, commitment, TASK_COMPLETED, task.id, now)
