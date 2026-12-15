"""Run the mock providers on a real local port (in a thread for tests, or as a process).

    autonoetic-mock-providers --world fixtures/smoke --port 8099

A real HTTP server (not an in-process transport) makes client timeouts and retries behave as
they do against Google.
"""

import argparse
import threading
import time
from pathlib import Path
from types import TracebackType

import uvicorn

from autonoetic_mock_providers.app import create_app
from autonoetic_mock_providers.state import MockState

SMOKE_WORLD = Path(__file__).resolve().parents[1] / "fixtures" / "smoke"


class MockServer:
    def __init__(self, state: MockState, host: str = "127.0.0.1", port: int = 0) -> None:
        self.state = state
        config = uvicorn.Config(
            create_app(state), host=host, port=port, log_level="warning", lifespan="off"
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self.base_url = ""

    def start(self, timeout_s: float = 10.0) -> "MockServer":
        self._thread.start()
        deadline = time.monotonic() + timeout_s
        while not self._server.started:
            if time.monotonic() > deadline or not self._thread.is_alive():
                raise RuntimeError("mock provider server did not start")
            time.sleep(0.01)
        host, port = self._server.servers[0].sockets[0].getsockname()[:2]
        self.base_url = f"http://{host}:{port}"
        return self

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)

    def __enter__(self) -> "MockServer":
        return self.start()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, default=SMOKE_WORLD, help="synthetic world folder")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument(
        "--issuer",
        default=None,
        help="Google Sign-In issuer the browser reaches (default: the address of each request)",
    )
    args = parser.parse_args()
    state = MockState.from_world(args.world)
    state.oidc.issuer = args.issuer
    uvicorn.run(create_app(state), host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
