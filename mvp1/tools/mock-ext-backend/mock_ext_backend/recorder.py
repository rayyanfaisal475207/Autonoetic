"""ASGI middleware that records every /ext/v1 request for ``GET /_inspect``.

The privacy tests assert on exactly what the extension sent, so the body is stored as it
arrived. Authorization values are redacted; header names are kept.
"""

import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from mock_ext_backend.clock import MockClock
from mock_ext_backend.state import MockState

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

REDACTED_HEADERS = {"authorization", "cookie"}


class RequestRecorder:
    def __init__(self, app: ASGIApp, state: Callable[[], MockState], clock: MockClock) -> None:
        self.app = app
        self.state = state
        self.clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not str(scope["path"]).startswith("/ext/"):
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        more = True
        while more:
            message = await receive()
            chunks.append(message.get("body", b""))
            more = bool(message.get("more_body"))
        raw = b"".join(chunks)
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return await receive()

        record: dict[str, Any] = {
            "at": self.clock.now().isoformat(),
            "method": scope["method"],
            "path": scope["path"],
            "query": scope.get("query_string", b"").decode("latin-1"),
            "headers": {
                k.decode("latin-1"): (
                    "<redacted>" if k.decode("latin-1") in REDACTED_HEADERS else v.decode("latin-1")
                )
                for k, v in scope.get("headers", [])
            },
            "body": _decode(raw),
            "status": None,
        }
        state = self.state()
        record["seq"] = len(state.requests) + 1
        state.requests.append(record)

        async def capture(message: Message) -> None:
            if message["type"] == "http.response.start":
                record["status"] = message["status"]
            await send(message)

        await self.app(scope, replay, capture)


def _decode(raw: bytes) -> Any:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text
