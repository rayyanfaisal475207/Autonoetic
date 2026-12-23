"""Ask a case's question through the chat API under a condition flag (A, B, B′, C).

MVP 2's development ablations C−graph and C−temporal (A18) are run conditions: C with a
part switched off (:class:`RunCondition`, :func:`flags_for`). Since MVP2 6 the chat API takes
the switches with the question (``graph``, ``temporal``), so :func:`answer` sends them and
reads back the ones the answer run recorded (``CaseOutput.switches``).

The answer service (``autonoetic.answers``) does the retrieval, sufficiency, generation and
grounding; the harness only asks, then reads back the stored answer: its status, grounding,
citations and the trace of what was retrieved. Retrieved items are mapped to world references
(document spans, calendar events, user corrections) so the scorers can compare them with gold.
"""

import json
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from autonoetic.db.engine import tenant_transaction
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic_eval.harness.stack import Stack


class Condition(StrEnum):
    A = "A"
    B = "B"
    B_PRIME = "B_prime"
    C = "C"


class RunCondition(StrEnum):
    """A condition as a run names it: MVP 1's four, and MVP 2's development ablations (A18).

    The answer service knows A, B, B′ and C; C−graph and C−temporal are C with one part of the
    world model switched off. ``eval_runs.condition`` only accepts the service's conditions
    (no migration in F13), so an ablation is recorded as its base condition with the run
    condition in the run's provenance (``metrics.provenance.run_condition``)."""

    A = "A"
    B = "B"
    B_PRIME = "B_prime"
    C = "C"
    C_GRAPH = "C-graph"
    C_TEMPORAL = "C-temporal"


@dataclass(frozen=True)
class ConditionFlags:
    """What a run condition asks of the system. ``None``: the condition doesn't use that part."""

    run_condition: RunCondition
    base: Condition
    graph: bool | None  # the graph retriever and graph paths (MVP2 3, MVP2 6)
    temporal: bool | None  # validity intervals, supersession and history (MVP 1 C, E10)

    @property
    def ablation(self) -> str | None:
        if self.run_condition in (RunCondition.C_GRAPH, RunCondition.C_TEMPORAL):
            return self.run_condition.value
        return None

    def request(self) -> dict[str, bool]:
        """The chat API's switches for this condition: only a part switched off is sent."""
        body: dict[str, bool] = {}
        if self.graph is False:
            body["graph"] = False
        if self.temporal is False:
            body["temporal"] = False
        return body


_FLAGS = {
    RunCondition.A: ConditionFlags(RunCondition.A, Condition.A, None, None),
    RunCondition.B: ConditionFlags(RunCondition.B, Condition.B, None, None),
    RunCondition.B_PRIME: ConditionFlags(RunCondition.B_PRIME, Condition.B_PRIME, None, None),
    RunCondition.C: ConditionFlags(RunCondition.C, Condition.C, True, True),
    RunCondition.C_GRAPH: ConditionFlags(RunCondition.C_GRAPH, Condition.C, False, True),
    RunCondition.C_TEMPORAL: ConditionFlags(RunCondition.C_TEMPORAL, Condition.C, True, False),
}


def flags_for(condition: "Condition | RunCondition | str") -> ConditionFlags:
    return _FLAGS[
        RunCondition(str(condition.value if isinstance(condition, StrEnum) else condition))
    ]


@dataclass(frozen=True)
class Retrieved:
    key: str  # E1, E2... as shown to the model
    kind: str  # chunk | fact_version | calendar_event
    id: str
    ref: dict[str, Any]  # what the scorers compare with gold evidence
    visible: bool  # False: not this user's (RLS hid it), which is an E13 violation


@dataclass
class CaseOutput:
    answer: str
    abstain: bool
    citations: list[str]  # keys of cited items
    retrieved: list[Retrieved] = field(default_factory=list)
    latency_ms: float = 0.0
    error: str | None = None
    status: str = "abstained"
    grounding: str | None = None
    reason_code: str | None = None
    first_claims: int = 0  # claims the first draft made
    final_claims: int = 0  # claims that passed grounding
    run_id: str | None = None  # the answer run (agent_runs) behind this output
    retrieval_ms: float | None = None  # PERF-02, from the run
    first_token_ms: float | None = None  # PERF-03, from the run
    steps: list[dict[str, Any]] = field(default_factory=list)  # the run's timed steps
    model_calls: int | None = None
    # Reason codes of the grounding checks (C1): "supported" or why a claim failed, for the
    # first draft and the regenerated one, so a report shows which check removed a claim.
    grounding_first: list[str] | None = None
    grounding_retry: list[str] | None = None
    switches: dict[str, bool] | None = None  # what the answer run recorded (MVP2 6)
    sufficiency: dict[str, Any] | None = None  # the evidence check: status, reason, the judge's

    def as_json(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "status": self.status,
            "grounding": self.grounding,
            "reason_code": self.reason_code,
            "citations": self.citations,
            "retrieved": [{"key": r.key, "kind": r.kind, "id": r.id} for r in self.retrieved],
            "run_id": self.run_id,
            "grounding_first": self.grounding_first,
            "grounding_retry": self.grounding_retry,
            "switches": self.switches,
            "sufficiency": self.sufficiency,
        }


def _ref(session: Session, kind: str, item_id: str) -> tuple[dict[str, Any], bool]:
    if kind == "chunk":
        row = session.execute(
            text(
                "SELECT v.source_item_id, v.version_no, c.char_start, c.char_end FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id WHERE c.id = :i"
            ),
            {"i": item_id},
        ).first()
        if row is None:
            return {"type": "chunk"}, False
        ref = {
            "type": "chunk",
            "item_id": str(row[0]),
            "version_no": row[1],
            "doc_start": row[2],
            "doc_end": row[3],
        }
        return ref, True
    if kind == "fact_version":
        found = session.execute(
            text("SELECT created_by FROM fact_versions WHERE id = :i"), {"i": item_id}
        ).first()
        if found is None:
            return {"type": "fact", "spans": []}, False
        spans = [
            {"item_id": str(r[0]), "version_no": r[1], "doc_start": r[2], "doc_end": r[3]}
            for r in session.execute(
                text(
                    "SELECT e.source_item_id, dv.version_no, e.doc_start, e.doc_end"
                    " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                    " JOIN document_versions dv ON dv.id = e.document_version_id"
                    " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                ),
                {"v": item_id},
            )
        ]
        return {"type": "fact", "spans": spans, "user_correction": found[0] == "user"}, True
    row = session.execute(
        text(
            "SELECT s.provider_container_id, e.provider_event_id FROM calendar_events e"
            " JOIN sources s ON s.id = e.source_id WHERE e.id = :i"
        ),
        {"i": item_id},
    ).first()
    if row is None:
        return {"type": "event"}, False
    return {"type": "event", "calendar_id": row[0], "event_id": row[1]}, True


def _events(response_text: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in response_text.strip().split("\n\n"):
        if block.startswith("event: "):
            name, data = block.split("\n", 1)
            out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def answer(
    condition: Condition,
    stack: Stack,
    client: TestClient,
    chat_session_id: str,
    user_id: UUID,
    question: str,
    flags: ConditionFlags | None = None,
) -> CaseOutput:
    """Ask one question under ``condition``; ``flags`` adds an ablation's switches."""
    started = time.perf_counter()
    body: dict[str, Any] = {"content": question, "condition": condition.value}
    if flags is not None:
        body.update(flags.request())
    response = client.post(f"/api/v1/chat/sessions/{chat_session_id}/messages", json=body)
    latency = (time.perf_counter() - started) * 1000
    if response.status_code != 200:
        return CaseOutput("", True, [], latency_ms=latency, error=f"http_{response.status_code}")
    events = _events(response.text)
    if any(name == "run.error" for name, _ in events):
        return CaseOutput("", True, [], latency_ms=latency, error="run_error", status="error")
    messages = client.get(f"/api/v1/chat/sessions/{chat_session_id}/messages").json()
    detail = client.get(f"/api/v1/chat/messages/{messages[-1]['id']}").json()
    trace = detail.get("trace") or {}
    with tenant_transaction(stack.engines.app, user_id) as session:
        retrieved = []
        for row in trace.get("retrieved", []):
            ref, visible = _ref(session, row["kind"], row["id"])
            retrieved.append(Retrieved(row["label"], row["kind"], row["id"], ref, visible))
    by_ref = {r.id: r.key for r in retrieved}
    cited = sorted(
        {
            by_ref[str(c["evidence_ref"])]
            for c in detail["citations"]
            if str(c["evidence_ref"]) in by_ref
        }
    )
    first = trace.get("grounding_first")
    final = len({c["claim_index"] for c in detail["citations"]})
    return CaseOutput(
        answer=detail["content"],
        abstain=detail["status"] != "answered",
        citations=cited,
        retrieved=retrieved,
        latency_ms=latency,
        status=detail["status"],
        grounding=detail.get("grounding"),
        reason_code=detail.get("reason_code"),
        first_claims=len(first) if first is not None else final,
        final_claims=final if detail["status"] == "answered" else 0,
        run_id=detail.get("run_id"),
        retrieval_ms=(detail.get("run") or {}).get("retrieval_ms"),
        first_token_ms=(detail.get("run") or {}).get("first_token_ms"),
        steps=list((detail.get("run") or {}).get("steps") or []),
        model_calls=(detail.get("run") or {}).get("model_calls"),
        grounding_first=first,
        grounding_retry=trace.get("grounding_retry"),
        switches=trace.get("switches"),
        sufficiency=trace.get("sufficiency"),
    )
