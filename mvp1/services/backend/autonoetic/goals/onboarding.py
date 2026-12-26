"""The onboarding interview (REQ-4.13-04): seven typed questions, each one skippable, and the
whole interview skippable too.

The answers seed **draft** goals, which still wait for the user's confirmation like any other
draft (REQ-4.13-02), and the profile settings planning uses: the times the user likes to work,
quiet hours and how much Autonoetic may interrupt. Nothing is assumed for a skipped question:
the setting stays as it was. The row kept here records which questions were answered, not the
answers.

The interview can be taken again. A goal the user already has is not added twice.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.goals import GoalOrigin
from sqlalchemy.orm import Session

from autonoetic.db.models import GoalRow, OnboardingInterview, UserProfile
from autonoetic.goals.errors import GoalValueError
from autonoetic.goals.rules import title_key
from autonoetic.goals.store import create_goal, open_goal_titled
from autonoetic.policy.audit import Actor, write_audit

QUESTIONS_VERSION = "onboarding-v1"

QuestionType = Literal["text", "date", "choice", "multi_choice", "time_range"]


class WorkTime(StrEnum):
    """The user's stated work times, in their own time zone (planning reads them, M3-08)."""

    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


@dataclass(frozen=True)
class Question:
    id: str
    type: QuestionType
    text: str
    options: tuple[tuple[str, str], ...] = ()  # value, label
    follows: str | None = None  # asked only when that question was answered


QUESTIONS: tuple[Question, ...] = (
    Question("goal", "text", "What is one goal you want to reach in the next few months?"),
    Question("goal_date", "date", "When do you want to reach it?", follows="goal"),
    Question("goal_done_when", "text", "How will you know it is done?", follows="goal"),
    Question("second_goal", "text", "Is there another goal you are working towards?"),
    Question(
        "work_times",
        "multi_choice",
        "When do you like to do focused work?",
        (
            (WorkTime.MORNING, "Morning"),
            (WorkTime.AFTERNOON, "Afternoon"),
            (WorkTime.EVENING, "Evening"),
        ),  # fmt: skip
    ),
    Question("quiet_hours", "time_range", "When should Autonoetic never disturb you?"),
    Question(
        "notification_mode",
        "choice",
        "How much should Autonoetic suggest on its own?",
        (
            ("off", "Nothing"),
            ("minimal", "Only what is urgent"),
            ("balanced", "A balanced amount"),
            ("high", "As much as is useful"),
        ),  # fmt: skip
    ),
)


@dataclass(frozen=True)
class Answers:
    """``None`` is a skipped question."""

    goal: str | None = None
    goal_date: date | None = None
    goal_done_when: str | None = None
    second_goal: str | None = None
    work_times: list[WorkTime] | None = None
    quiet_hours: dict[str, str] | None = None
    notification_mode: str | None = None


@dataclass(frozen=True)
class Taken:
    interview: OnboardingInterview
    goals: list[GoalRow] = field(default_factory=list)


def interview(session: Session, user_id: UUID) -> OnboardingInterview | None:
    return session.get(OnboardingInterview, user_id)


def skip(session: Session, *, user_id: UUID, now: datetime) -> Taken:
    """The user skips the whole interview. A completed one stays completed."""
    row = session.get(OnboardingInterview, user_id, with_for_update=True)
    if row is None:
        row = _save(session, user_id, "skipped", [], [q.id for q in QUESTIONS], now)
    return Taken(row)


def submit(session: Session, *, user_id: UUID, answers: Answers, now: datetime) -> Taken:
    """Seed goals and settings from the questions that were answered."""
    given: dict[str, Any] = {q.id: getattr(answers, q.id) for q in QUESTIONS}
    for key in ("goal", "goal_done_when", "second_goal"):
        given[key] = (given[key] or "").strip() or None
    for q in QUESTIONS:
        if q.follows and given[q.id] is not None and given[q.follows] is None:
            raise GoalValueError("GOAL_MISSING", f"{q.id} was answered without {q.follows}")
    profile = session.get(UserProfile, user_id, with_for_update=True)
    if profile is None:
        raise GoalValueError("NO_PROFILE", "this account has no profile")

    goals: list[GoalRow] = []
    if given["goal"] is not None:
        goals.append(
            _goal(session, user_id, given["goal"], now, given["goal_date"], given["goal_done_when"])
        )
    if given["second_goal"] is not None:
        second = _goal(session, user_id, given["second_goal"], now)
        if all(g.id != second.id for g in goals):
            goals.append(second)

    settings = {
        "preferred_work_times": [w.value for w in WorkTime if w in (answers.work_times or [])],
        "quiet_hours": answers.quiet_hours,
        "notification_mode": answers.notification_mode,
    }
    source = {"preferred_work_times": "work_times"}
    changed = [
        name
        for name, value in settings.items()
        if given[source.get(name, name)] is not None and getattr(profile, name) != value
    ]
    for name in changed:
        setattr(profile, name, settings[name])
    if changed:
        profile.row_version += 1
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="profile.updated",
            user_id=user_id,
            target_type="user",
            target_id=str(user_id),
            details={"fields": sorted(changed)},
        )
    answered = [q.id for q in QUESTIONS if given[q.id] is not None]
    skipped = [q.id for q in QUESTIONS if given[q.id] is None]
    status = "completed" if answered else "skipped"
    return Taken(_save(session, user_id, status, answered, skipped, now), goals)


def _goal(
    session: Session,
    user_id: UUID,
    title: str,
    now: datetime,
    target_date: date | None = None,
    done_when: str | None = None,
) -> GoalRow:
    existing = open_goal_titled(session, title_key(title))
    if existing is not None:
        return existing
    return create_goal(
        session,
        user_id=user_id,
        title=title,
        target_date=target_date,
        completion_condition=done_when,
        origin=GoalOrigin.ONBOARDING,
        now=now,
    )


def _save(
    session: Session,
    user_id: UUID,
    status: str,
    answered: list[str],
    skipped: list[str],
    now: datetime,
) -> OnboardingInterview:
    row = session.get(OnboardingInterview, user_id)
    if row is None:
        row = OnboardingInterview(
            user_id=user_id,
            status=status,
            questions=QUESTIONS_VERSION,
            answered=answered,
            skipped=skipped,
            first_taken_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(row)
    else:
        if status == "completed" or row.status == "skipped":
            row.status, row.answered, row.skipped = status, answered, skipped
        row.questions, row.updated_at = QUESTIONS_VERSION, now
        row.row_version += 1
    session.flush()
    return row
