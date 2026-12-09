"""Push webhooks (MVP2 11): ``POST /api/v1/webhooks/google`` (Calendar and Drive channels) and
``POST /api/v1/webhooks/pubsub`` (Gmail through Pub/Sub).

Neither route uses a session: Google calls them. Each request is verified by what Google sends
(the channel token, or Pub/Sub's OIDC token), deduplicated by delivery ID, and only ever
enqueues a sync. Both answer 404 while push is off (no public webhook base URL configured);
the Pub/Sub route also needs the Gmail topic and the push service account.
"""

from fastapi import APIRouter

from autonoetic.api.webhooks import google, pubsub

router = APIRouter()
router.include_router(google.router)
router.include_router(pubsub.router)

__all__ = ["router"]
