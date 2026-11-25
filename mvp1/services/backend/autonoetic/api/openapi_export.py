"""Write the API's OpenAPI document for the generated TypeScript client.

    python -m autonoetic.api.openapi_export ../../packages/api-client/openapi.json
    python -m autonoetic.api.openapi_export --check ../../packages/api-client/openapi.json

The output is deterministic (sorted keys), so CI can fail when the committed document, and
therefore the generated client, no longer matches the routes.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from autonoetic.api.app import create_app
from autonoetic.config import Settings


def openapi_document() -> dict[str, Any]:
    document: dict[str, Any] = create_app(Settings(environment="test")).openapi()
    return document


def render() -> str:
    return json.dumps(openapi_document(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        current = args.path.read_text(encoding="utf-8") if args.path.exists() else ""
        if current != text:
            print(f"{args.path} is out of date: run without --check", file=sys.stderr)
            return 1
        return 0
    args.path.parent.mkdir(parents=True, exist_ok=True)
    args.path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
