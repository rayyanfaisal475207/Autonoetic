"""Run the mock: ``uv run --package mock-ext-backend python -m mock_ext_backend [--port 8790]``."""

import argparse

import uvicorn

from mock_ext_backend.app import create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Autonoetic mock /ext/v1 backend")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8790, help="port (default 8790)")
    args = parser.parse_args(argv)
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("the mock auto-approves sign-in; bind it to a loopback address only")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
