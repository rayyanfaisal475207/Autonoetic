"""Grounded chat (MVP1 6): sessions, questions answered from the user's own evidence, citations.

``POST /chat/sessions/{id}/messages`` streams Server-Sent Events: ``run.started``, a
``run.status`` per stage, then either ``answer.delta`` per claim with an ``answer.citation`` per
evidence item and ``answer.completed``, or ``answer.abstained`` with its reason. The answer is
stored with its citations, its run and a trace of IDs and reason codes.

A conversation can be renamed and deleted (deletion is verified: no messages, citations, runs,
traces or feedback left), and an answer can be regenerated: the question is answered again as
a new answer that points at the one it replaces, which stays (REQ-4.9-01, REQ-4.9-13).

The ``condition`` field (A, B, B′, C) exists for the evaluation harness, and so do the
``graph`` and ``temporal`` switches (MVP2 6: C−graph and C−temporal switch one part of C off).
They are accepted only outside production environments; users always get C, whole.
"""

import logging
import time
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
from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from autonoetic.answers.labels import Label, labels
from autonoetic.answers.service import (
    LIMITS,
    AnswerDeps,
    AnswerResult,
    Condition,
    Released,
    Switches,
    answer_config,
    answer_run,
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
from autonoetic.deletion.chat import ChatSessionNotFoundError, delete_chat_session
from autonoetic.metrics import ANSWER_STAGE_SECONDS, GROUNDING_FAILURES
from autonoetic.observability import run_scope
from autonoetic.runs.record import RunSpec, record_run

router = APIRouter(prefix="/api/v1/chat")
log = logging.getLogger(__name__)
CONDITION_ENVIRONMENTS = frozenset({"local", "test", "eval", "demo"})


class ChatSessionIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)] = "New conversation"


class ChatSessionRename(BaseModel):
    # Optional so an unknown or foreign session is a 404 before the body is checked.
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class ChatSessionOut(BaseModel):
    id: UUID
    title: str
    created_at: datetime


class ChatMessageIn(BaseModel):
    # Optional so an unknown or foreign session is a 404 before the body is checked.
    content: Annotated[str, Field(min_length=1, max_length=2000)] | None = None
    condition: Condition | None = None
    # Evaluation only (F13 ablations, MVP2 6): False switches the graph retriever or temporal
    # memory off for this question. Left out: on.
    graph: bool | None = None
    temporal: bool | None = None
    # Only these of the user's sources answer (REQ-4.9-02). Left out or empty: every source
    # the answer may use. A source that is not the user's, or that may not be used, answers
    # nothing either way.
    source_ids: Annotated[list[UUID], Field(max_length=50)] | None = None


class ChatCitationOut(BaseModel):
    claim_index: int
    evidence_kind: str
    evidence_ref: UUID
    source_item_id: UUID | None
    # What kind of information the evidence is, and its uncertainty, conflict and stale
    # markers, as it stands now (REQ-4.10-03); None once the evidence is gone.
    info_type: str | None = None
    markers: list[str] = []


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
    retrieval_ms: float | None = None  # PERF-02
    first_token_ms: float | None = None  # PERF-03: to the first answer content sent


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
    regenerated_from: UUID | None = None
    trace: dict[str, Any] | None = None
    run: AgentRunOut | None = None
    # What the answer discloses (MVP2 6): ``missing_access`` (some of the user's sources could
    # not be used), ``stale`` and ``conflicting`` (about the evidence it cites).
    disclosures: list[str] = []
    # ``graph_unavailable``: the graph retriever answered from PostgreSQL (REQ-4.8-09).
    flags: list[str] = []
    # What the question asked that no evidence states: time, place, person, amount, status or
    # contact (REQ-4.9-06, -07). An abstention names them; a partial answer says it lacks them.
    missing_slots: list[str] = []


def get_answers(request: Request) -> AnswerDeps:
    deps: AnswerDeps = request.app.state.answers()
    return deps


def _session(session_db: Session, session_id: UUID) -> ChatSession:
    chat = session_db.get(ChatSession, session_id)  # RLS: another user's session is not found
    if chat is None or chat.archived_at is not None:
        raise ProblemError(
            404,
            ErrorCode.NOT_FOUND,
            "This conversation doesn't exist or was deleted. Reload the page.",
        )
    return chat


def _labels(
    session_db: Session, citations: list[MessageCitation], now: datetime
) -> dict[tuple[str, UUID], Label]:
    return labels(session_db, ((c.evidence_kind, c.evidence_ref) for c in citations), now)


def _out(
    message: ChatMessage,
    citations: list[MessageCitation],
    *,
    trace: dict[str, Any] | None = None,
    run: AgentRun | None = None,
    found: dict[tuple[str, UUID], Label] | None = None,
    recorded: dict[str, Any] | None = None,
) -> ChatMessageOut:
    found = found or {}
    recorded = recorded if recorded is not None else (trace or {})
    package = recorded.get("package") or {}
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
                info_type=found.get((c.evidence_kind, c.evidence_ref), Label(None)).info_type,
                markers=list(found.get((c.evidence_kind, c.evidence_ref), Label(None)).markers),
            )
            for c in sorted(citations, key=lambda c: (c.claim_index, str(c.evidence_ref)))
        ],
        run_id=message.run_id,
        regenerated_from=message.regenerated_from,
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
            retrieval_ms=run.retrieval_ms,
            first_token_ms=run.first_token_ms,
        )
        if run is not None
        else None,
        disclosures=list(recorded.get("disclosures") or []),
        flags=list(package.get("flags") or []),
        missing_slots=[
            slot
            for slot, state in ((recorded.get("sufficiency") or {}).get("slots") or {}).items()
            if state == "missing"
        ],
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


@router.patch(
    "/sessions/{chat_session_id}", response_model=ChatSessionOut, dependencies=[IdempotentDep]
)
def rename_session(
    chat_session_id: UUID, body: ChatSessionRename, ctx: ConsentedDep, engine: EngineDep
) -> ChatSessionOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        chat = _session(session, chat_session_id)
        if body.title is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter a title.")
        chat.title = body.title
        return ChatSessionOut(id=chat.id, title=chat.title, created_at=chat.created_at)


@router.delete("/sessions/{chat_session_id}", status_code=204, dependencies=[IdempotentDep])
def delete_session(
    chat_session_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """Delete the conversation, its answers' runs and traces, and feedback on them."""
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            delete_chat_session(
                session, user_id=ctx.user_id, chat_session_id=chat_session_id, now=clock.now()
            )
    except ChatSessionNotFoundError:
        raise ProblemError(
            404,
            ErrorCode.NOT_FOUND,
            "This conversation doesn't exist or was deleted. Reload the page.",
        ) from None
    return Response(status_code=204)


@router.get("/sessions/{chat_session_id}/messages", response_model=list[ChatMessageOut])
def list_messages(
    chat_session_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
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
        found = _labels(session, list(citations), clock.now())
        runs = [m.run_id for m in messages if m.run_id is not None]
        stored = (
            session.scalars(select(DecisionTrace).where(DecisionTrace.run_id.in_(runs))).all()
            if runs
            else []
        )
        traces = {t.run_id: t.trace for t in stored}
        return [
            _out(
                m,
                by_message.get(m.id, []),
                found=found,
                recorded=traces.get(m.run_id) if m.run_id else None,
            )
            for m in messages
        ]


@router.get("/messages/{message_id}", response_model=ChatMessageOut)
def get_message(
    message_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ChatMessageOut:
    """One message with its citations and trace (what was retrieved and why it answered)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        message = session.get(ChatMessage, message_id)
        if message is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This message doesn't exist or was deleted. Reload the page.",
            )
        citations = session.scalars(
            select(MessageCitation).where(MessageCitation.message_id == message_id)
        ).all()
        run = session.get(AgentRun, message.run_id) if message.run_id else None
        stored = session.get(DecisionTrace, message.run_id) if message.run_id else None
        trace = stored.trace if stored is not None else message.trace
        found = _labels(session, list(citations), clock.now())
        return _out(message, list(citations), trace=trace, run=run, found=found)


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
    regenerated_from: UUID | None = None,
) -> UUID:
    """Store the answer with its run (REQ-4.22-13) and, for a new question, the question
    itself. A regenerated answer stores no question: it points at the answer it replaces."""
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
        run.retrieval_ms = result.retrieval_ms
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
                regenerated_from=regenerated_from,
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


def _first_token(engine: Any, user_id: UUID, run_id: UUID, ms: float) -> None:
    """Record PERF-03 on the run once the first answer content is about to be sent."""
    with tenant_transaction(engine, user_id) as session:
        run = session.get(AgentRun, run_id)
        if run is not None:
            run.first_token_ms = round(ms, 3)


def _log_run(run_id: UUID, result: AnswerResult, trigger: str, started: float) -> None:
    """One JSON line per answer run, under its run ID and the request's trace (codes only)."""
    with run_scope(run_id):
        log.info(
            "answer run %s reason=%s grounding=%s trigger=%s %.0fms",
            result.status,
            result.reason_code or "-",
            result.grounding or "-",
            trigger,
            (time.perf_counter() - started) * 1000,
        )


def _observe(result: AnswerResult, trigger: str) -> None:
    if result.retrieval_ms is not None:
        ANSWER_STAGE_SECONDS.labels("retrieval", trigger).observe(result.retrieval_ms / 1000)
    if result.grounding == "partial":
        GROUNDING_FAILURES.labels("partial").inc()
    elif result.status == "abstained" and result.reason_code == "unsupported":
        GROUNDING_FAILURES.labels("unsupported").inc()


def _abstained(result: AnswerResult) -> AnswerAbstained:
    """The abstention, naming what the question asked that no evidence states (REQ-4.9-07)."""
    return AnswerAbstained(
        reason_code=result.reason_code or "not_stated",
        missing_slots=list(result.package.missing_slots),
    )


def _sse(event: BaseModel) -> str:
    name = event.model_dump()["event"]
    return f"event: {name}\ndata: {event.model_dump_json()}\n\n"


def _answer_stream(
    request: Request,
    engine: Any,
    *,
    user_id: UUID,
    data_class: DataClass,
    timezone: str,
    chat_session_id: UUID,
    question: str,
    condition: Condition,
    now: datetime,
    trigger: str,
    store_question: bool,
    regenerated_from: UUID | None = None,
    switches: Switches | None = None,
    sources: tuple[UUID, ...] = (),
) -> StreamingResponse:
    deps = get_answers(request)
    switches = switches or Switches()

    def stream() -> Iterator[str]:
        started = time.perf_counter()
        run_id = uuid7(now)
        early = deps.options.release == "first_claim"
        yield _sse(RunStarted(run_id=run_id, workflow=Workflow.CROSS_SOURCE_QA))
        stages_sent = 0
        first_ms: float | None = None  # PERF-03: when the first answer content was sent
        sent: list[Released] = []
        try:
            run = answer_run(
                deps,
                user_id=user_id,
                data_class=data_class,
                timezone=timezone,
                question=question,
                condition=condition,
                now=now,
                switches=switches,
                sources=sources,
            )
            while True:
                # The run scope is entered per step: the run yields between them.
                with run_scope(run_id):
                    try:
                        released = next(run)
                    except StopIteration as stop:
                        result: AnswerResult = stop.value
                        break
                if first_ms is None:
                    first_ms = (time.perf_counter() - started) * 1000
                for stage in released.stages[stages_sent:]:
                    yield _sse(RunStatus(stage=RunStage(stage)))
                stages_sent = len(released.stages)
                yield _sse(AnswerDelta(text=released.claim.text + " "))
                for citation in released.citations:
                    yield _sse(AnswerCitation(claim_index=released.index, evidence_id=citation.ref))
                sent.append(released)
        except Exception:  # noqa: BLE001 - reported to the client as a retryable run error
            log.exception("answer pipeline failed")
            yield _sse(RunError(code="internal_error", retryable=True))
            return
        _observe(result, trigger)
        for stage in result.stages[stages_sent:]:
            yield _sse(RunStatus(stage=RunStage(stage)))
        if early and result.status == "abstained":
            # An abstention is sent as soon as it is decided, then stored.
            first_ms = (time.perf_counter() - started) * 1000
            yield _sse(_abstained(result))
        version, config = answer_config(deps.gateway, deps.options, switches)
        message_id = _store(
            engine,
            user_id,
            chat_session_id,
            question if store_question else None,
            result,
            condition,
            now,
            run_id=run_id,
            trigger=trigger,
            config_version=version,
            config=config,
            regenerated_from=regenerated_from,
        )
        if result.status in ("answered", "abstained"):
            if first_ms is None:
                first_ms = (time.perf_counter() - started) * 1000
            _first_token(engine, user_id, run_id, first_ms)
            ANSWER_STAGE_SECONDS.labels("first_token", trigger).observe(first_ms / 1000)
        if result.status == "answered":
            for index, claim in enumerate(result.claims):
                if index < len(sent):
                    continue  # already sent: the same claim, grounded before it was shown
                yield _sse(AnswerDelta(text=claim.text + " "))
                for citation in (c for c in result.citations if c.claim_index == index):
                    yield _sse(AnswerCitation(claim_index=index, evidence_id=citation.ref))
            grounding = "partial" if result.grounding == "partial" else "pass"
            yield _sse(AnswerCompleted(message_id=message_id, grounding=grounding))
        elif result.status == "abstained":
            if not early:
                yield _sse(_abstained(result))
        else:
            yield _sse(RunError(code=result.reason_code or "model_error", retryable=True))
            _log_run(run_id, result, trigger, started)
            return
        ANSWER_STAGE_SECONDS.labels("answer", trigger).observe(time.perf_counter() - started)
        _log_run(run_id, result, trigger, started)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Session-Id": str(chat_session_id)},
    )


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
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Type a question first.")
    evaluation = body.condition is not None or body.graph is not None or body.temporal is not None
    if evaluation and settings.environment not in CONDITION_ENVIRONMENTS:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "conditions are for evaluation only")
    switches = Switches(graph=body.graph is not False, temporal=body.temporal is not False)
    return _answer_stream(
        request,
        engine,
        user_id=ctx.user_id,
        data_class=DataClass(ctx.data_class),
        timezone=timezone,
        chat_session_id=chat_session_id,
        question=body.content,
        condition=body.condition or Condition.C,
        now=clock.now(),
        trigger="evaluation" if evaluation else "user",
        store_question=True,
        switches=switches,
        sources=tuple(body.source_ids or ()),
    )


@router.post("/messages/{message_id}/regenerate", dependencies=[IdempotentDep])
def regenerate(
    message_id: UUID,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> StreamingResponse:
    """Answer the question again (REQ-4.9-13). The new answer is a new message pointing at this
    one, under the same condition; the question is not repeated and this answer stays."""
    with tenant_transaction(engine, ctx.user_id) as session:
        answer = session.get(ChatMessage, message_id)  # RLS: another user's is not found
        if answer is None or answer.role != "assistant":
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This answer doesn't exist or was deleted. Reload the page.",
            )
        _session(session, answer.session_id)
        question = session.scalars(
            select(ChatMessage)
            .where(
                ChatMessage.session_id == answer.session_id,
                ChatMessage.role == "user",
                tuple_(ChatMessage.created_at, ChatMessage.seq)
                < tuple_(answer.created_at, answer.seq),
            )
            .order_by(ChatMessage.created_at.desc(), ChatMessage.seq.desc())
            .limit(1)
        ).first()
        if question is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no question for this answer")
        user = session.get(User, ctx.user_id)
        timezone = user.timezone if user else "UTC"
        chat_session_id = answer.session_id
        condition = Condition(answer.condition) if answer.condition else Condition.C
        content = question.content
        stored = session.get(DecisionTrace, answer.run_id) if answer.run_id else None
        recorded = (stored.trace if stored is not None else {}).get("switches") or {}
        switches = Switches(
            graph=recorded.get("graph", True) is not False,
            temporal=recorded.get("temporal", True) is not False,
        )
        plan = (stored.trace if stored is not None else {}).get("plan") or {}
        sources = tuple(UUID(s) for s in plan.get("sources") or ())  # the same source filter
    return _answer_stream(
        request,
        engine,
        user_id=ctx.user_id,
        data_class=DataClass(ctx.data_class),
        timezone=timezone,
        chat_session_id=chat_session_id,
        question=content,
        condition=condition,
        now=clock.now(),
        trigger="regenerate",
        store_question=False,
        regenerated_from=message_id,
        switches=switches,
        sources=sources,
    )
