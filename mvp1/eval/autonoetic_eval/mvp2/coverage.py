"""Which adapter scores each MVP 2 metric from a real run (R10; mvp2/README.md §12).

Every row of the MVP 2 plan's §12 acceptance table is listed here with how a real run (the
product with scripted models, in CI) scores it, or why it can't yet. ``status``:

* ``real_run``: :mod:`autonoetic_eval.mvp2.real_run` scores it from the product's own output
  through the named adapter (``part`` is the run part that does it: ``world_model`` needs
  PostgreSQL only, ``api`` also needs Chroma for the replay through the API);
* ``product_test``: not a scorer metric; a backend or eval test asserts it on the real stack
  (named in ``by``), and the real run does not re-score it;
* ``real_model``: needs the real model or a judge (Z4, Z1, Z3), not a scripted one: the
  adapter path exists, the measurement is theirs;
* ``staging``: needs Google accounts or staging (Z6, Z7);
* ``open``: could be scored with scripted models but is not yet (the reason is given).

``python -m autonoetic_eval.mvp2.coverage`` prints the table (the evidence file carries it).
"""

import sys
from dataclasses import dataclass

REAL_RUN = "real_run"
STATUSES = (REAL_RUN, "product_test", "real_model", "staging", "open")
PARTS = ("world_model", "api")


@dataclass(frozen=True)
class Row:
    requirement: str  # the §12 row
    metric: str  # what is measured
    status: str
    by: str  # adapter and scorer (real_run) or the test or owner that covers it
    part: str = ""  # real_run only: which run part scores it
    output: str = ""  # real_run only: the key in the real run's ``scores``


TABLE: tuple[Row, ...] = (
    Row(
        "Brief claims cite exact evidence",
        "MeetingBrief v1 schema (every item cited); E21 traceability",
        REAL_RUN,
        "GET /briefs/{id} → adapters.brief (DbRefs) → scorers.brief traceability; the schema "
        "is the contract's validator on every stored brief",
        "world_model",
        "brief",
    ),
    Row(
        "Brief claims cite exact evidence",
        "E21 traceability with the blinded judge and human spot-check",
        "real_model",
        "Z3 judge and Z4 run (same adapter, real brief model)",
    ),
    Row(
        "Primary workflow correctness",
        "E21 contextual correctness (scripted brief model)",
        REAL_RUN,
        "adapters.brief → scorers.brief contextual_correctness (base instances)",
        "world_model",
        "brief",
    ),
    Row(
        "Primary workflow correctness",
        "E21 vs A, B, C and +10 pp over B",
        "real_model",
        "Z4 (conditions A/B need the real answer model)",
    ),
    Row(
        "Current, superseded and disputed claims represented correctly",
        "E11 selection",
        REAL_RUN,
        "conflict_replay.Replay.observe (product world state) → scorers.conflicts",
        "world_model",
        "conflicts",
    ),
    Row(
        "Current, superseded and disputed claims represented correctly",
        "Brief change section (E21 change recall)",
        REAL_RUN,
        "adapters.brief changes → scorers.brief change_recall",
        "world_model",
        "brief",
    ),
    Row(
        "Current, superseded and disputed claims represented correctly",
        "E10 obsolete use and false-premise correction",
        "real_model",
        "answer metric: the chat API with the real answer model (Z4); the scorer reads the same "
        "answers shape as the MVP 1 harness writes",
    ),
    Row(
        "No silent overwrite",
        "Conflict tests; reason-code audit",
        REAL_RUN,
        "E11 reason_accuracy from the product's conflict groups (scorers.conflicts); backend "
        "test_conflicts.py::test_no_silent_overwrite_and_a_correction_is_never_demoted",
        "world_model",
        "conflicts",
    ),
    Row(
        "Planted conflicts disclosed",
        "E11 detection recall; brief questions (E21 contradiction recall)",
        REAL_RUN,
        "scorers.conflicts detection_recall; adapters.brief conflicts → contradiction_recall",
        "world_model",
        "conflicts",
    ),
    Row(
        "Identity false merges within the calibrated limit; every merge reversible",
        "E04 on identity_gold",
        REAL_RUN,
        "identity_replay.IdentityReplay → adapters.identity (identity tables) → scorers.identity",
        "api",
        "identity",
    ),
    Row(
        "Identity false merges within the calibrated limit; every merge reversible",
        "Merge → unmerge round trip",
        "product_test",
        "backend test_identity_api.py (TC-4.8-01/02); adapters.identity follows redirects",
    ),
    Row(
        "Relations correct",
        "E05",
        REAL_RUN,
        "graph traversal (Neo4j or the PostgreSQL fallback) → adapters.graph → scorers.graph",
        "world_model",
        "graph",
    ),
    Row(
        "Commitments",
        "Commitment F1 (owner, action, due)",
        REAL_RUN,
        "adapters.brief commitments → scorers.brief commitment_f1; adapters.graph commitment "
        "relations (OWES) → scorers.graph",
        "world_model",
        "brief",
    ),
    Row(
        "Commitments",
        "0 reminders for unconfirmed owners; 0 third-party contact",
        "product_test",
        "contradiction_review (reminders through the detector's gate) and "
        "test_mvp2_contradiction_review.py; agents have no external tool (TC-4.22-04)",
    ),
    Row(
        "Change detection",
        "E21 change P/R",
        REAL_RUN,
        "adapters.brief changes → scorers.brief change_recall",
        "world_model",
        "brief",
    ),
    Row(
        "Retrieval",
        "E06 for C vs B, B′ and C−graph",
        "open",
        "not yet from an MVP 2 real run: the harness scores E06 through the chat API on MVP 1 "
        "worlds (documents, calendar), but harness.scoring.relevant has no email or Drive "
        "evidence and the API replay asks only the E13 pairs; the measured comparison is Z4's",
    ),
    Row(
        "Grounding",
        "E08 on cross-source cases",
        "real_model",
        "judge-based (harness E08 is a stub without the judge model): Z4",
    ),
    Row(
        "Memory across sessions",
        "E09",
        "real_model",
        "answer metric: the chat API with the real answer model (Z4)",
    ),
    Row(
        "Feedback reranking (Should)",
        "E15 relevance@5, correctness unchanged",
        "real_model",
        "adapters.rerank (R9: read_rerank, score_rerank; model-free on the gold lists in the"
        " eval unit tests); the run on the product's fused lists with the real embedder is Z4's",
    ),
    Row(
        "Feedback reranking (Should)",
        "E16 trust calibration (convincing ratings)",
        "real_model",
        "trust aggregates in autonoetic.feedback (R9); calibration needs real convincing"
        " ratings (Z4)",
    ),
    Row(
        "Neo4j downtime queues projections without blocking canonical ingestion",
        "Neo4j-off test; reconciliation after restart",
        "product_test",
        "backend test_graph_projection.py, test_graph_fallback.py (TC-4.8-04); the real run "
        "reads the graph through the fallback",
    ),
    Row(
        "Graph is rebuildable",
        "Full rebuild = incremental graph",
        "product_test",
        "backend test_graph_reconciliation.py::test_a_rebuild_equals_the_incremental_graph",
    ),
    Row(
        "Permission counterfactuals",
        "E13 (unselected label, unpicked file, Stop and Exclude, other user)",
        REAL_RUN,
        "api_replay.run_e13 (Gmail and Drive through the API, chat with the scripted model) → "
        "permissions.violations",
        "api",
        "e13",
    ),
    Row(
        "Deletion residue incl. Neo4j",
        "E12",
        "product_test",
        "harness E12 (MVP 1 runs) and backend test_deletion.py, test_graph_deletion.py",
    ),
    Row(
        "Cross-user isolation incl. Neo4j and identity candidates",
        "Isolation suite; E29",
        "product_test",
        "backend test_isolation.py; autonoetic_eval.injection (E29, test_injection.py); E13's "
        "other-user variant in the real run",
    ),
    Row(
        "Real data to an unapproved model",
        "Planted gateway test",
        "product_test",
        "backend test_llm_gateway.py and test_llm_gateway_audit.py "
        "(test_real_data_to_a_hosted_model_is_blocked_and_audited)",
    ),
    Row(
        "Connector proofs",
        "Drive and Gmail checklists; staging proofs",
        "staging",
        "Z6 (synthetic Google accounts)",
    ),
    Row(
        "End-to-end demonstration",
        "§1 scenario, screen recording",
        "staging",
        "Z7 / MVP2 9",
    ),
    Row(
        "Latency and cost",
        "E26 brief p95, E28 cost; reranker overhead",
        "real_model",
        "Z4 on the evaluation PC (the scripted model's latency says nothing); reranker R9",
    ),
    Row(
        "Google Sign-In separate from connector authorization",
        "TC-4.1-07",
        "product_test",
        "backend test_google_signin.py (R1)",
    ),
    Row(
        "Security controls from MVP 1 Phase 4 still hold on MVP 2 routes",
        "TC-SEC-03, TC-SEC-05",
        "product_test",
        "backend test_csrf.py and test_rate_limits.py on the MVP 2 routes; CI scans",
    ),
    Row(
        "Prompt injection",
        "TC-SAFE-01, TC-4.10-04",
        "product_test",
        "autonoetic_eval.injection (43 fixtures, test_injection.py); backend "
        "test_hybrid_retrieval.py (flagged evidence warned, never sole support)",
    ),
    Row(
        "Agent guardrails",
        "TC-4.22-04, TC-4.22-05",
        "product_test",
        "backend test_agents.py (ToolNotAllowed, run limits, checkpoint resume; R8)",
    ),
    Row(
        "Push and webhooks (if TBD-1 is met)",
        "TC-4.2-07",
        "staging",
        "backend test_push.py on the mocks; live proof Z6",
    ),
    Row(
        "MVP 1 deviation closed",
        "M9 report; DEV-01 c022",
        "real_model",
        "Z1",
    ),
    Row(
        "§8 F13 (not a §12 row): Why-not resolves to a recorded runner-up (REQ-4.10-05)",
        "Why-not check",
        REAL_RUN,
        "GET /why-not/fact_version/{id} → adapters.why_not (DbRefs) → scorers.why_not",
        "world_model",
        "why_not",
    ),
)


def real_run_outputs(part: str | None = None) -> set[str]:
    """The ``scores`` keys a real run must produce (for one part, or all)."""
    return {r.output for r in TABLE if r.status == REAL_RUN and (part is None or r.part == part)}


def render() -> str:
    lines = [
        "| §12 requirement | Metric | Scored from a real run? | By |",
        "|---|---|---|---|",
    ]
    for row in TABLE:
        status = f"yes ({row.part})" if row.status == REAL_RUN else row.status.replace("_", " ")
        lines.append(f"| {row.requirement} | {row.metric} | {status} | {row.by} |")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.stdout.buffer.write((render() + "\n").encode("utf-8"))
