"""Fault injection.

Two ways to make an endpoint fail:

* the ``X-Mock-Scenario`` request header, for tests that call the mock directly;
* ``POST /_scenario`` to queue faults for the next N calls of an endpoint (or ``*``), for
  end-to-end tests where the extension sends the requests and cannot add headers.

Faults: unauthorized, device_revoked, consent_withdrawn, contract_unsupported, tombstoned,
metadata_missing, payload_too_large, validation, rate_limited, server_error, unavailable and
``latency:<ms>`` (delays the call, then handles it normally). A dropped connection is simulated
by stopping the mock, not by a fault.
"""

import asyncio

from autonoetic_contracts.errors import ErrorCode
from fastapi import Request

from mock_ext_backend.problems import ProblemError
from mock_ext_backend.state import Fault, MockState

FAULTS: dict[str, tuple[int, ErrorCode]] = {
    "unauthorized": (401, ErrorCode.UNAUTHENTICATED),
    "device_revoked": (403, ErrorCode.DEVICE_REVOKED),
    "consent_withdrawn": (403, ErrorCode.CONSENT_WITHDRAWN),
    "contract_unsupported": (409, ErrorCode.CONTRACT_UNSUPPORTED),
    "tombstoned": (409, ErrorCode.TOMBSTONED),
    "metadata_missing": (409, ErrorCode.METADATA_MISSING),
    "payload_too_large": (413, ErrorCode.PAYLOAD_TOO_LARGE),
    "validation": (422, ErrorCode.VALIDATION_FAILED),
    "rate_limited": (429, ErrorCode.RATE_LIMITED),
    "server_error": (500, ErrorCode.INTERNAL_ERROR),
    "unavailable": (503, ErrorCode.SERVICE_UNAVAILABLE),
}
DEFAULT_RETRY_AFTER_S = 30


def is_known(fault: str) -> bool:
    if fault.startswith("latency:"):
        return fault.removeprefix("latency:").isdigit()
    return fault in FAULTS


def _take_queued(state: MockState, endpoint: str) -> Fault | None:
    for fault in state.faults:
        if fault.endpoint in (endpoint, "*") and fault.times > 0:
            fault.times -= 1
            if fault.times == 0:
                state.faults.remove(fault)
            return fault
    return None


async def apply(request: Request, state: MockState, endpoint: str) -> None:
    """Raise the injected fault for this call, if any."""
    header = request.headers.get("x-mock-scenario")
    queued = None if header else _take_queued(state, endpoint)
    name = header or (queued.fault if queued else None)
    if name is None:
        return
    if name.startswith("latency:"):
        await asyncio.sleep(int(name.removeprefix("latency:")) / 1000)
        return
    if name not in FAULTS:
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, f"unknown mock scenario {name!r}")
    status, code = FAULTS[name]
    retry_after = None
    if status in (429, 503):
        retry_after = (queued.retry_after_s if queued else None) or DEFAULT_RETRY_AFTER_S
    raise ProblemError(status, code, f"injected fault: {name}", retry_after_s=retry_after)
