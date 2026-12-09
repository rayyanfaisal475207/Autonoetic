"""Google watch channels (Calendar ``events.watch``, Drive ``changes.watch``): the request body
and what Google granted (MVP2 11).

Both APIs take ``{id, type: "web_hook", address, token, expiration}`` (expiration in
milliseconds since the epoch) and answer with the channel: its ``resourceId`` and the
``expiration`` Google actually granted, which may be earlier than asked. Both stop a channel
with ``channels.stop`` ``{id, resourceId}``.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from autonoetic.connectors.sdk.errors import MalformedResponseError
from autonoetic.connectors.sdk.types import ChannelRequest, OpenedChannel


def watch_body(request: ChannelRequest) -> dict[str, str]:
    return {
        "id": request.channel_id,
        "type": "web_hook",
        "address": request.address,
        "token": request.token,
        "expiration": str(int(request.expires_at.timestamp() * 1000)),
    }


def stop_body(channel_id: str, resource_id: str | None) -> dict[str, str]:
    return {"id": channel_id, "resourceId": resource_id or ""}


def expiration_of(value: Any, fallback: datetime) -> datetime:
    """Google's millisecond timestamp (a string or a number); ``fallback`` when absent."""
    if value is None:
        return fallback
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC)
    except (TypeError, ValueError, OverflowError) as exc:
        raise MalformedResponseError("invalid_expiration") from exc


def opened_channel(body: Any, request: ChannelRequest) -> OpenedChannel:
    """The channel Google granted for ``request``."""
    if not isinstance(body, Mapping) or body.get("id") != request.channel_id:
        raise MalformedResponseError("invalid_channel", "the answer is not the channel asked for")
    resource_id = body.get("resourceId")
    if not isinstance(resource_id, str) or not resource_id or len(resource_id) > 256:
        raise MalformedResponseError("invalid_channel", "missing resourceId")
    return OpenedChannel(resource_id, expiration_of(body.get("expiration"), request.expires_at))
