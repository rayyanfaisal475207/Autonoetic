"""Grounded chat (MVP1 6): sessions, questions answered from the user's own evidence, citations.

``POST /chat/sessions/{id}/messages`` streams Server-Sent Events: ``run.started``, a
``run.status`` per stage, then either ``answer.delta`` per claim with an ``answer.citation`` per
evidence item and ``answer.completed``, or ``answer.abstained`` with its reason. The answer is
stored with its citations, its run and a trace of IDs and reason codes.

The ``condition`` field (A, B, B′, C) exists for the evaluation harness. It is accepted only
outside production environments; users always get C.
"""

import logging
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.sse import (
    AnswerAbstained,
    AnswerCitation,
    AnswerCompleted,
    AnswerDelta,
    RunError,
    RunStage,
    RunStarted,
    RunStatus,
    Workflow,
)
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.answers.service import (
    LIMITS,
    AnswerDeps,
    AnswerResult,
    Condition,
    answer_config,
    answer_question,
)
from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    AgentRun,
    ChatMessage,
    ChatSession,
    DecisionTrace,
    MessageCitation,
    User,
)
from autonoetic.runs.record import RunSpec, record_run

router = APIRouter(prefix="/api/v1/chat")
log = logging.getLogger(__name__)
CONDITION_ENVIRONMENTS = frozenset({"local", "test", "eval", "demo"})


class ChatSessionIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)] = "New conversation"


class ChatSessionOut(BaseModel):
    id: UUID
    title: str
    created_at: datetime


class ChatMessageIn(BaseModel):
    # Optional so an unknown or foreign session is a 404 before the body is checked.
    content: Annotated[str, Field(min_length=1, max_length=2000)] | None = None
    condition: Condition | None = None


class ChatCitationOut(BaseModel):
    claim_index: int
    evidence_kind: str
    evidence_ref: UUID
    source_item_id: UUID | None


class AgentRunOut(BaseModel):
    """The run that produced an answer (REQ-4.22-13): what ran, under which configuration."""

    id: UUID
    workflow: str
    trigger: str
    condition: str | None
    config_version: str
    status: str
    termination_reason: str | None
    steps: list[dict[str, Any]]
    model_calls: int
    limits: dict[str, Any]
    latency_ms: float | None


class ChatMessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    condition: str | None
    status: str | None
    grounding: str | None
    reason_code: str | None
    created_at: datetime
    claims: list[str]
    citations: list[ChatCitationOut]
    run_id: UUID | None = None
    trace: dict[str, Any] | None = None
    run: AgentRunOut | None = None


def get_answers(request: Request) -> AnswerDeps:
    deps: AnswerDeps = request.app.state.answers()
    return deps


def _session(session_db: Session, session_id: UUID) -> ChatSession:
    chat = session_db.get(ChatSession, session_id)  # RLS: another user's session is not found
    if chat is None or chat.archived_at is not None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such conversation")
    return chat


def _out(
    message: ChatMessage,
    citations: list[MessageCitation],
    *,
    trace: dict[str, Any] | None = None,
    run: AgentRun | None = None,
) -> ChatMessageOut:
    return ChatMessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        condition=message.condition,
        status=message.status,
        grounding=message.grounding,
        reason_code=message.reason_code,
        created_at=message.created_at,
        claims=list(message.claims or []),
        citations=[
            ChatCitationOut(
                claim_index=c.claim_index,
                evidence_kind=c.evidence_kind,
                evidence_ref=c.evidence_ref,
                source_item_id=c.source_item_id,
            )
            for c in sorted(citations, key=lambda c: (c.claim_index, str(c.evidence_ref)))
        ],
        run_id=message.run_id,
        trace=trace,
        run=AgentRunOut(
            id=run.id,
            workflow=run.workflow,
            trigger=run.trigger,
            condition=run.condition,
            config_version=run.config_version,
            status=run.status,
            termination_reason=run.termination_reason,
            steps=list(run.steps),
            model_calls=run.model_calls,
            limits=dict(run.limits),
            latency_ms=run.latency_ms,
        )
        if run is not None
        else None,
    )


@router.post(
    "/sessions", status_code=201, response_model=ChatSessionOut, dependencies=[IdempotentDep]
)
def create_session(
    body: ChatSessionIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ChatSessionOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        chat = ChatSession(
            id=uuid7(clock.now()),
            user_id=ctx.user_id,
            title=body.title,
            created_at=clock.now(),
            archived_at=None,
        )
        session.add(chat)
    return ChatSessionOut(id=chat.id, title=chat.title, created_at=chat.created_at)


@router.get("/sessions", response_model=list[ChatSessionOut])
def list_sessions(ctx: ConsentedDep, engine: EngineDep) -> list[ChatSessionOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = session.scalars(
            select(ChatSession)
            .where(ChatSession.archived_at.is_(None))
            .order_by(ChatSession.created_at)
        ).all()
        return [ChatSessionOut(id=r.id, title=r.title, created_at=r.created_at) for r in rows]


@router.get("/sessions/{chat_session_id}/messages", response_model=list[ChatMessageOut])
def list_messages(
    chat_session_id: UUID, ctx: ConsentedDep, engine: EngineDep
) -> list[ChatMessageOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        _session(session, chat_session_id)
        messages = session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session_id)
            .order_by(ChatMessage.created_at, ChatMessage.seq)
        ).all()
        citations = (
            session.scalars(
                select(MessageCitation).where(
                    MessageCitation.message_id.in_([m.id for m in messages])
                )
            ).all()
            if messages
            else []
        )
        by_message: dict[UUID, list[MessageCitation]] = {}
        for c in citations:
            by_message.setdefault(c.message_id, []).append(c)
        return [_out(m, by_message.get(m.id, [])) for m in messages]


@router.get("/messages/{message_id}", response_model=ChatMessageOut)
def get_message(message_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> ChatMessageOut:
    """One message with its citations and trace (what was retrieved and why it answered)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        message = session.get(ChatMessage, message_id)
        if message is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such message")
        citations = session.scalars(
            select(MessageCitation).where(MessageCitation.message_id == message_id)
        ).all()
        run = session.get(AgentRun, message.run_id) if message.run_id else None
        stored = session.get(DecisionTrace, message.run_id) if message.run_id else None
        trace = stored.trace if stored is not None else message.trace
        return _out(message, list(citations), trace=trace, run=run)


RUN_STATUS = {"answered": "succeeded", "abstained": "abstained", "error": "failed"}


def _store(
    engine: Any,
    user_id: UUID,
    session_id: UUID,
    question: str | None,
    result: AnswerResult,
    condition: Condition,
    now: datetime,
    *,
    run_id: UUID,
    trigger: str,
    config_version: str,
    config: dict[str, Any],
) -> UUID:
    """Store the answer with its run (REQ-4.22-13) and, for a new question, the question
    itself."""
    with tenant_transaction(engine, user_id) as session:
        run = record_run(
            session,
            RunSpec(
                run_id=run_id,
                user_id=user_id,
                workflow="cross_source_qa",
                trigger=trigger,
                config_version=config_version,
                config=config,
                limits=LIMITS,
                condition=condition.value,
            ),
            status=RUN_STATUS.get(result.status, "failed"),
            termination_reason=result.reason_code
            or ("partial_grounding" if result.grounding == "partial" else None),
            steps=result.steps.items,
            usage=result.usage,
            latency_ms=result.latency_ms,
            trace=result.trace,
            started_at=now,
            now=now,
        )
        if question is not None:
            session.add(
                ChatMessage(
                    id=uuid7(now),
                    user_id=user_id,
                    session_id=session_id,
                    role="user",
                    content=question,
                    condition=None,
                    status=None,
                    grounding=None,
                    reason_code=None,
                    trace={},
                    created_at=now,
                )
            )
        answer_id = uuid7(now)
        session.add(
            ChatMessage(
                id=answer_id,
                user_id=user_id,
                session_id=session_id,
                role="assistant",
                content=result.text,
                condition=condition.value,
                status=result.status,
                grounding=result.grounding,
                reason_code=result.reason_code,
                trace={},  # the decision trace is stored with the run
                claims=[c.text for c in result.claims],
                created_at=now,
                run_id=run.id,
            )
        )
        session.flush()
        seen = set()
        for c in result.citations:
            key = (c.claim_index, c.kind, c.ref)
            if key in seen:
                continue
            seen.add(key)
            session.add(
                MessageCitation(
                    message_id=answer_id,
                    claim_index=c.claim_index,
                    evidence_kind=c.kind,
                    evidence_ref=c.ref,
                    source_item_id=c.source_item_id,
                    user_id=user_id,
                )
            )
    return answer_id


def _sse(event: BaseModel) -> str:
    name = event.model_dump()["event"]
    return f"event: {name}\ndata: {event.model_dump_json()}\n\n"


@router.post("/sessions/{chat_session_id}/messages", dependencies=[IdempotentDep])
def ask(
    chat_session_id: UUID,
    body: ChatMessageIn,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> StreamingResponse:
    with tenant_transaction(engine, ctx.user_id) as session:
        _session(session, chat_session_id)
        user = session.get(User, ctx.user_id)
        timezone = user.timezone if user else "UTC"
    if body.content is None:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "content is required")
    condition = body.condition or Condition.C
    if body.condition is not None and settings.environment not in CONDITION_ENVIRONMENTS:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "conditions are for evaluation only")
    now = clock.now()
    question = body.content
    deps = get_answers(request)
    data_class = DataClass(ctx.data_class)

    def stream() -> Iterator[str]:
        run_id = uuid7(now)
        yield _sse(RunStarted(run_id=run_id, workflow=Workflow.CROSS_SOURCE_QA))
        try:
            result = answer_question(
                deps,
                user_id=ctx.user_id,
                data_class=data_class,
                timezone=timezone,
                question=question,
                condition=condition,
                now=now,
            )
        except Exception:  # noqa: BLE001 - reported to the client as a retryable run error
            log.exception("answer pipeline failed")
            yield _sse(RunError(code="internal_error", retryable=True))
            return
        for stage in result.stages:
            yield _sse(RunStatus(stage=RunStage(stage)))
        version, config = answer_config(deps.gateway)
        message_id = _store(
            engine,
            ctx.user_id,
            chat_session_id,
            question,
            result,
            condition,
            now,
            run_id=run_id,
            trigger="evaluation" if body.condition is not None else "user",
            config_version=version,
            config=config,
        )
        if result.status == "answered":
            for index, claim in enumerate(result.claims):
                yield _sse(AnswerDelta(text=claim.text + " "))
                for citation in (c for c in result.citations if c.claim_index == index):
                    yield _sse(AnswerCitation(claim_index=index, evidence_id=citation.ref))
            grounding = "partial" if result.grounding == "partial" else "pass"
            yield _sse(AnswerCompleted(message_id=message_id, grounding=grounding))
        elif result.status == "abstained":
            yield _sse(AnswerAbstained(reason_code=result.reason_code or "not_stated"))
        else:
            yield _sse(RunError(code=result.reason_code or "model_error", retryable=True))

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Session-Id": str(chat_session_id)},
    )
