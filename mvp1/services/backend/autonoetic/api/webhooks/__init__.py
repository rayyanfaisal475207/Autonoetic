"""Push webhooks (MVP2 11): ``POST /api/v1/webhooks/google`` (Calendar and Drive channels).

Neither route uses a session: Google calls them. Each request is verified by what Google sends
(the channel token), deduplicated by delivery ID, and only ever enqueues a sync. Both answer
404 while push is off (no public webhook base URL configured).
"""

from fastapi import APIRouter

from autonoetic.api.webhooks import google

router = APIRouter()
router.include_router(google.router)

__all__ = ["router"]
