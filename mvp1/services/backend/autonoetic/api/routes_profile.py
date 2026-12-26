"""Profile and session management (MVP1 1).

The profile covers the user's display settings and notification preferences. Session endpoints
let a user see where they are signed in, sign out one session, or sign out everywhere else
(Spec §14.6: revoke-sessions capability).
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import AppSession, User, UserProfile
from autonoetic.goals.onboarding import WorkTime
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.scheduling.jobs import realign_user

router = APIRouter(prefix="/api/v1")

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
LANGUAGES = frozenset({"en", "ur-Latn"})  # Spec §15: English primary, Roman Urdu secondary


class QuietHours(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str
    end: str

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, value: str) -> str:
        if not _HHMM.match(value):
            raise ValueError("use 24-hour HH:MM")
        return value


class ProfileOut(BaseModel):
    id: UUID
    email: str
    display_name: str
    timezone: str
    locale: str
    data_class: DataClass
    preferred_format: str | None
    notification_mode: str
    quiet_hours: QuietHours | None
    critical_opt_in: bool
    language_prefs: list[str]
    # The user's stated work times, from the onboarding interview or this profile (REQ-4.13-04).
    preferred_work_times: list[WorkTime]


class ProfileUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    timezone: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    locale: Annotated[str, Field(pattern=r"^[a-z]{2}(-[A-Za-z]{2,4})?$")] | None = None
    preferred_format: Literal["brief", "detailed", "bullets"] | None = None
    notification_mode: Literal["off", "minimal", "balanced", "high"] | None = None
    quiet_hours: QuietHours | None = None
    critical_opt_in: bool | None = None
    language_prefs: Annotated[list[str], Field(min_length=1, max_length=4)] | None = None
    preferred_work_times: Annotated[list[WorkTime], Field(max_length=3)] | None = None

    @field_validator("timezone")
    @classmethod
    def _iana_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("unknown IANA timezone") from exc
        return value

    @field_validator("language_prefs")
    @classmethod
    def _languages(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and not set(value) <= LANGUAGES:
            raise ValueError(f"supported languages: {sorted(LANGUAGES)}")
        return value

    @field_validator("preferred_work_times")
    @classmethod
    def _work_times(cls, value: list[WorkTime] | None) -> list[WorkTime]:
        if value is None:
            raise ValueError("send an empty list for no preference")
        return [w for w in WorkTime if w in value]


class SessionOut(BaseModel):
    id: UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    current: bool


def _profile_out(user: User, profile: UserProfile) -> ProfileOut:
    quiet = profile.quiet_hours or None
    return ProfileOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        timezone=user.timezone,
        locale=user.locale,
        data_class=DataClass(user.data_class),
        preferred_format=profile.preferred_format,
        notification_mode=profile.notification_mode,
        quiet_hours=QuietHours(**quiet) if quiet else None,
        critical_opt_in=profile.critical_opt_in,
        language_prefs=list(profile.language_prefs),
        preferred_work_times=[WorkTime(w) for w in profile.preferred_work_times],
    )


@router.get("/profile")
def get_profile(ctx: AuthDep, engine: EngineDep) -> ProfileOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        user = session.scalar(select(User))
        profile = session.get(UserProfile, ctx.user_id)
        if user is None or profile is None:
            raise ProblemError(401, ErrorCode.UNAUTHENTICATED)
        return _profile_out(user, profile)


USER_FIELDS = ("display_name", "timezone", "locale")


@router.patch("/profile")
def update_profile(
    body: ProfileUpdate, ctx: AuthDep, engine: EngineDep, clock: ClockDep
) -> ProfileOut:
    changes: dict[str, Any] = body.model_dump(exclude_unset=True)
    if not changes:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "no fields to update")
    with tenant_transaction(engine, ctx.user_id) as session:
        user = session.scalar(select(User))
        profile = session.get(UserProfile, ctx.user_id)
        if user is None or profile is None:
            raise ProblemError(401, ErrorCode.UNAUTHENTICATED)
        for field, value in changes.items():
            target: Any = user if field in USER_FIELDS else profile
            setattr(target, field, value)
        if any(f in USER_FIELDS for f in changes):
            user.row_version += 1
        if "timezone" in changes:
            # Scheduled jobs fire at local times in the user's zone (MVP3 M3-01, AS-12).
            realign_user(session, user_id=ctx.user_id, time_zone=user.timezone, now=clock.now())
        if any(f not in USER_FIELDS for f in changes):
            profile.row_version += 1
        write_audit(
            session,
            at=clock.now(),
            actor=Actor.USER,
            action="profile.updated",
            user_id=ctx.user_id,
            target_type="user",
            target_id=str(ctx.user_id),
            details={"fields": sorted(changes)},
        )
        session.flush()
        return _profile_out(user, profile)


@router.get("/sessions")
def list_sessions(ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> list[SessionOut]:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = session.scalars(
            select(AppSession)
            .where(AppSession.revoked_at.is_(None), AppSession.expires_at > now)
            .order_by(AppSession.created_at.desc())
        )
        return [
            SessionOut(
                id=s.id,
                created_at=s.created_at,
                last_seen_at=s.last_seen_at,
                expires_at=s.expires_at,
                current=s.id == ctx.session_id,
            )
            for s in rows
        ]


@router.post("/sessions/{session_id}/revoke", status_code=204)
def revoke_session(session_id: UUID, ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> None:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        result = session.execute(
            update(AppSession)
            .where(AppSession.id == session_id, AppSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="session.revoked",
            user_id=ctx.user_id,
            target_type="session",
            target_id=str(session_id),
        )


@router.post("/sessions/revoke-others", status_code=200)
def revoke_other_sessions(ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> dict[str, int]:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        result = session.execute(
            update(AppSession)
            .where(AppSession.id != ctx.session_id, AppSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        count = int(result.rowcount)  # type: ignore[attr-defined]
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="sessions.revoked_others",
            user_id=ctx.user_id,
            details={"count": count},
        )
    return {"revoked": count}
