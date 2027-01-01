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
from autonoetic_contracts.behaviour import ActivityEvent, BehaviourFeature, Observation
from autonoetic_contracts.briefs import MeetingBrief, MeetingBriefDraft
from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.errors import ProblemDetails
from autonoetic_contracts.events import (
    ActivityEventCreatedPayload,
    CheckpointReportedPayload,
    ConflictOpenedPayload,
    ConflictResolvedPayload,
    EventEnvelope,
    FeedbackAcceptedPayload,
    GoalCreatedPayload,
    GoalStatusChangedPayload,
    MilestoneChangedPayload,
    NotificationCancelledPayload,
    NotificationReceiptPayload,
    NotificationScheduledPayload,
    ObservationChangedPayload,
    PlanProposedPayload,
    PlanSessionDecidedPayload,
    PlanStatusChangedPayload,
    TaskChangedPayload,
)
from autonoetic_contracts.extraction import ExtractionResult
from autonoetic_contracts.facts import FactProposal
from autonoetic_contracts.goals import Checkpoint, Goal, GoalMilestone, Task
from autonoetic_contracts.notifications import NotificationSchedule
from autonoetic_contracts.planning import PlanProposal, PlanSession
from autonoetic_contracts.proactive import (
    CandidateSet,
    NeedPrediction,
    SuggestionCandidate,
    TimingDecision,
)
from autonoetic_contracts.sse import SseEvent
from autonoetic_contracts.worlds import (
    EvalCase,
    ExtractionGoldSpan,
    LedgerFact,
    Persona,
    SplitManifest,
    TimelineStep,
    WorldSpec,
)

PUBLIC_CONTRACTS: dict[str, Any] = {
    "problem-details": ProblemDetails,
    "event-envelope": EventEnvelope,
    "conflict-opened-payload": ConflictOpenedPayload,
    "conflict-resolved-payload": ConflictResolvedPayload,
    "sse-event": SseEvent,
    "source-item-envelope": SourceItemEnvelope,
    "extraction-result": ExtractionResult,
    "fact-proposal": FactProposal,
    "world-spec": WorldSpec,
    "persona": Persona,
    "ledger-fact": LedgerFact,
    "timeline-step": TimelineStep,
    "eval-case": EvalCase,
    "extraction-gold-span": ExtractionGoldSpan,
    "split-manifest": SplitManifest,
    "meeting-brief": MeetingBrief,
    "meeting-brief-draft": MeetingBriefDraft,
    # 1.7.0 (MVP 3, M3-00)
    "goal": Goal,
    "goal-milestone": GoalMilestone,
    "checkpoint": Checkpoint,
    "task": Task,
    "plan-proposal": PlanProposal,
    "plan-session": PlanSession,
    "activity-event": ActivityEvent,
    "behaviour-feature": BehaviourFeature,
    "observation": Observation,
    "need-prediction": NeedPrediction,
    "suggestion-candidate": SuggestionCandidate,
    "candidate-set": CandidateSet,
    "timing-decision": TimingDecision,
    "notification-schedule": NotificationSchedule,
    "goal-created-payload": GoalCreatedPayload,
    "goal-status-changed-payload": GoalStatusChangedPayload,
    "milestone-changed-payload": MilestoneChangedPayload,
    "checkpoint-reported-payload": CheckpointReportedPayload,
    "plan-proposed-payload": PlanProposedPayload,
    "plan-session-decided-payload": PlanSessionDecidedPayload,
    "plan-status-changed-payload": PlanStatusChangedPayload,
    "task-changed-payload": TaskChangedPayload,
    "activity-event-created-payload": ActivityEventCreatedPayload,
    "observation-changed-payload": ObservationChangedPayload,
    "notification-scheduled-payload": NotificationScheduledPayload,
    "notification-cancelled-payload": NotificationCancelledPayload,
    "notification-receipt-payload": NotificationReceiptPayload,
    "feedback-accepted-payload": FeedbackAcceptedPayload,
}

MVP3_API_COMPONENTS: tuple[Any, ...] = (
    Goal,
    GoalMilestone,
    Checkpoint,
    Task,
    PlanProposal,
    PlanSession,
    ActivityEvent,
    BehaviourFeature,
    Observation,
    NeedPrediction,
    SuggestionCandidate,
    CandidateSet,
    TimingDecision,
    NotificationSchedule,
)
"""MVP 3 contracts the API's OpenAPI document carries as components before any route serves
them, so the generated TypeScript client has their types (``api.openapi_contracts``)."""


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
