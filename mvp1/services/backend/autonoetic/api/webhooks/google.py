"""``POST /api/v1/webhooks/google``: Calendar and Drive channel notifications (MVP2 11).

Verification, deduplication and the sync request are in ``autonoetic.push.inbound``. The body
is empty (Google sends only headers) and is never read. Answers: 204 handled (also a replay,
and the ``sync`` message after a watch), 400 not a channel notification, 401 a wrong channel
token (audited), 404 an unknown or unwanted channel (``channels.stop`` sent when the app knows
the channel), 429 over the channel's rate limit.
"""

from typing import Annotated

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Header, Request, Response

from autonoetic.api.deps import ClockDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.rate_limits import client_ip, enforce_rate_limit
from autonoetic.auth.passwords import hash_client_value
from autonoetic.metrics import WEBHOOK_DELIVERIES
from autonoetic.push.inbound import Outcome, channel_notice, receive_channel_notice

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

OptionalHeader = Annotated[str | None, Header()]


def answer(outcome: Outcome) -> Response:
    """The status Google gets. Problem bodies say nothing about the channel."""
    if outcome in (Outcome.UNKNOWN, Outcome.DISABLED):
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such channel")
    if outcome is Outcome.REJECTED:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the notification was not verified")
    if outcome is Outcome.INVALID:
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, "not a push notification")
    return Response(status_code=204)


@router.post(
    "/google",
    status_code=204,
    responses={400: {}, 401: {}, 404: {}, 429: {}},
    summary="Calendar and Drive push channel notification",
)
def google_channel_notification(
    request: Request,
    settings: SettingsDep,
    engine: EngineDep,
    clock: ClockDep,
    x_goog_channel_id: OptionalHeader = None,
    x_goog_channel_token: OptionalHeader = None,
    x_goog_resource_id: OptionalHeader = None,
    x_goog_resource_state: OptionalHeader = None,
    x_goog_message_number: OptionalHeader = None,
) -> Response:
    """Google posts here when a watched calendar or the Drive change list changes. The
    notification carries no data; a verified one only asks for the usual incremental sync."""
    if not settings.push_enabled:
        WEBHOOK_DELIVERIES.labels("google", Outcome.DISABLED.value).inc()
        return answer(Outcome.DISABLED)
    notice = channel_notice(request.headers)
    if notice is None:
        WEBHOOK_DELIVERIES.labels("google", Outcome.INVALID.value).inc()
        return answer(Outcome.INVALID)
    now = clock.now()
    enforce_rate_limit(request, f"channel:{notice.channel_id}", now=now)
    outcome = receive_channel_notice(
        engine, notice, now=now, ip_hash=hash_client_value(client_ip(request, settings))
    )
    return answer(outcome)
