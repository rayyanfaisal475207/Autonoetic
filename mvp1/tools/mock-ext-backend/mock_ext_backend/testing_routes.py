"""Test-only routes (never part of the real API).

GET  /_inspect   every /ext/v1 request received (body as sent, auth redacted) + audit events
POST /_reset     forget everything (devices, tokens, events, faults, requests)
POST /_state     set backend state a test assumes (see StateUpdate)
POST /_commands  queue a command for the extension to pull
POST /_scenario  queue faults for the next N calls of an endpoint
POST /_clock     move the mock clock forward
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ext.sync import (
    Command,
    CommandType,
    DisconnectChoice,
    PrivacyRuleSet,
    ScoringContext,
)
from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from mock_ext_backend import auth, faults
from mock_ext_backend.context import Mock, get_mock
from mock_ext_backend.problems import ProblemError, validation_problem
from mock_ext_backend.state import AcceptedMetadata, Fault

router = APIRouter(prefix="/_", include_in_schema=False)

MockDep = Annotated[Mock, Depends(get_mock)]


class StateUpdate(BaseModel):
    """Fields mirror the ``context`` of the shared fixtures."""

    model_config = ConfigDict(extra="forbid")

    device_status: Literal["active", "revoked"] | None = None
    consent_status: Literal["active", "withdrawn"] | None = None
    current_consent_epoch: AwareDatetime | None = None
    accepted_metadata: list[UUID] | None = None
    tombstones: list[str] | None = None
    scoring_context: ScoringContext | None = None
    deletion_outcome: Literal["completed", "partially_failed"] | None = None


class CommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: CommandType
    rules: PrivacyRuleSet | None = None
    choice: DisconnectChoice | None = None


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: Annotated[str, Field(min_length=1, max_length=64)] = "*"
    fault: str
    times: Annotated[int, Field(ge=1, le=1000)] = 1
    retry_after_s: Annotated[int, Field(ge=1, le=3600)] | None = None


class ClockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    advance_s: Annotated[float, Field(ge=0)]


@router.get("/inspect")
async def inspect(mock: MockDep) -> dict[str, Any]:
    return {
        "requests": mock.state.requests,
        "audit": mock.state.audit,
        **auth.summary(mock),
        "tombstones": sorted(mock.state.tombstones),
        "acked_commands": sorted(str(c) for c in mock.state.acked_commands),
        "rules": mock.state.rules.model_dump(mode="json") if mock.state.rules else None,
        "identity_decisions": {str(k): v for k, v in mock.state.identity_decisions.items()},
    }


@router.post("/reset", status_code=204)
async def reset(mock: MockDep) -> None:
    mock.reset()


@router.post("/state", status_code=204)
async def set_state(update: StateUpdate, mock: MockDep) -> None:
    state = mock.state
    for device in state.devices.values():
        if update.device_status is not None:
            device.status = update.device_status
        if update.consent_status is not None:
            device.consent_status = update.consent_status
    if update.current_consent_epoch is not None:
        state.current_consent_epoch = update.current_consent_epoch
    for event_id in update.accepted_metadata or []:
        state.accepted_metadata[event_id] = AcceptedMetadata(url_id=None, privacy_level="full")
    state.tombstones.update(update.tombstones or [])
    if update.scoring_context is not None:
        state.scoring_context = update.scoring_context
    if update.deletion_outcome is not None:
        state.deletion_outcome = update.deletion_outcome


@router.post("/commands")
async def queue_command(body: CommandRequest, mock: MockDep) -> dict[str, str]:
    issued_at: datetime = mock.clock.now()
    try:
        command = Command(
            command_id=uuid4(),
            type=body.type,
            issued_at=issued_at,
            rules=body.rules,
            choice=body.choice,
        )
    except ValidationError as error:
        raise validation_problem(error) from error
    mock.state.commands[command.command_id] = command
    return {"command_id": str(command.command_id)}


@router.post("/scenario", status_code=204)
async def queue_fault(body: ScenarioRequest, mock: MockDep) -> None:
    if not faults.is_known(body.fault):
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, f"unknown fault {body.fault!r}")
    latency = (
        int(body.fault.removeprefix("latency:")) if body.fault.startswith("latency:") else None
    )
    mock.state.faults.append(
        Fault(
            endpoint=body.endpoint,
            fault=body.fault,
            times=body.times,
            retry_after_s=body.retry_after_s,
            latency_ms=latency,
        )
    )


@router.post("/clock")
async def move_clock(body: ClockRequest, mock: MockDep) -> dict[str, str]:
    return {"now": mock.clock.advance(body.advance_s).isoformat()}
