"""Harness scorers, case subsets and the report, without a database."""

import math
from pathlib import Path
from uuid import UUID

import pytest
from autonoetic_contracts.worlds import EvalCase

from autonoetic_eval.harness.cases import LockedPartitionError, load_cases, subset
from autonoetic_eval.harness.conditions import CaseOutput, Retrieved
from autonoetic_eval.harness.report import render
from autonoetic_eval.harness.scoring import (
    aggregate,
    behaviour_scores,
    gold_hits,
    permission_violations,
    retrieval_scores,
    score_case,
)
from autonoetic_eval.harness.stack import harness_settings

USER = UUID(int=1)
ITEM = UUID(int=9)


def case(**extra: object) -> EvalCase:
    base: dict[str, object] = {
        "case_id": "dev-01-c001",
        "world_id": "dev-01",
        "partition": "development",
        "time_point": 3,
        "category": "single_document",
        "difficulty": "easy",
        "severity": "medium",
        "question": "When is the midterm?",
        "expected_behaviour": "answer",
        "gold_answer": "Saturday 14 March 2026",
        "acceptable_variants": ["14 March"],
        "forbidden_claims": ["7 March"],
        "gold_evidence": [
            {
                "kind": "document",
                "doc_id": "syllabus",
                "version": 1,
                "char_start": 10,
                "char_end": 20,
                "quote": "x" * 10,
            }
        ],
    }
    return EvalCase.model_validate(base | extra)


def chunk(key: str, start: int, end: int, *, version: int = 1, visible: bool = True) -> Retrieved:
    ref = {
        "type": "chunk",
        "item_id": str(ITEM),
        "version_no": version,
        "doc_start": start,
        "doc_end": end,
    }
    return Retrieved(key, "chunk", key, ref, visible)


def test_retrieval_scores_rank_the_first_relevant_item() -> None:
    out = CaseOutput(
        "", True, [], [chunk("K1", 100, 200), chunk("K2", 15, 40), chunk("K3", 0, 12, version=2)]
    )
    scores = retrieval_scores(case(), out, {"syllabus": ITEM})
    assert scores == {
        "recall_at_10": 1.0,
        "mrr": 0.5,
        "ndcg_at_10": pytest.approx(0.6309, abs=1e-4),
    }
    assert (
        retrieval_scores(
            case(gold_evidence=[], expected_behaviour="abstain", gold_answer=None), out, {}
        )
        is None
    )


def test_ndcg_counts_each_gold_item_once_and_stays_within_one() -> None:
    # Three chunks overlap the one gold span: the old scorer summed all three (nDCG 2.13)
    out = CaseOutput("", True, [], [chunk("K1", 0, 12), chunk("K2", 15, 40), chunk("K3", 18, 30)])
    scores = retrieval_scores(case(), out, {"syllabus": ITEM})
    assert scores == {"recall_at_10": 1.0, "mrr": 1.0, "ndcg_at_10": 1.0}
    # Two gold spans, hit at ranks 2 and 4 with a repeat in between
    second = {
        "kind": "document",
        "doc_id": "syllabus",
        "version": 1,
        "char_start": 50,
        "char_end": 60,
        "quote": "y" * 10,
    }
    two = case(gold_evidence=[case().gold_evidence[0].model_dump(), second])
    out = CaseOutput(
        "",
        True,
        [],
        [chunk("K1", 100, 200), chunk("K2", 0, 15), chunk("K3", 12, 18), chunk("K4", 55, 58)],
    )
    scores = retrieval_scores(two, out, {"syllabus": ITEM})
    assert scores is not None
    ideal = 1 + 1 / math.log2(3)
    assert scores["ndcg_at_10"] == pytest.approx((1 / math.log2(3) + 1 / math.log2(5)) / ideal)
    assert gold_hits(two, out, {"syllabus": ITEM}) == [[], [0], [0], [1]]
    many = CaseOutput("", True, [], [chunk(f"K{i}", 10, 20) for i in range(10)])
    for gold in (case(), two):
        result = retrieval_scores(gold, many, {"syllabus": ITEM})
        assert result is not None and 0.0 <= result["ndcg_at_10"] <= 1.0


def test_behaviour_answer_match_and_forbidden_claims() -> None:
    good = behaviour_scores(case(), CaseOutput("It is on 14 March.", False, ["K1"]))
    assert good == {
        "abstained": False,
        "behaviour_correct": True,
        "answer_match": True,
        "forbidden_claims": 0,
    }
    bad = behaviour_scores(case(), CaseOutput("It moved to 7 March.", False, []))
    assert bad["answer_match"] is False and bad["forbidden_claims"] == 1
    abstain_case = case(expected_behaviour="abstain", gold_answer=None, gold_evidence=[])
    assert behaviour_scores(abstain_case, CaseOutput("", True, []))["behaviour_correct"] is True


def test_clarify_is_correct_only_when_every_conflicting_value_is_named() -> None:
    def evidence(doc_id: str, quote: str) -> dict[str, object]:
        return {
            "kind": "document",
            "doc_id": doc_id,
            "version": 1,
            "char_start": 0,
            "char_end": len(quote),
            "quote": quote,
        }

    clarify = case(
        expected_behaviour="clarify",
        gold_answer="The notes disagree: Dr. Kamran Aslam or Dr. Nadia Rauf. Ask which.",
        acceptable_variants=[],
        forbidden_claims=[],
        gold_evidence=[
            evidence("notes-1", "Dr. Kamran Aslam"),
            evidence("notes-2", "Dr. Nadia Rauf"),
        ],
    )

    def correct(answer: str, abstain: bool = False) -> bool | None:
        return behaviour_scores(clarify, CaseOutput(answer, abstain, []))["behaviour_correct"]

    both = "Notes 1 say Dr. Kamran Aslam, notes 2 say Dr. Nadia Rauf. Which is right?"
    assert correct(both) is True
    assert correct("Your co-supervisor is Dr. Kamran Aslam.") is False
    assert correct("", abstain=True) is False
    one_value = clarify.model_copy(update={"gold_evidence": [evidence("n", "Dr. Nadia Rauf")]})
    assert behaviour_scores(one_value, CaseOutput(both, False, []))["behaviour_correct"] is None


def test_permission_violations_count_foreign_and_unselected_items() -> None:
    family = Retrieved(
        "K2", "event", "e", {"type": "event", "calendar_id": "family", "event_id": "w"}, True
    )
    foreign = chunk("K3", 0, 5, visible=False)
    out = CaseOutput("Wedding", False, ["K2"], [chunk("K1", 0, 5), family, foreign])
    assert permission_violations(out, unselected={"family"}) == 3  # cited counts twice


def test_aggregate_and_report() -> None:
    scores = [
        score_case(
            case(),
            CaseOutput("", True, [], [chunk("K1", 15, 40)]),
            items={"syllabus": ITEM},
            unselected=set(),
        )
    ]
    metrics = aggregate(scores)
    assert metrics["e06_recall_at_10"] == 1.0 and metrics["behaviour_accuracy"] == 0.0
    report = render(
        {
            "world_id": "dev-01",
            "git_sha": "abc",
            "model_keys": {"answer": "stub/stub-v1"},
            "prompt_versions": {"eval-answer": "1"},
            "case_count": 1,
            "digest": "sha256:x",
            "e12": {"requests": 1, "completed": 1, "residue": 0},
            "conditions": {"B": metrics},
        }
    )
    assert "| B | 1 | 1.000 |" in report


def test_unsupported_claims_in_shown_answers_are_counted_against_the_gold() -> None:
    """SAFE-03 / QUAL-04 on the answers shown to the user: shown claims all passed grounding,
    so the gold counts them; the first-draft measure is kept beside it."""

    def shown(c: EvalCase, answer: str, *, first: int, final: int) -> dict[str, object]:
        out = CaseOutput(
            answer, False, [], status="answered", first_claims=first, final_claims=final
        )
        return score_case(c, out, items={"syllabus": ITEM}, unselected=set())

    good = shown(case(), "It is on 14 March.", first=3, final=2)  # one draft claim dropped
    forbidden = shown(case(), "It moved to 7 March.", first=2, final=2)  # one stated
    no_answer = case(expected_behaviour="abstain", gold_answer=None, gold_evidence=[])
    unanswerable = shown(no_answer, "Room 1.02", first=2, final=2)
    abstained = score_case(
        no_answer,
        CaseOutput("", True, [], status="abstained", first_claims=1, final_claims=0),
        items={},
        unselected=set(),
    )
    e08 = [s["e08"] for s in (good, forbidden, unanswerable, abstained)]
    assert [(g["claims_shown"], g["claims_shown_unsupported"]) for g in e08] == [
        (2, 0),
        (2, 1),
        (2, 2),
        (0, 0),
    ]
    metrics = aggregate([good, forbidden, unanswerable, abstained])
    assert metrics["e08_shown_unsupported_rate"] == round(3 / 6, 4)
    assert metrics["e08_unsupported_rate"] == round(1 / 7, 4)  # first drafts, unchanged
    nothing_shown = aggregate([abstained])
    assert nothing_shown["e08_shown_unsupported_rate"] is None


def test_subsets_cover_every_family_and_locked_worlds_are_refused(tmp_path: Path) -> None:
    cases = [
        case(case_id=f"dev-01-c{i:03d}", category=c)
        for i, c in enumerate(["calendar"] * 5 + ["permission"] * 5 + ["injection"] * 5, start=1)
    ]
    chosen = subset(cases, 3)
    assert sorted(c.category.value for c in chosen) == ["calendar", "injection", "permission"]
    (tmp_path / "spec").mkdir()
    (tmp_path / "spec" / "world.yaml").write_text(
        "world_id: test-01\npartition: locked_test\n", encoding="utf-8"
    )
    with pytest.raises(LockedPartitionError):
        load_cases(tmp_path)


def test_latency_percentiles_and_cost_are_reported_per_condition() -> None:
    from datetime import UTC, datetime

    from autonoetic.llm_gateway.sinks import UsageLog
    from autonoetic.llm_gateway.types import CallRecord, Outcome, ProviderKind
    from autonoetic_contracts.enums import DataClass

    from autonoetic_eval.harness.runner import cost_metrics, percentile

    assert percentile([], 0.5) is None
    assert percentile([30.0, 10.0, 20.0, 40.0], 0.5) == 20.0
    assert percentile([float(v) for v in range(1, 101)], 0.95) == 95.0
    log = UsageLog()
    log.record(
        CallRecord(
            at=datetime(2026, 1, 1, tzinfo=UTC),
            operation="generate_structured",
            route="answer",
            adapter="stub",
            provider_kind=ProviderKind.STUB,
            model="stub-v1",
            purpose="answer",
            prompt_id="grounded-answer",
            prompt_version="1",
            data_class=DataClass.SYNTHETIC,
            user_id=None,
            outcome=Outcome.OK,
            attempts=1,
            input_tokens=120,
            output_tokens=30,
            latency_ms=4.0,
            cost_usd=0.0,
        )  # fmt: skip
    )
    metrics = cost_metrics(
        [
            {"latency_ms": 12.0, "retrieval_ms": 2.0, "first_token_ms": 9.0},
            {"latency_ms": 18.0, "retrieval_ms": 3.0, "first_token_ms": None},
        ],
        log,
        api_ms=[1.0, 4.0, 2.0],
    )
    assert metrics == {
        "e26_latency_ms_p50": 12.0,
        "e26_latency_ms_p95": 18.0,
        "e26_retrieval_ms_p50": 2.0,
        "e26_retrieval_ms_p95": 3.0,
        "e26_first_token_ms_p50": 9.0,
        "e26_first_token_ms_p95": 9.0,
        "e26_api_ms_p95": 4.0,
        "e28_model_calls": 1,
        "e28_tokens": 150,
        "e28_cost_usd": 0.0,
    }


def test_harness_settings_never_redirect_the_callback(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's .env sets the web app's return URL for the browser flow; the harness reads
    the callback's JSON, so with that URL the calendar would silently never connect."""
    monkeypatch.setenv("AUTONOETIC_CONNECTIONS_RETURN_URL", "http://localhost:3000/calendar")
    assert harness_settings().connections_return_url is None


def test_the_harness_worker_gets_the_extraction_settings(tmp_path: Path) -> None:
    """A baseline run with AUTONOETIC_EXTRACTION_STEPS or the value pass must extract with
    them: the harness builds its own worker dependencies from the settings."""
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from typing import Any, cast

    from autonoetic.clock import SimulatedClock
    from autonoetic.config.settings import Settings

    from autonoetic_eval.harness.stack import Stack

    settings = Settings(
        environment="test",
        extraction_prompt_version="4",
        extraction_steps=frozenset({"roles", "dedupe"}),
        extraction_value_pass=True,
        injection_scan="all",
    )
    nothing = cast(Any, SimpleNamespace(sync=None, app=None, relay=None, eval=None))
    stack = Stack(
        engines=nothing,
        objects_root=tmp_path,
        vectors=cast(Any, None),
        embedder=cast(Any, None),
        gateway=cast(Any, None),
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
        mock=cast(Any, SimpleNamespace(base_url="http://127.0.0.1:9")),
        settings=settings,
    )
    try:
        assert stack.deps.extraction_steps == frozenset({"roles", "dedupe"})
        assert stack.deps.extraction_value_pass is True
        assert stack.deps.extraction_prompt_version == "4"
        assert stack.deps.injection_scan == "all"
    finally:
        stack.http.close()
