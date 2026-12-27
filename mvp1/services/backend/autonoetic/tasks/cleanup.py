"""The deletion cascade for tasks (REQ-4.21-03): a deleted item takes its task with it.

``deletion.service`` calls :func:`remove_item_tasks` while it deletes the item's rows, after
the goals and activity resting on the item are gone, and :func:`task_residue` when it checks
that nothing is left (E12). The task's versions go with it (``ON DELETE CASCADE``).
"""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import TaskRow, TaskVersionRow


def remove_item_tasks(session: Session, *, item_id: UUID) -> int:
    ids = list(session.scalars(select(TaskRow.id).where(TaskRow.source_item_id == item_id)))
    if not ids:
        return 0
    versions = session.scalar(
        select(func.count()).select_from(TaskVersionRow).where(TaskVersionRow.task_id.in_(ids))
    )
    session.execute(delete(TaskRow).where(TaskRow.id.in_(ids)))
    return len(ids) + int(versions or 0)


def task_residue(session: Session, item_id: UUID) -> int:
    tasks = session.scalar(
        select(func.count()).select_from(TaskRow).where(TaskRow.source_item_id == item_id)
    )
    versions = session.scalar(
        select(func.count())
        .select_from(TaskVersionRow)
        .join(TaskRow, TaskRow.id == TaskVersionRow.task_id)
        .where(TaskRow.source_item_id == item_id)
    )
    return int(tasks or 0) + int(versions or 0)
