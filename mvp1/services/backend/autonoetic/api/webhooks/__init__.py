"""Push webhooks (MVP2 11): ``POST /api/v1/webhooks/google`` (Calendar and Drive channels),
``POST /api/v1/webhooks/pubsub`` (Gmail through Pub/Sub) and ``POST /api/v1/webhooks/github``
(the GitHub App, MVP3 M3-04).

No route uses a session: Google and GitHub call them. Each request is verified by what the
provider sends (the channel token, Pub/Sub's OIDC token, GitHub's HMAC signature),
deduplicated by delivery ID, and only ever enqueues a sync. Each answers 404 while push is off
(no public webhook base URL configured); the Pub/Sub route also needs the Gmail topic and the
push service account, the GitHub route the App's webhook secret.
"""

from fastapi import APIRouter

from autonoetic.api.webhooks import github, google, pubsub

router = APIRouter()
router.include_router(google.router)
router.include_router(pubsub.router)
router.include_router(github.router)

__all__ = ["router"]
