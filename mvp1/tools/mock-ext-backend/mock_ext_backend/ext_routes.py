"""The data endpoints of ``/ext/v1`` (everything except sign-in, see ``auth``)."""

import hashlib
import json
from typing import Annotated, Any
from uuid import UUID, uuid4

from autonoetic_contracts.enums import RetentionTier
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ext.common import MAX_READABLE_TEXT_BYTES
from autonoetic_contracts.ext.events import (
    BatchRequest,
    BatchResult,
    ContentEvent,
    EventResult,
    EventStatus,
    FeedbackEvent,
    FeedbackType,
    MetadataEvent,
    ProcessingState,
)
from autonoetic_contracts.ext.lifecycle import (
    DISCONNECT_POLICY,
    ActivityItem,
    ActivityPage,
    ActivityProcessingState,
    DeletionRequest,
    DeletionScope,
    DeletionState,
    DeletionStatus,
    DisconnectRequest,
    DisconnectResult,
    ItemDeletionState,
    StatusFailure,
    SyncStatus,
)
from autonoetic_contracts.ext.review import (
    CorrectionState,
    IdentityDecision,
    IdentityReviewList,
    MemoryAction,
    MemoryActionType,
    MemoryPage,
)
from autonoetic_contracts.ext.sync import (
    CommandAck,
    CommandList,
    DisconnectChoice,
    ExtConfig,
    PrivacyRuleSet,
)
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from mock_ext_backend import faults
from mock_ext_backend.auth import DeviceDep, authenticate
from mock_ext_backend.context import Mock, get_mock
from mock_ext_backend.problems import ProblemError, as_object, validation_problem
from mock_ext_backend.state import AcceptedMetadata, Device

router = APIRouter(prefix="/ext/v1", dependencies=[Depends(authenticate)])

MockDep = Annotated[Mock, Depends(get_mock)]

# Fields that would carry page content. They must never appear on a metadata event.
CONTENT_FIELDS = frozenset({"readable_text", "text", "content", "html", "body", "page_text"})


def _json(model: BaseModel, status: int = 200) -> JSONResponse:
    return JSONResponse(model.model_dump(mode="json"), status_code=status)


def _audit(mock: Mock, kind: str, request: Request, detail: str) -> None:
    mock.state.audit.append(
        {
            "type": kind,
            "at": mock.clock.now().isoformat(),
            "path": request.url.path,
            "detail": detail,
        }
    )


async def _body(request: Request) -> tuple[Any, str]:
    raw = await request.body()
    try:
        return json.loads(raw), hashlib.sha256(raw).hexdigest()
    except json.JSONDecodeError as error:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "the body is not valid JSON"
        ) from error


def _idempotency_key(request: Request) -> str:
    key = request.headers.get("idempotency-key", "")
    if not 1 <= len(key) <= 200:
        raise ProblemError(
            400, ErrorCode.IDEMPOTENCY_KEY_REQUIRED, "send an Idempotency-Key header"
        )
    return key


def _cached(mock: Mock, scope: str, key: str, body_hash: str) -> JSONResponse | None:
    entry = mock.state.idempotency.get(f"{scope}:{key}")
    if entry is None:
        return None
    stored_hash, status, payload = entry
    if stored_hash != body_hash:
        raise ProblemError(
            409, ErrorCode.CONFLICT, "Idempotency-Key was reused with a different body"
        )
    return JSONResponse(payload, status_code=status)


def _remember(mock: Mock, scope: str, key: str, body_hash: str, response: JSONResponse) -> None:
    payload = json.loads(bytes(response.body))
    mock.state.idempotency[f"{scope}:{key}"] = (body_hash, response.status_code, payload)


def _check_install(device: Device, install_id: UUID) -> None:
    if install_id != device.install_id:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "install_id does not match this device"
        )


# --- events ---------------------------------------------------------------------------------


def _metadata_privacy_violation(event: Any) -> str | None:
    if not isinstance(event, dict):
        return None
    leaked = sorted(CONTENT_FIELDS & set(event))
    if leaked:
        return f"metadata event carries content field(s): {', '.join(leaked)}"
    if event.get("privacy_level") == "metadata_only" and event.get("content_version_id"):
        return "a metadata-only event claims a content_version_id"
    return None


_PROCESSING_TO_ACTIVITY = {
    ProcessingState.METADATA_ONLY: ActivityProcessingState.METADATA_ONLY,
    ProcessingState.ELIGIBLE: ActivityProcessingState.ELIGIBLE,
    ProcessingState.QUEUED_CONTENT: ActivityProcessingState.QUEUED,
}


def _record_activity(mock: Mock, event: MetadataEvent) -> None:
    previous = mock.state.activity.get(event.url_id)
    count = event.visit_count_in_session + (previous.visit_count if previous else 0)
    processing = _PROCESSING_TO_ACTIVITY[event.processing_state]
    if previous and previous.processing_state is ActivityProcessingState.PROCESSED:
        processing = ActivityProcessingState.PROCESSED
    mock.state.activity[event.url_id] = ActivityItem(
        url_id=event.url_id,
        domain=event.domain,
        normalized_url=event.normalized_url,
        title=event.title,
        last_observed_at=event.observed_at,
        visit_count=count,
        privacy_level=event.privacy_level,
        importance=event.importance,
        processing_state=processing,
        deletion_state=ItemDeletionState.ACTIVE,
    )


@router.post("/events:batch")
async def events_batch(request: Request, mock: MockDep, device: DeviceDep) -> Response:
    await faults.apply(request, mock.state, "events:batch")
    key = _idempotency_key(request)
    body, body_hash = await _body(request)
    if (cached := _cached(mock, "events:batch", key, body_hash)) is not None:
        return cached

    events = as_object(body).get("events")
    for raw in events if isinstance(events, list) else []:
        if (violation := _metadata_privacy_violation(raw)) is not None:
            _audit(mock, "privacy_violation", request, violation)
            raise ProblemError(422, ErrorCode.PRIVACY_VIOLATION, violation)
    try:
        batch = BatchRequest.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error

    results: list[EventResult] = []
    for event in batch.events:
        _check_install(device, event.install_id)
        if event.event_id in mock.state.seen_event_ids:
            results.append(EventResult(event_id=event.event_id, status=EventStatus.DUPLICATE))
            continue
        epoch = mock.state.current_consent_epoch
        if epoch is not None and event.consent_epoch < epoch:
            mock.state.rejected_events += 1
            results.append(
                EventResult(
                    event_id=event.event_id,
                    status=EventStatus.REJECTED,
                    code=ErrorCode.CONSENT_EPOCH_STALE,
                )
            )
            continue
        mock.state.seen_event_ids.add(event.event_id)
        mock.state.accepted_metadata[event.event_id] = AcceptedMetadata(
            url_id=event.url_id, privacy_level=event.privacy_level.value
        )
        mock.state.accepted_events += 1
        _record_activity(mock, event)
        results.append(EventResult(event_id=event.event_id, status=EventStatus.ACCEPTED))
    mock.state.last_success_at = mock.clock.now()
    response = _json(BatchResult(results=results))
    _remember(mock, "events:batch", key, body_hash, response)
    return response


@router.post("/content")
async def content(request: Request, mock: MockDep, device: DeviceDep) -> Response:
    await faults.apply(request, mock.state, "content")
    key = _idempotency_key(request)
    body, body_hash = await _body(request)
    if (cached := _cached(mock, "content", key, body_hash)) is not None:
        return cached
    raw = as_object(body)
    if raw.get("privacy_level") != "full":
        detail = "content is only accepted for privacy level full"
        _audit(mock, "privacy_violation", request, detail)
        raise ProblemError(422, ErrorCode.PRIVACY_VIOLATION, detail)
    text = raw.get("readable_text")
    if isinstance(text, str) and len(text.encode("utf-8")) > MAX_READABLE_TEXT_BYTES:
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "readable_text is larger than 100 KB")
    try:
        event = ContentEvent.model_validate(raw)
    except ValidationError as error:
        raise validation_problem(error) from error
    _check_install(device, event.install_id)

    if event.event_id in mock.state.content_events:
        return _json(EventResult(event_id=event.event_id, status=EventStatus.DUPLICATE), 202)
    accepted = mock.state.accepted_metadata.get(event.metadata_event_id)
    if (
        accepted is None
        or accepted.privacy_level != "full"
        or (accepted.url_id is not None and accepted.url_id != event.url_id)
    ):
        raise ProblemError(
            409, ErrorCode.METADATA_MISSING, "send and get the metadata event accepted first"
        )
    if event.content_version_id in mock.state.tombstones or event.url_id in mock.state.tombstones:
        raise ProblemError(409, ErrorCode.TOMBSTONED, "this content was deleted by the user")

    mock.state.content_events[event.event_id] = event.content_version_id
    if (item := mock.state.activity.get(event.url_id)) is not None:
        mock.state.activity[event.url_id] = item.model_copy(
            update={"processing_state": ActivityProcessingState.PROCESSED}
        )
    response = _json(EventResult(event_id=event.event_id, status=EventStatus.ACCEPTED), 202)
    _remember(mock, "content", key, body_hash, response)
    return response


@router.post("/feedback")
async def feedback(request: Request, mock: MockDep, device: DeviceDep) -> Response:
    await faults.apply(request, mock.state, "feedback")
    body, _ = await _body(request)
    try:
        event = FeedbackEvent.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    _check_install(device, event.install_id)
    if event.event_id in mock.state.feedback_events:
        return _json(EventResult(event_id=event.event_id, status=EventStatus.DUPLICATE))
    mock.state.feedback_events.add(event.event_id)
    url_id = event.target.url_id
    if event.feedback_type is FeedbackType.DELETE and url_id is not None:
        mock.state.tombstones.add(url_id)
        if (item := mock.state.activity.get(url_id)) is not None:
            mock.state.activity[url_id] = item.model_copy(
                update={"deletion_state": ItemDeletionState.DELETED}
            )
    return _json(EventResult(event_id=event.event_id, status=EventStatus.ACCEPTED))


# --- scoring context, config, rules, commands ------------------------------------------------


@router.get("/scoring-context")
async def scoring_context(request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "scoring-context")
    payload = mock.state.scoring_context.model_dump(mode="json")
    etag = '"' + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return JSONResponse(payload, headers={"ETag": etag})


@router.get("/config")
async def config(request: Request, mock: MockDep) -> ExtConfig:
    await faults.apply(request, mock.state, "config")
    return mock.state.config


@router.put("/privacy-rules", status_code=204)
async def privacy_rules(request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "privacy-rules")
    body, _ = await _body(request)
    try:
        rules = PrivacyRuleSet.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    current = mock.state.rules
    if current is not None and rules.rule_version < current.rule_version:
        raise ProblemError(409, ErrorCode.CONFLICT, "rule_version is older than the stored rules")
    mock.state.rules = rules
    return Response(status_code=204)


@router.get("/commands")
async def commands(request: Request, mock: MockDep) -> CommandList:
    await faults.apply(request, mock.state, "commands")
    pending = [
        c for c in mock.state.commands.values() if c.command_id not in mock.state.acked_commands
    ]
    return CommandList(commands=sorted(pending, key=lambda c: c.issued_at))


@router.post("/commands/{command_id}/ack", status_code=204)
async def ack_command(command_id: UUID, request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "commands/ack")
    body, _ = await _body(request)
    try:
        ack = CommandAck.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    if ack.command_id != command_id:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "command_id in the body must match the URL"
        )
    if command_id not in mock.state.commands:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    mock.state.acked_commands.add(command_id)
    return Response(status_code=204)


# --- deletion and disconnect -----------------------------------------------------------------


def _apply_deletion(mock: Mock, request: DeletionRequest) -> None:
    items = mock.state.activity
    if request.scope is DeletionScope.ITEM:
        targets = [request.url_id] if request.url_id else []
        if request.memory_id is not None:
            mock.state.memory.pop(request.memory_id, None)
    elif request.scope is DeletionScope.SITE:
        targets = [u for u, item in items.items() if item.domain == request.domain]
    elif request.scope is DeletionScope.PERIOD:
        start, end = request.period_start, request.period_end
        assert start is not None and end is not None  # noqa: S101 - guaranteed by the model
        targets = [u for u, item in items.items() if start <= item.last_observed_at < end]
    else:
        targets = list(items)
        mock.state.memory.clear()
    for url_id in targets:
        if url_id is None:
            continue
        mock.state.tombstones.add(url_id)
        items.pop(url_id, None)
    if request.content_version_id is not None:
        mock.state.tombstones.add(request.content_version_id)


def _deletion_view(mock: Mock, status: DeletionStatus) -> DeletionStatus:
    """Deletions run "in the background": the first read after creation reports the outcome."""
    if status.state is not DeletionState.IN_PROGRESS:
        return status
    if mock.state.deletion_outcome == "partially_failed":
        done = status.model_copy(
            update={"state": DeletionState.PARTIALLY_FAILED, "failed_stores": ["chroma"]}
        )
    else:
        done = status.model_copy(
            update={"state": DeletionState.COMPLETED, "completed_at": mock.clock.now()}
        )
    mock.state.deletions[status.deletion_id] = done
    return done


def _start_deletion(mock: Mock, request: DeletionRequest) -> DeletionStatus:
    if (existing := mock.state.deletion_requests.get(request.request_id)) is not None:
        return mock.state.deletions[existing]
    _apply_deletion(mock, request)
    status = DeletionStatus(
        deletion_id=uuid4(),
        scope=request.scope,
        state=DeletionState.IN_PROGRESS,
        requested_at=request.requested_at,
    )
    mock.state.deletions[status.deletion_id] = status
    mock.state.deletion_requests[request.request_id] = status.deletion_id
    return status


@router.post("/deletions")
async def deletions(request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "deletions")
    body, _ = await _body(request)
    try:
        deletion = DeletionRequest.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    return _json(_start_deletion(mock, deletion), 202)


@router.get("/deletions/{deletion_id}")
async def deletion_status(deletion_id: UUID, request: Request, mock: MockDep) -> DeletionStatus:
    await faults.apply(request, mock.state, "deletions/status")
    status = mock.state.deletions.get(deletion_id)
    if status is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return _deletion_view(mock, status)


@router.post("/disconnect")
async def disconnect(request: Request, mock: MockDep, device: DeviceDep) -> DisconnectResult:
    await faults.apply(request, mock.state, "disconnect")
    body, _ = await _body(request)
    try:
        req = DisconnectRequest.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    if (previous := mock.state.disconnects.get(req.request_id)) is not None:
        return DisconnectResult.model_validate(previous)
    deletion_id = None
    if req.choice is DisconnectChoice.STOP_AND_DELETE:
        deletion = DeletionRequest(
            request_id=req.request_id, scope=DeletionScope.ALL, requested_at=req.requested_at
        )
        deletion_id = _start_deletion(mock, deletion).deletion_id
    result = DisconnectResult(
        choice=req.choice,
        retained_data_policy=DISCONNECT_POLICY[req.choice],
        deletion_id=deletion_id,
    )
    device.disconnected = True
    # Events from before this point can never be accepted again (no silent back-fill).
    mock.state.current_consent_epoch = mock.clock.now()
    mock.state.disconnects[req.request_id] = result.model_dump(mode="json")
    return result


# --- status and activity -----------------------------------------------------------------------


@router.get("/status")
async def status(request: Request, mock: MockDep) -> SyncStatus:
    await faults.apply(request, mock.state, "status")
    now = mock.clock.now()
    open_deletions = sum(
        1 for d in mock.state.deletions.values() if d.state is not DeletionState.COMPLETED
    )
    failures = []
    if mock.state.rejected_events:
        failures.append(
            StatusFailure(
                code=ErrorCode.CONSENT_EPOCH_STALE, count=mock.state.rejected_events, last_at=now
            )
        )
    return SyncStatus(
        server_time=now,
        last_success_at=mock.state.last_success_at,
        accepted_last_24h=mock.state.accepted_events,
        rejected_last_24h=mock.state.rejected_events,
        content_processing=0,
        content_failed=0,
        open_deletions=open_deletions,
        failures=failures,
    )


def _page_bounds(cursor: str | None, limit: int, total: int) -> tuple[int, int, str | None]:
    start = int(cursor) if cursor and cursor.isdigit() else 0
    end = min(start + limit, total)
    return start, end, (str(end) if end < total else None)


@router.get("/activity")
async def activity(
    request: Request,
    mock: MockDep,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ActivityPage:
    await faults.apply(request, mock.state, "activity")
    items = sorted(mock.state.activity.values(), key=lambda i: i.last_observed_at, reverse=True)
    start, end, next_cursor = _page_bounds(cursor, limit, len(items))
    return ActivityPage(items=items[start:end], next_cursor=next_cursor)


# --- memory and identity review ------------------------------------------------------------------


@router.get("/memory")
async def memory(
    request: Request,
    mock: MockDep,
    tier: Annotated[RetentionTier | None, Query()] = None,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> MemoryPage:
    await faults.apply(request, mock.state, "memory")
    items = [m for m in mock.state.memory.values() if tier is None or m.tier is tier]
    items.sort(key=lambda m: m.updated_at, reverse=True)
    start, end, next_cursor = _page_bounds(cursor, 100, len(items))
    return MemoryPage(items=items[start:end], next_cursor=next_cursor)


@router.post("/memory/{memory_id}/actions")
async def memory_action(memory_id: UUID, request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "memory/actions")
    body, _ = await _body(request)
    try:
        action = MemoryAction.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    if action.request_id in mock.state.memory_actions:
        previous = mock.state.memory_actions[action.request_id]
        return Response(status_code=204) if previous is None else JSONResponse(previous)
    item = mock.state.memory.get(memory_id)
    if item is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    now = mock.clock.now()
    if action.action is MemoryActionType.DELETE:
        del mock.state.memory[memory_id]
        mock.state.memory_actions[action.request_id] = None
        return Response(status_code=204)
    if action.action is MemoryActionType.SAVE:
        item = item.model_copy(
            update={"saved": True, "tier": RetentionTier.DURABLE, "updated_at": now}
        )
    elif action.action is MemoryActionType.IGNORE:
        del mock.state.memory[memory_id]
        mock.state.memory_actions[action.request_id] = None
        return Response(status_code=204)
    else:
        item = item.model_copy(
            update={
                "label": action.corrected_label,
                "correction_state": CorrectionState.CORRECTED,
                "updated_at": now,
            }
        )
    mock.state.memory[memory_id] = item
    payload = item.model_dump(mode="json")
    mock.state.memory_actions[action.request_id] = payload
    return JSONResponse(payload)


@router.get("/identity-reviews")
async def identity_reviews(request: Request, mock: MockDep) -> IdentityReviewList:
    await faults.apply(request, mock.state, "identity-reviews")
    return IdentityReviewList(reviews=list(mock.state.identity_reviews.values()))


@router.post("/identity-reviews/{review_id}", status_code=204)
async def identity_decision(review_id: UUID, request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "identity-reviews/decision")
    body, _ = await _body(request)
    try:
        decision = IdentityDecision.model_validate(body)
    except ValidationError as error:
        raise validation_problem(error) from error
    if decision.request_id in mock.state.identity_decisions:
        return Response(status_code=204)
    if review_id not in mock.state.identity_reviews:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    # "not_sure" never merges and the review is not asked again.
    del mock.state.identity_reviews[review_id]
    mock.state.identity_decisions[decision.request_id] = decision.decision.value
    return Response(status_code=204)
