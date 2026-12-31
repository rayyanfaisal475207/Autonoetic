"""``POST /api/v1/webhooks/github``: GitHub App webhook deliveries (MVP3 M3-04).

Verification, deduplication and the sync request are in ``autonoetic.github.inbound``. Only
deployments GitHub can reach with the App's webhook secret set receive deliveries (TBD1,
D-13); everywhere else this route answers 404 and the connector polls. Answers: 204 handled
(also a redelivery, ``ping`` and an installation nobody here connected), 400 not a GitHub
delivery, 401 a missing or wrong ``X-Hub-Signature-256`` (audited), 404 webhooks off, 429 over
the rate limit.
"""

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Request, Response

from autonoetic.api.deps import ClockDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.rate_limits import client_ip, enforce_rate_limit
from autonoetic.auth.passwords import hash_client_value
from autonoetic.github.inbound import receive_delivery
from autonoetic.metrics import WEBHOOK_DELIVERIES
from autonoetic.push.inbound import Outcome

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

MAX_BODY = 1024 * 1024  # GitHub caps payloads at 25 MB; the fields used are near the top


def answer(outcome: Outcome) -> Response:
    """The status GitHub gets. Problem bodies say nothing about the installation."""
    if outcome is Outcome.DISABLED:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "webhooks are off")
    if outcome is Outcome.REJECTED:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the delivery was not verified")
    if outcome is Outcome.INVALID:
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, "not a GitHub delivery")
    return Response(status_code=204)


@router.post(
    "/github",
    status_code=204,
    responses={400: {}, 401: {}, 404: {}, 429: {}},
    summary="GitHub App webhook delivery",
)
async def github_delivery(
    request: Request, settings: SettingsDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """GitHub posts here when a repository the App can read changes. A verified delivery only
    asks for the usual incremental sync; nothing in it is stored."""
    secret = settings.github_webhook_secret
    if not settings.github_webhooks_enabled or secret is None:
        WEBHOOK_DELIVERIES.labels("github", Outcome.DISABLED.value).inc()
        return answer(Outcome.DISABLED)
    now = clock.now()
    ip_hash = hash_client_value(client_ip(request, settings))
    enforce_rate_limit(request, f"github:{ip_hash}", now=now)
    body = await request.body()
    if len(body) > MAX_BODY:
        WEBHOOK_DELIVERIES.labels("github", Outcome.INVALID.value).inc()
        return answer(Outcome.INVALID)
    outcome = receive_delivery(
        engine,
        secret=secret.get_secret_value(),
        headers={k.lower(): v for k, v in request.headers.items()},
        body=body,
        now=now,
        ip_hash=ip_hash,
    )
    return answer(outcome)
