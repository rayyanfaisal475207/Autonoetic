"""What a task read from Google sets off, inside the sync's transaction (MVP3 M3-02).

* **Goals (M3-05).** A linked task completed at Google finishes its milestone as
  ``provider_verified``, citing the evidence of the completion (REQ-4.13-02, -12). Nothing else
  does: an open task past its due date never completes anything (REQ-4.13-13), and the goal
  itself stays the user's to complete.
* **Commitments (M3-18).** A completed task settles the open commitments linked to it as
  ``done`` from evidence (``task_completed``), unless the user set their status.
* **Behaviour (M3-07).** A completion is the user's activity: it goes through
  ``behaviour.ingest.record``, which refuses it when Tasks is not eligible for planning or the
  user's product consent is off, and the user's behaviour refresh is pulled forward.

A refusal from either is expected and never fails the sync.
"""

import logging
from datetime import datetime

from autonoetic_contracts.events import TaskChange
from sqlalchemy.orm import Session

from autonoetic.behaviour.config import default_config
from autonoetic.behaviour.ingest import SourceNotApprovedError, record
from autonoetic.behaviour.jobs import request_refresh
from autonoetic.behaviour.normalize import task_completed
from autonoetic.commitments.evidence import task_completed as settle_commitments
from autonoetic.db.models import TaskRow, User
from autonoetic.goals.checkpoints import complete_from_provider
from autonoetic.goals.errors import GoalStateError
from autonoetic.tasks.store import completion_evidence, to_contract

logger = logging.getLogger(__name__)


def verify_milestone(session: Session, row: TaskRow, now: datetime) -> bool:
    """Finish the linked milestone from a completion read from Google. True if it did."""
    if row.milestone_id is None:
        return False
    evidence_id = completion_evidence(session, row, now)
    if evidence_id is None:
        return False
    try:
        with session.begin_nested():
            done = complete_from_provider(
                session, task=to_contract(row), evidence_id=evidence_id, now=now
            )
    except GoalStateError as exc:
        logger.info("task completion not applied to its milestone: %s", exc.code)
        return False
    return done is not None


def record_completion(session: Session, row: TaskRow, now: datetime) -> bool:
    """The completion as activity for behaviour observation. True if it is new."""
    if row.completed_at is None or row.source_item_id is None:
        return False
    user = session.get(User, row.user_id)
    if user is None:
        return False
    config = default_config()
    event = task_completed(
        row.user_id,
        task_id=row.id,
        evidence_id=row.source_item_id,  # the record it came from (M3-07: not ``evidence``)
        completed_at=row.completed_at,
        due=row.due_date if row.due_precision == "date" else row.due_at,
        user_tz=user.timezone,
        now=now,
        config_version=config.version,
        source_id=row.source_id,
        source_item_id=row.source_item_id,
        goal_id=row.goal_id,
    )
    try:
        with session.begin_nested():
            made = record(session, event, user_id=row.user_id, now=now, config=config)
    except SourceNotApprovedError as exc:
        logger.info("task completion not recorded as activity: %s", exc)
        return False
    if made:
        request_refresh(session, user_id=row.user_id, now=now)
    return made


def after_change(session: Session, row: TaskRow, change: TaskChange, now: datetime) -> None:
    if change is TaskChange.COMPLETED or (
        change is TaskChange.CREATED and row.completed_at is not None
    ):
        verify_milestone(session, row, now)
        record_completion(session, row, now)
        settle_commitments(session, row, now)
