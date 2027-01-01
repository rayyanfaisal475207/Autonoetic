"""The daily briefing (MVP3 M3-18; REQ-4.19-01). A demonstration workflow (BR-11).

* ``GET /briefing`` — the latest briefing (scheduled or on demand), or 404 when there is none.
* ``POST /briefing`` — a briefing now, on demand, whatever the notification mode (the user
  asked). Not put in the feed. 201.
* ``GET /briefing/settings`` — the configured time (local, default 08:00) and whether the
  scheduled briefing is on.
* ``PUT /briefing/settings`` ``{local_time?, enabled?}`` — change them; the next run is
  recomputed. In notification mode Off the scheduled briefing is skipped whatever this says.

Every item has its citations (``kind`` and ``id`` of the user's record, and the source item it
rests on where there is one). Without a connected calendar the briefing lists goals only and
``disclosure`` says why. Nothing here calls a model or contacts anyone.
"""

from datetime import date, datetime, time
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.briefing import service
from autonoetic.briefing.compose import SECTIONS
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DailyBriefingRow, ScheduledJob
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import provision_user, set_schedule

router = APIRouter(prefix="/api/v1/briefing")
KIND = "daily_briefing"
DEFAULT_TIME = time(8, 0)


class BriefingCitation(BaseModel):
    kind: str
    id: UUID
    source_item_id: UUID | None = None


class BriefingItem(BaseModel):
    id: str
    text: str
    citations: list[BriefingCitation]
    detail: dict[str, Any]


class BriefingOut(BaseModel):
    id: UUID
    local_date: date
    time_zone: str
    trigger: Literal["scheduled", "on_demand"]
    scope: Literal["full", "goals_only"]
    disclosure: str | None
    schedule: list[BriefingItem]
    priorities: list[BriefingItem]
    deadlines: list[BriefingItem]
    commitments: list[BriefingItem]
    conflicts: list[BriefingItem]
    focus: list[BriefingItem]
    generated_at: datetime
    notification_id: UUID | None
    config_version: str
    demonstration: bool = True  # a demonstration workflow (BR-11)


class BriefingSettingsOut(BaseModel):
    local_time: str  # HH:MM, the user's time zone
    enabled: bool
    next_run_at: datetime | None


class BriefingSettingsIn(BaseModel):
    local_time: time | None = None
    enabled: bool | None = None


def _item(raw: dict[str, Any]) -> BriefingItem:
    rest = {k: v for k, v in raw.items() if k not in ("id", "text", "citations")}
    return BriefingItem(
        id=raw["id"],
        text=raw["text"],
        citations=[BriefingCitation(**c) for c in raw.get("citations", [])],
        detail=rest,
    )


def briefing_out(row: DailyBriefingRow) -> BriefingOut:
    sections = {name: [_item(i) for i in row.sections.get(name, [])] for name in SECTIONS}
    return BriefingOut(
        id=row.id,
        local_date=row.local_date,
        time_zone=row.time_zone,
        trigger=row.trigger,
        scope=row.scope,
        disclosure=row.disclosure,
        generated_at=row.generated_at,
        notification_id=row.notification_id,
        config_version=row.config_version,
        **sections,
    )


@router.get("", response_model=BriefingOut)
def latest_briefing(ctx: ConsentedDep, engine: EngineDep) -> BriefingOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        row = service.latest(session)
        if row is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no briefing yet")
        return briefing_out(row)


@router.post("", response_model=BriefingOut, status_code=201, dependencies=[IdempotentDep])
def briefing_now(ctx: ConsentedDep, engine: EngineDep, clock: ClockDep) -> BriefingOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        row = service.build(session, user_id=ctx.user_id, now=clock.now(), trigger="on_demand")
        return briefing_out(row)


def _job(session: Session, user_id: UUID) -> ScheduledJob | None:
    return session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == KIND,
            ScheduledJob.job_key == "",
        )
    )


def _settings(job: ScheduledJob | None) -> BriefingSettingsOut:
    at = (job.local_time if job is not None else None) or DEFAULT_TIME
    return BriefingSettingsOut(
        local_time=at.strftime("%H:%M"),
        enabled=job.enabled if job is not None else True,
        next_run_at=job.next_run_at if job is not None else None,
    )


@router.get("/settings", response_model=BriefingSettingsOut)
def briefing_settings(ctx: ConsentedDep, engine: EngineDep) -> BriefingSettingsOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _settings(_job(session, ctx.user_id))


@router.put("/settings", response_model=BriefingSettingsOut, dependencies=[IdempotentDep])
def change_briefing_settings(
    body: BriefingSettingsIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
) -> BriefingSettingsOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        # The job is made when the scheduler first sees the user; make it now if it hasn't.
        provision_user(session, scheduling_config(), user_id=ctx.user_id, now=now)
        try:
            job = set_schedule(
                session,
                user_id=ctx.user_id,
                kind=KIND,
                now=now,
                enabled=body.enabled,
                local_time=body.local_time.replace(second=0, microsecond=0)
                if body.local_time
                else None,
            )
        except LookupError as exc:
            raise ProblemError(
                409,
                ErrorCode.CONFLICT,
                "The daily briefing can't be set up for this account right now. Try again later.",
            ) from exc
        response.headers["Cache-Control"] = "no-store"
        return _settings(job)
