"""Export JSON Schemas for the public contracts, or check that the committed ones are current.

python -m autonoetic_contracts.schema_export --out <dir>     # write
python -m autonoetic_contracts.schema_export --check <dir>   # exit 1 on drift
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from autonoetic_contracts import CONTRACTS_VERSION
from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.errors import ProblemDetails
from autonoetic_contracts.events import EventEnvelope
from autonoetic_contracts.ext import auth as ext_auth
from autonoetic_contracts.ext import events as ext_events
from autonoetic_contracts.ext import lifecycle as ext_lifecycle
from autonoetic_contracts.ext import review as ext_review
from autonoetic_contracts.ext import sync as ext_sync
from autonoetic_contracts.extraction import ExtractionResult
from autonoetic_contracts.facts import FactProposal
from autonoetic_contracts.sse import SseEvent

# Browser-extension contract (ext-contract 1.0.0). File names carry an "ext-" prefix.
EXT_CONTRACTS: dict[str, Any] = {
    "ext-metadata-event": ext_events.MetadataEvent,
    "ext-content-event": ext_events.ContentEvent,
    "ext-batch-request": ext_events.BatchRequest,
    "ext-batch-result": ext_events.BatchResult,
    "ext-event-result": ext_events.EventResult,
    "ext-feedback-event": ext_events.FeedbackEvent,
    "ext-scoring-context": ext_sync.ScoringContext,
    "ext-config": ext_sync.ExtConfig,
    "ext-privacy-rule-set": ext_sync.PrivacyRuleSet,
    "ext-command-list": ext_sync.CommandList,
    "ext-command-ack": ext_sync.CommandAck,
    "ext-deletion-request": ext_lifecycle.DeletionRequest,
    "ext-deletion-status": ext_lifecycle.DeletionStatus,
    "ext-disconnect-request": ext_lifecycle.DisconnectRequest,
    "ext-disconnect-result": ext_lifecycle.DisconnectResult,
    "ext-sync-status": ext_lifecycle.SyncStatus,
    "ext-activity-page": ext_lifecycle.ActivityPage,
    "ext-memory-page": ext_review.MemoryPage,
    "ext-memory-action": ext_review.MemoryAction,
    "ext-identity-review-list": ext_review.IdentityReviewList,
    "ext-identity-decision": ext_review.IdentityDecision,
    "ext-token-request": ext_auth.TokenRequest,
    "ext-token-response": ext_auth.TokenResponse,
    "ext-revoke-request": ext_auth.RevokeRequest,
    "ext-register-check-response": ext_auth.RegisterCheckResponse,
    "ext-compat": ext_auth.Compat,
}

PUBLIC_CONTRACTS: dict[str, Any] = {
    "problem-details": ProblemDetails,
    "event-envelope": EventEnvelope,
    "sse-event": SseEvent,
    "source-item-envelope": SourceItemEnvelope,
    "extraction-result": ExtractionResult,
    "fact-proposal": FactProposal,
    **EXT_CONTRACTS,
}


def render() -> dict[str, str]:
    """Return ``{file name: JSON text}`` for every exported schema plus the index."""
    files: dict[str, str] = {}
    for name, model in PUBLIC_CONTRACTS.items():
        schema = TypeAdapter(model).json_schema(mode="validation")
        schema["$id"] = f"urn:autonoetic:contracts:{CONTRACTS_VERSION}:{name}"
        files[f"{name}.schema.json"] = _dump(schema)
    index = {"contracts_version": CONTRACTS_VERSION, "schemas": sorted(files)}
    files["index.json"] = _dump(index)
    return files


def _dump(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    expected = render()
    for stale in out.glob("*.json"):
        if stale.name not in expected:
            stale.unlink()
    for name, text in expected.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")


def check(out: Path) -> list[str]:
    """Return the names of files that are missing, stale or unexpected."""
    expected = render()
    problems = [
        name
        for name, text in expected.items()
        if not (out / name).is_file() or (out / name).read_text(encoding="utf-8") != text
    ]
    problems += [p.name for p in out.glob("*.json") if p.name not in expected]
    return sorted(problems)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="write schemas to this directory")
    group.add_argument("--check", type=Path, help="fail if schemas in this directory are stale")
    args = parser.parse_args(argv)
    if args.out is not None:
        write(args.out)
        print(f"wrote {len(PUBLIC_CONTRACTS)} schemas to {args.out}")
        return 0
    drift = check(args.check)
    if drift:
        print("contract drift: regenerate with --out and commit the result:", file=sys.stderr)
        for name in drift:
            print(f"  {name}", file=sys.stderr)
        return 1
    print(f"contracts {CONTRACTS_VERSION}: schemas are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
