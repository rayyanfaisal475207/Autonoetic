"""The onboarding interview (MVP3 M3-05; REQ-4.13-04).

* ``GET /onboarding`` — the questions, and whether the user has answered or skipped them.
* ``POST /onboarding`` — ``{skip: true}`` skips the interview; otherwise ``answers``, where a
  question left out (or null) is skipped. Goals become drafts; the rest become profile settings.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_profile import QuietHours
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import OnboardingInterview
from autonoetic.goals import onboarding
from autonoetic.goals.errors import GoalValueError
from autonoetic.goals.onboarding import QuestionType, WorkTime

router = APIRouter(prefix="/api/v1")


class QuestionOptionOut(BaseModel):
    value: str
    label: str


class QuestionOut(BaseModel):
    id: str  # the field of ``answers`` it fills
    type: QuestionType
    text: str
    options: list[QuestionOptionOut]
    follows: str | None  # ask it only when that question was answered
    skippable: Literal[True] = True


class OnboardingOut(BaseModel):
    status: Literal["not_started", "completed", "skipped"]
    questions_version: str
    questions: list[QuestionOut]
    answered: list[str]
    skipped: list[str]
    updated_at: datetime | None
    # Draft goals seeded by this submission, waiting for the user's confirmation.
    goal_ids: list[UUID] = []


class OnboardingAnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: Annotated[str, Field(max_length=200)] | None = None
    goal_date: date | None = None
    goal_done_when: Annotated[str, Field(max_length=1000)] | None = None
    second_goal: Annotated[str, Field(max_length=200)] | None = None
    work_times: Annotated[list[WorkTime], Field(max_length=3)] | None = None
    quiet_hours: QuietHours | None = None
    notification_mode: Literal["off", "minimal", "balanced", "high"] | None = None


class OnboardingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skip: bool = False
    answers: OnboardingAnswersIn = Field(default_factory=OnboardingAnswersIn)


def _out(row: OnboardingInterview | None, goal_ids: list[UUID] | None = None) -> OnboardingOut:
    return OnboardingOut(
        status=row.status if row else "not_started",
        questions_version=onboarding.QUESTIONS_VERSION,
        questions=[
            QuestionOut(
                id=q.id,
                type=q.type,
                text=q.text,
                options=[QuestionOptionOut(value=v, label=label) for v, label in q.options],
                follows=q.follows,
            )
            for q in onboarding.QUESTIONS
        ],
        answered=list(row.answered) if row else [],
        skipped=list(row.skipped) if row else [],
        updated_at=row.updated_at if row else None,
        goal_ids=goal_ids or [],
    )


@router.get("/onboarding", response_model=OnboardingOut)
def get_onboarding(ctx: ConsentedDep, engine: EngineDep) -> OnboardingOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _out(onboarding.interview(session, ctx.user_id))


@router.post("/onboarding", response_model=OnboardingOut, dependencies=[IdempotentDep])
def submit_onboarding(
    body: OnboardingIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> OnboardingOut:
    """Answer or skip. May be taken again; a goal the user already has is not added twice."""
    now = clock.now()
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            if body.skip:
                taken = onboarding.skip(session, user_id=ctx.user_id, now=now)
            else:
                a = body.answers
                taken = onboarding.submit(
                    session,
                    user_id=ctx.user_id,
                    answers=onboarding.Answers(
                        goal=a.goal,
                        goal_date=a.goal_date,
                        goal_done_when=a.goal_done_when,
                        second_goal=a.second_goal,
                        work_times=a.work_times,
                        quiet_hours=a.quiet_hours.model_dump() if a.quiet_hours else None,
                        notification_mode=a.notification_mode,
                    ),
                    now=now,
                )
            return _out(taken.interview, [g.id for g in taken.goals])
    except GoalValueError as exc:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, f"{exc.code}: {exc.message}") from exc
