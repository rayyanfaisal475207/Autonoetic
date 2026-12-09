"""Push deliveries as Google sends them, for webhook tests (F11, MVP2 11).

* **Gmail through Pub/Sub:** a JSON envelope ``{"message": {"data", "messageId",
  "publishTime"}, "subscription"}`` whose ``data`` is base64 JSON
  ``{"emailAddress", "historyId"}``, with ``Authorization: Bearer <OIDC token>`` signed RS256 by
  the mock's published key (``GET /oauth2/v3/certs``).
* **Drive (and Calendar) channels:** an empty POST to the channel's address with the
  ``X-Goog-Channel-*`` and ``X-Goog-Resource-*`` headers. A channel's expiration is the one
  the watch request asked for, capped at the provider's longest (``granted_expiration``);
  after it, the mock sends nothing to the channel, as Google does.

Variants for the verifier's tests: a forged signature, an expired token, a wrong audience,
a wrong channel token and a replayed (duplicate) delivery.
"""

import base64
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from autonoetic_mock_providers.signing import Signer

GOOGLE_ISSUER = "https://accounts.google.com"
PUSH_SERVICE_ACCOUNT = "gmail-push@mock-project.iam.gserviceaccount.com"
DEFAULT_SUBSCRIPTION = "projects/mock-project/subscriptions/gmail-push"

# (url, headers, body) -> HTTP status; the default posts over HTTP, tests may capture instead.
Post = Callable[[str, dict[str, str], bytes], int]


def http_post(url: str, headers: dict[str, str], body: bytes) -> int:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            status: int = response.status
            return status
    except urllib.error.HTTPError as exc:
        return exc.code


def granted_expiration(now: datetime, requested: Any, longest: timedelta) -> datetime:
    """The expiration a watch request gets: the one it asked for (milliseconds since the
    epoch), at most ``longest`` from now. Without one (or an unusable one) it gets the
    longest."""
    limit = now + longest
    try:
        asked = datetime.fromtimestamp(int(requested) / 1000, UTC)
    except (TypeError, ValueError, OverflowError):
        return limit
    return min(asked, limit) if asked > now else limit


def channel_expired(channel: dict[str, Any], now: datetime) -> bool:
    return int(channel["expiration"]) <= int(now.timestamp() * 1000)


@dataclass
class Delivery:
    url: str
    headers: dict[str, str]
    body: bytes


def gmail_delivery(
    signer: Signer,
    *,
    url: str,
    audience: str,
    email_address: str,
    history_id: int,
    message_id: str,
    now: datetime,
    subscription: str = DEFAULT_SUBSCRIPTION,
    forged: bool = False,
    expired: bool = False,
    wrong_audience: bool = False,
) -> Delivery:
    data = json.dumps({"emailAddress": email_address, "historyId": history_id}).encode()
    envelope = {
        "message": {
            "data": base64.b64encode(data).decode("ascii"),
            "messageId": message_id,
            "message_id": message_id,
            "publishTime": now.isoformat().replace("+00:00", "Z"),
        },
        "subscription": subscription,
    }
    issued = now - timedelta(hours=2) if expired else now
    claims: dict[str, Any] = {
        "iss": GOOGLE_ISSUER,
        "aud": "https://wrong.example/push" if wrong_audience else audience,
        "email": PUSH_SERVICE_ACCOUNT,
        "email_verified": True,
        "sub": "112233445566778899000",
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(hours=1)).timestamp()),
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {signer.sign(claims, forged=forged)}",
    }
    return Delivery(url, headers, json.dumps(envelope).encode())


def channel_delivery(
    channel: dict[str, Any],
    *,
    message_number: int,
    resource_state: str = "change",
    wrong_token: bool = False,
) -> Delivery:
    """The notification Drive or Calendar sends to a watch channel. ``resource_state`` is
    ``sync`` for the first message after ``watch``."""
    headers = {
        "X-Goog-Channel-ID": channel["id"],
        "X-Goog-Channel-Token": "not-the-channel-token" if wrong_token else channel["token"],
        "X-Goog-Channel-Expiration": channel["expiration"],
        "X-Goog-Resource-ID": channel["resourceId"],
        "X-Goog-Resource-URI": channel["resourceUri"],
        "X-Goog-Resource-State": resource_state,
        "X-Goog-Message-Number": str(message_number),
    }
    return Delivery(channel["address"], headers, b"")
