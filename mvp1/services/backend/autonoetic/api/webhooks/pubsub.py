"""``POST /api/v1/webhooks/pubsub``: Gmail notifications through Pub/Sub push (MVP2 11).

Verification, deduplication and the sync request are in ``autonoetic.push.inbound``; the OIDC
token is checked before the body is used. Answers: 204 handled (also a redelivery, and a push
for a mailbox the app doesn't watch, so Pub/Sub stops redelivering it), 400 not a Gmail push,
401 an invalid token (audited), 404 Gmail push not configured here, 413 a body over 64 KiB,
429 over the rate limit, 503 Google's keys unavailable (Pub/Sub retries).
"""

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from autonoetic.api.errors import ProblemError
from autonoetic.api.rate_limits import client_ip, enforce_rate_limit
from autonoetic.api.webhooks.google import answer
from autonoetic.auth.passwords import hash_client_value
from autonoetic.config import Settings
from autonoetic.metrics import WEBHOOK_DELIVERIES
from autonoetic.push.inbound import Outcome, receive_pubsub
from autonoetic.push.oidc import OidcVerifier

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

MAX_BODY_BYTES = 64 * 1024  # a Gmail push is a few hundred bytes
ENVELOPE_SCHEMA = {
    "type": "object",
    "required": ["message"],
    "properties": {
        "message": {
            "type": "object",
            "required": ["data", "messageId"],
            "properties": {
                "data": {"type": "string", "description": "base64 JSON {emailAddress, historyId}"},
                "messageId": {"type": "string"},
                "publishTime": {"type": "string"},
            },
        },
        "subscription": {"type": "string"},
    },
}


@router.post(
    "/pubsub",
    status_code=204,
    responses={400: {}, 401: {}, 404: {}, 413: {}, 429: {}, 503: {}},
    summary="Gmail push notification through Pub/Sub",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": ENVELOPE_SCHEMA}},
        }
    },
)
async def pubsub_push_notification(request: Request) -> Response:
    """Pub/Sub posts here when a message carrying a selected label changes. A verified push
    only asks for the mailbox's usual incremental history sync."""
    settings: Settings = request.app.state.settings
    verifier: OidcVerifier | None = request.app.state.pubsub_verifier()
    if verifier is None:
        WEBHOOK_DELIVERIES.labels("pubsub", Outcome.DISABLED.value).inc()
        return answer(Outcome.DISABLED)
    now = request.app.state.clock.now()
    ip = client_ip(request, settings)
    enforce_rate_limit(request, f"ip:{ip}", now=now)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "push body too large")
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "push body too large")
    outcome = await run_in_threadpool(
        receive_pubsub,
        request.app.state.engine(),
        verifier,
        authorization=request.headers.get("authorization"),
        body=body,
        now=now,
        ip_hash=hash_client_value(ip),
    )
    if outcome is Outcome.UNAVAILABLE:
        raise ProblemError(503, ErrorCode.SERVICE_UNAVAILABLE, "try again later")
    if outcome is Outcome.IGNORED:
        return Response(status_code=204)
    return answer(outcome)
