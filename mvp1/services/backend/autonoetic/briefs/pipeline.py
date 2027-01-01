"""The brief pipeline: steps 1–11 for one brief (step 12, feedback, is a route).

:func:`prepare_brief` runs the typed pipeline for a calendar event, a project or both:

* steps 1–8 in one read-only tenant transaction with the agents' write guards
  (``agents.policy.read_only_session``): the context, the meeting, the window, every slot,
  sufficiency;
* steps 9–10 outside any transaction: at most two model calls (generation and one retry);
* then one write transaction: the permission check of every evidence ID (no item from a source
  that may not be used), the run record (``agent_runs``, workflow ``meeting_brief``) and the
  brief, which retires the live brief for the same event.

Every step and model call is counted against the agents' run limits for the mode
(:data:`autonoetic.agents.limits.LIMITS`: 12 steps, 10 model calls and 30 s interactive; 20, 16
and 120 s background). A limit reached during generation gives the template brief, never an
error. With no source allowed for planning the run is recorded as abstained and the brief is
refused with the reason (REQ-4.12-03).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import time as clock_time
from typing import Any
from uuid import UUID

from autonoetic_contracts.briefs import (
    BriefConfidence,
    BriefQuestion,
    BriefSlot,
    GenerationMode,
    MeetingBriefDraft,
    MissingAccess,
    QuestionReason,
    SlotStatus,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from autonoetic.agents.errors import LimitReachedError
from autonoetic.agents.limits import LIMITS, Counters, RunBudget, RunMode
from autonoetic.agents.policy import read_only_session
from autonoetic.briefs import changes, slots
from autonoetic.briefs.context import (
    BriefContext,
    EvidenceIndex,
    NoAllowedSourcesError,
    inject_brief_context,
)
from autonoetic.briefs.from_slots import Frame
from autonoetic.briefs.generate import (
    R8_PROMPT,
    ROUTE,
    ShellGivenError,
    generate,
    prompt_of,
    template_draft,
)
from autonoetic.briefs.grounding import (
    feedback_for,
    merge,
    revalidate,
    unsupported,
    without,
)
from autonoetic.briefs.resolve import Meeting, resolve_meeting
from autonoetic.briefs.store import NewBrief, save
from autonoetic.briefs.window import DEFAULT, LOOKBACK, MIN_OVERLAP, Window, previous_window
from autonoetic.clock import Clock
from autonoetic.config import get_settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import CallContext, GatewayError, LlmGateway
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunSpec, RunUsage, Steps, record_run

WORKFLOW = "meeting_brief"
DELIVERY_LEAD = timedelta(hours=2)  # A19: fixed T−2 h until the Timing Engine (MVP 3)
GAPS = {
    BriefSlot.PROJECT_STATE: "What is the current state of this project?",
    BriefSlot.DOCUMENTS: "Which documents should be reviewed for this meeting?",
}
Trigger = str  # user | regenerate | background | change


class BriefRefusedError(Exception):
    """The brief can't be made: the reason is a code (``NO_ALLOWED_SOURCES``)."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


def brief_config(mode: RunMode, prompt: str = R8_PROMPT) -> tuple[str, dict[str, Any]]:
    """The configuration version of a brief run (QUAL-06), with the prompt it calls."""
    prompt_id, prompt_version = prompt_of(prompt)
    return config_version(
        WORKFLOW,
        {
            "prompt": {"id": prompt_id, "version": prompt_version, "route": ROUTE},
            "mode": mode.value,
            "limits": LIMITS[mode].as_dict(),
            "window": {
                "lookback_s": LOOKBACK.total_seconds(),
                "default_s": DEFAULT.total_seconds(),
                "min_overlap": MIN_OVERLAP,
            },
            "delivery_lead_s": DELIVERY_LEAD.total_seconds(),
            "max_documents": slots.MAX_DOCUMENTS,
        },
    )


@dataclass
class Gathered:
    """What steps 1–8 found."""

    ctx: BriefContext
    meeting: Meeting
    window: Window
    structured: MeetingBriefDraft
    template_points: list[Any]
    slot_status: dict[BriefSlot, SlotStatus]
    missing_access: list[MissingAccess]
    sufficient: bool
    index: EvidenceIndex = field(default_factory=EvidenceIndex)


@dataclass(frozen=True)
class BriefOutcome:
    brief_id: UUID
    run_id: UUID
    generation_mode: GenerationMode
    dropped_ineligible: int
    replaced: bool


def _timezone(session: Session, user_id: UUID) -> str:
    found = session.execute(
        text("SELECT timezone FROM users WHERE id = :u"), {"u": user_id}
    ).scalar()
    return str(found) if found else "UTC"


def _status(filled: bool, available: bool) -> SlotStatus:
    if filled:
        return SlotStatus.FILLED
    return SlotStatus.EMPTY if available else SlotStatus.UNAVAILABLE


def gather(
    session: Session,
    auth: AuthContext,
    budget: RunBudget,
    steps: Steps,
    *,
    run_id: UUID,
    mode: RunMode,
    now: datetime,
    event_id: UUID | None,
    project_id: UUID | None,
) -> Gathered:
    """Steps 1–8, read-only."""
    budget.take_step()
    with steps.step("authorize"):
        ctx = inject_brief_context(
            PolicyEnforcer(session, auth),
            run_id=run_id,
            mode=mode,
            timezone=_timezone(session, auth.user_id),
            now=now,
        )
    index = EvidenceIndex()
    budget.take_step()
    with steps.step("resolve"):
        meeting = resolve_meeting(session, ctx, event_id=event_id, project_id=project_id)
    budget.take_step()
    with steps.step("window"):
        window = previous_window(session, ctx, meeting)
    budget.take_step()
    with steps.step("slots"):
        purpose = slots.meeting_purpose(session, meeting, index)
        people = slots.participants(session, ctx, meeting, index)
        state = slots.project_state(session, ctx, meeting, index)
        due = slots.deadlines(session, ctx, meeting, index)
        docs = slots.linked_documents(session, ctx, meeting)
        documents = slots.documents_to_review(session, ctx, meeting, window, docs, index)
        missing = slots.missing_access(
            slots.source_states(session, ctx), slots.unselected_labels(session)
        )
        types = slots.allowed_source_types(session, ctx)
    budget.take_step()
    with steps.step("changes"):
        found_changes = changes.fact_changes(
            session, ctx, meeting, window, docs, index
        ) + changes.document_changes(session, ctx, meeting, window, docs, index)
    budget.take_step()
    with steps.step("commitments"):
        owed = changes.commitments(session, ctx, meeting, docs, index)
    budget.take_step()
    with steps.step("contradictions"):
        questions = (
            changes.project_question(meeting)
            + changes.conflict_questions(session, ctx, meeting, index)
            + changes.owner_questions(owed)
        )
    budget.take_step()
    with steps.step("sufficiency"):
        documented = bool(types & slots.DOCUMENT_SOURCES)
        meeting_filled = purpose is not None or (
            meeting.event is None and meeting.project is not None
        )
        status = {
            BriefSlot.MEETING: _status(meeting_filled, True),
            BriefSlot.PARTICIPANTS: _status(bool(people), meeting.event is not None),
            BriefSlot.PROJECT_STATE: _status(state is not None, documented),
            BriefSlot.CHANGES_SINCE_LAST: _status(bool(found_changes), documented),
            BriefSlot.COMMITMENTS: _status(bool(owed), documented),
            BriefSlot.DEADLINES: _status(bool(due), documented),
            BriefSlot.DOCUMENTS: _status(bool(documents), documented),
            BriefSlot.OPEN_QUESTIONS: _status(bool(questions), True),
        }
        sufficient = meeting_filled and (state is not None or bool(documents))
        if not sufficient:
            for slot, question in GAPS.items():
                if status[slot] is not SlotStatus.FILLED:
                    questions.append(
                        BriefQuestion(text=question, reason=QuestionReason.MISSING_EVIDENCE)
                    )
        structured = MeetingBriefDraft(
            meeting_purpose=purpose,
            participants=people,
            project_state=state,
            changes_since_last=found_changes,
            commitments=owed,
            deadlines=due,
            documents_to_review=documents,
            questions=questions,
        )
        points = changes.talking_points(found_changes, questions, owed)
    return Gathered(
        ctx=ctx,
        meeting=meeting,
        window=window,
        structured=structured,
        template_points=points,
        slot_status=status,
        missing_access=missing,
        sufficient=sufficient,
        index=index,
    )


def frame_of(gathered: Gathered) -> Frame:
    """The meeting as the brief prompts' pack describes it."""
    event, project, ctx = gathered.meeting.event, gathered.meeting.project, gathered.ctx
    start = ctx.now
    if event is not None and event.start_at is not None:
        start = event.start_at
    elif event is not None and event.start_date is not None:
        start = datetime.combine(event.start_date, clock_time(), tzinfo=ctx.now.tzinfo)
    title = event.title if event is not None else (project.display_name if project else "")
    return Frame(
        title=title or "Meeting",
        start=start,
        timezone=ctx.timezone,
        as_of=ctx.now,
        project=project.display_name if project else None,
        missing=list(gathered.missing_access),
    )


def compose(
    gathered: Gathered,
    gateway: LlmGateway,
    budget: RunBudget,
    steps: Steps,
    usage: RunUsage,
    trace: dict[str, Any],
    prompt: str = R8_PROMPT,
) -> tuple[MeetingBriefDraft, GenerationMode, str | None]:
    """Steps 9–10: the draft, how it was made, and the termination reason code."""
    template = template_draft(gathered.structured, gathered.template_points)
    budget.take_step()
    if not gathered.sufficient:
        budget.take_step()
        return template, GenerationMode.MINIMAL, "INSUFFICIENT_EVIDENCE"
    prompt_id, prompt_version = prompt_of(prompt)
    frame = frame_of(gathered) if prompt != R8_PROMPT else None
    ctx = CallContext(
        data_class=gathered.ctx.data_class,
        purpose="brief",
        prompt_id=prompt_id,
        prompt_version=prompt_version,
        user_id=gathered.ctx.user_id,
        usage=usage,
    )
    time_point = gathered.ctx.now.isoformat()
    feedback: str | None = None
    draft: MeetingBriefDraft | None = None
    attempts = 0
    try:
        with steps.step("generate", usage):
            budget.take_model_call()
            attempts += 1
            draft = generate(
                gateway, ctx, template, time_point=time_point, prompt=prompt, frame=frame
            )
        budget.take_step()
        with steps.step("ground", usage):
            found = unsupported(draft, gathered.structured, gathered.index)
            trace["unsupported_first"] = len(found)
            if found:
                feedback = feedback_for(found)
                budget.take_model_call()
                attempts += 1
                retry = generate(
                    gateway,
                    ctx,
                    template,
                    time_point=time_point,
                    feedback=feedback,
                    prompt=prompt,
                    frame=frame,
                )
                again = unsupported(retry, gathered.structured, gathered.index)
                trace["unsupported_retry"] = len(again)
                if again:
                    trace["model_attempts"] = attempts
                    return template, GenerationMode.STRUCTURED_ONLY, "GROUNDING_FAILED"
                draft = without(retry, again)
    except LimitReachedError as limit:
        trace["model_attempts"] = attempts
        return template, GenerationMode.TEMPLATE, limit.reason_code
    except ShellGivenError as shell:
        # REQ-4.22-06: the gateway's template step; the trace names the template.
        trace["model_attempts"] = attempts
        trace["template"] = shell.template
        trace["template_version"] = shell.template_version
        return template, GenerationMode.TEMPLATE, "MODEL_FAILED"
    except GatewayError as error:
        trace["model_attempts"] = attempts
        trace["model_error"] = type(error).__name__
        return template, GenerationMode.TEMPLATE, "MODEL_FAILED"
    trace["model_attempts"] = attempts
    return merge(template, draft), GenerationMode.MODEL, None


def _confidence(
    session: Session, gathered: Gathered, draft: MeetingBriefDraft, now: datetime
) -> BriefConfidence:
    versions = sorted(
        {r.ref for r in gathered.index.refs.values() if r.kind == "fact_version"}, key=str
    )
    rows = (
        session.execute(
            text("SELECT confidence, stale_after FROM fact_versions WHERE id = ANY(:ids)"),
            {"ids": versions},
        ).all()
        if versions
        else []
    )
    evidence = sum(r[0] for r in rows) / len(rows) if rows else 1.0
    fresh = sum(1 for r in rows if r[1] is None or r[1] > now) / len(rows) if rows else 1.0
    identities = [p.identity_confidence for p in draft.participants]
    project = gathered.meeting.project
    parts = [*identities, project.confidence if project else 0.5]
    entity = sum(parts) / len(parts)
    return BriefConfidence(
        evidence=round(min(max(evidence, 0.0), 1.0), 3),
        entity=round(min(max(entity, 0.0), 1.0), 3),
        freshness=round(fresh, 3),
    )


def prepare_brief(
    engine: Engine,
    gateway: LlmGateway,
    clock: Clock,
    auth: AuthContext,
    *,
    event_id: UUID | None = None,
    project_id: UUID | None = None,
    mode: RunMode = RunMode.INTERACTIVE,
    trigger: Trigger = "user",
    replace_reason: str = "regenerated",
    on_gathered: Callable[[Gathered], None] | None = None,
    prompt_version: str | None = None,
) -> BriefOutcome:
    """Make and store one brief. Raises ``EventNotFoundError`` / ``ProjectNotFoundError`` for
    an unknown or unusable event or project and :class:`BriefRefusedError` when no source may
    be used for planning (the run is recorded as abstained). ``prompt_version``:
    AUTONOETIC_BRIEF_PROMPT_VERSION (``generate.PROMPT_CHOICES``; the settings' when None)."""
    if event_id is None and project_id is None:
        raise ValueError("a brief is for a calendar event, a project or both")
    now = clock.now()
    run_id = uuid7(now)
    started = time.perf_counter()
    steps = Steps()
    usage = RunUsage()
    budget = RunBudget(LIMITS[mode], Counters(), clock)
    prompt = prompt_version or get_settings().brief_prompt_version
    version, config = brief_config(mode, prompt)
    spec = RunSpec(
        run_id=run_id,
        user_id=auth.user_id,
        workflow=WORKFLOW,
        trigger="system" if trigger in ("background", "change") else trigger,
        config_version=version,
        config=config,
        limits=LIMITS[mode].as_dict(),
    )
    trace: dict[str, Any] = {"mode": mode.value, "trigger": trigger}
    try:
        with read_only_session(engine, auth.user_id) as session:
            gathered = gather(
                session,
                auth,
                budget,
                steps,
                run_id=run_id,
                mode=mode,
                now=now,
                event_id=event_id,
                project_id=project_id,
            )
    except NoAllowedSourcesError as refused:
        with tenant_transaction(engine, auth.user_id) as session:
            record_run(
                session,
                spec,
                status="abstained",
                termination_reason=refused.reason_code,
                steps=steps.items,
                usage=None,
                latency_ms=round((time.perf_counter() - started) * 1000, 3),
                trace=trace,
                started_at=now,
                now=clock.now(),
            )
        raise BriefRefusedError(refused.reason_code) from refused
    if on_gathered is not None:
        on_gathered(gathered)
    draft, generation_mode, reason = compose(gathered, gateway, budget, steps, usage, trace, prompt)
    budget.take_step()  # step 11: delivery (store; the suggestion delivers at T−2 h)
    with tenant_transaction(engine, auth.user_id) as session:
        stored_at = clock.now()
        with steps.step("permission"):
            draft, dropped = revalidate(
                session, draft, gathered.index, stored_at, gathered.ctx.allowed_source_ids
            )
        meeting = gathered.meeting
        event = meeting.event
        brief_id = uuid7(stored_at)
        budget.sync_clock()
        trace.update(
            {
                "brief_id": str(brief_id),
                "generation_mode": generation_mode.value,
                "window": gathered.window.reason,
                "project_method": meeting.project.method if meeting.project else None,
                "slots": {k.value: v.value for k, v in gathered.slot_status.items()},
                "evidence": len(gathered.index.refs),
                "dropped_ineligible": dropped,
                "missing_access": len(gathered.missing_access),
                "limits_used": {
                    "steps": budget.counters.steps,
                    "model_calls": budget.counters.model_calls,
                },
            }
        )
        run = record_run(
            session,
            spec,
            status="partial" if generation_mode is GenerationMode.MINIMAL else "succeeded",
            termination_reason=reason,
            steps=steps.items,
            usage=usage,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            trace=trace,
            started_at=now,
            now=stored_at,
        )
        start = event.start_at if event is not None else None
        deliver_at = (
            start - DELIVERY_LEAD
            if start is not None and trigger in ("background", "change")
            else None
        )
        previous = session.execute(
            text(
                "SELECT 1 FROM meeting_briefs WHERE status <> 'outdated'"
                " AND calendar_event_id IS NOT DISTINCT FROM :e"
                " AND (:e IS NOT NULL OR project_entity_id = :p)"
            ),
            {
                "e": event.id if event else None,
                "p": meeting.project.entity_id if meeting.project else None,
            },
        ).first()
        stored_trigger = "regenerate" if trigger == "user" and previous else trigger
        save(
            session,
            NewBrief(
                brief_id=brief_id,
                user_id=auth.user_id,
                calendar_event_id=event.id if event else None,
                project_entity_id=meeting.project.entity_id if meeting.project else None,
                generation_mode=generation_mode,
                trigger=stored_trigger,
                event_start_at=start,
                window_start=gathered.window.start,
                generated_at=stored_at,
                deliver_at=deliver_at,
                agent_run_id=run.id,
                config_version=version,
                slot_status=gathered.slot_status,
                missing_access=gathered.missing_access,
                confidence=_confidence(session, gathered, draft, stored_at),
                draft=draft,
                index=gathered.index,
            ),
            replace_reason=replace_reason,
        )
    return BriefOutcome(brief_id, run_id, generation_mode, dropped, previous is not None)


def live_brief_id(session: Session, event_id: UUID) -> UUID | None:
    found = session.execute(
        text("SELECT id FROM meeting_briefs WHERE calendar_event_id = :e AND status <> 'outdated'"),
        {"e": event_id},
    ).scalar()
    return found if isinstance(found, UUID) else None
