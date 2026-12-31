"""Items that couldn't be processed (REQ-4.2-12, TC-4.2-03), and how a sync is going (REQ-4.2-08).

A dead-lettered ``sync_failures`` row with no ``resolution`` is an item the source could not
process: the connection card shows how many, and the user retries or discards them here (this
replaces the triage runbook's SQL).

* **Retry** marks the failures ``retried``, requires a full sync of the source, and queues one:
  every item is read again, the sink is idempotent, and an item that fails again is
  dead-lettered again as a new failure.
* **Discard** marks them ``discarded``: they no longer count, and nothing is read again.

Neither widens anything: a retry reads the same selection under the same scopes, and only for
a source that may be collected now.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import request_sync
from autonoetic.db.models import Source, SourceItem, SyncCursor, SyncFailure, SyncJob
from autonoetic.policy.audit import Actor, write_audit

Resolution = Literal["retried", "discarded"]


class SourceNotCollectingError(Exception):
    """A retry was asked for a source that is not being collected."""


def _unresolved(source_id: UUID) -> Select[SyncFailure]:
    return (
        select(SyncFailure)
        .join(SyncJob, SyncJob.id == SyncFailure.sync_job_id)
        .where(
            SyncJob.source_id == source_id,
            SyncFailure.dead_lettered_at.is_not(None),
            SyncFailure.resolution.is_(None),
        )
    )


def unresolved_count(session: Session, source_id: UUID) -> int:
    query = _unresolved(source_id).with_only_columns(func.count())
    return int(session.scalar(query) or 0)


def list_failures(session: Session, source_id: UUID) -> list[SyncFailure]:
    query = _unresolved(source_id).order_by(SyncFailure.dead_lettered_at, SyncFailure.id)
    return list(session.scalars(query))


def resolve_failures(
    session: Session,
    user_id: UUID,
    source: Source,
    resolution: Resolution,
    *,
    now: datetime,
    failure_ids: list[UUID] | None = None,
) -> int:
    """Retry or discard the source's unresolved failures (all, or the given ones). Returns how
    many were resolved."""
    if resolution == "retried" and (
        source.connection_status != "connected"
        or source.retained_data_policy != "usable"
        or source.retrieval_blocked_reason in ("excluded", "deleting", "consent_withdrawn")
    ):
        raise SourceNotCollectingError(source.connection_status)
    query = _unresolved(source.id).with_for_update(of=SyncFailure)
    if failure_ids is not None:
        query = query.where(SyncFailure.id.in_(failure_ids))
    failures = list(session.scalars(query))
    for failure in failures:
        failure.resolution = resolution
    if failures and resolution == "retried":
        cursor = session.get(SyncCursor, source.id, with_for_update=True)
        if cursor is not None:
            cursor.full_sync_required = True
        request_sync(session, user_id, source.id, "manual", now)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action=f"sync_failures.{resolution}",
        user_id=user_id,
        target_type="source",
        target_id=str(source.id),
        details={"failures": len(failures)},
    )
    return len(failures)


@dataclass(frozen=True)
class SyncProgress:
    """Counts of the current full read of the source and the runs since it began."""

    initial_complete: bool
    since: datetime | None
    runs: int
    items_seen: int
    items_changed: int
    items_deleted: int
    items_stored: int
    failed_items: int


def sync_progress(session: Session, source_id: UUID) -> SyncProgress:
    """REQ-4.2-08. The current full read began with the latest ``initial`` run (or the first
    run, when there was none); its counts are summed over every run since. Items are stored at
    the end of a run, so the counts move once per run."""
    since = session.scalar(
        select(func.max(SyncJob.started_at)).where(
            SyncJob.source_id == source_id, SyncJob.kind == "initial"
        )
    ) or session.scalar(select(func.min(SyncJob.started_at)).where(SyncJob.source_id == source_id))
    totals = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(SyncJob.items_seen), 0),
            func.coalesce(func.sum(SyncJob.items_changed), 0),
            func.coalesce(func.sum(SyncJob.items_deleted), 0),
        ).where(
            SyncJob.source_id == source_id,
            SyncJob.started_at >= since if since is not None else SyncJob.id.is_(None),
        )
    ).one()
    cursor = session.get(SyncCursor, source_id)
    stored = session.scalar(
        select(func.count())
        .select_from(SourceItem)
        .where(SourceItem.source_id == source_id, SourceItem.status != "deleted")
    )
    return SyncProgress(
        initial_complete=bool(cursor and cursor.value and not cursor.full_sync_required),
        since=since,
        runs=int(totals[0]),
        items_seen=int(totals[1]),
        items_changed=int(totals[2]),
        items_deleted=int(totals[3]),
        items_stored=int(stored or 0),
        failed_items=unresolved_count(session, source_id),
    )
