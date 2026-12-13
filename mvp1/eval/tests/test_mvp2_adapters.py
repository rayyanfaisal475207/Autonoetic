"""R10 scorer adapters, model-free: the Why-not adapter on ``WhyNotOut`` bodies, world
references of stored items, the real run's checks, and the §12 coverage table (every
acceptance row is listed, and every metric a real run scores has a part and an output that
the run produces)."""

import re
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from autonoetic_eval.adapters import why_not as adapter
from autonoetic_eval.adapters.refs import world_source
from autonoetic_eval.mvp2 import coverage, real_run, run
from autonoetic_eval.mvp2.world_model import SCORERS
from autonoetic_eval.scorers import why_not

README = Path(__file__).resolve().parents[3] / "mvp2" / "README.md"
A, B, C = uuid4(), uuid4(), uuid4()
PLACES = {A: "plan@1", B: "gmail:t1/m1"}


def _body(*alternatives: dict[str, Any], chosen: str = "12 March") -> dict[str, Any]:
    return {
        "kind": "fact_version",
        "ref": str(uuid4()),
        "chosen": {"value": chosen, "claim_status": "current", "reason_code": "HIGHER_AUTHORITY"},
        "alternatives": list(alternatives),
        "model_calls": 0,
    }


def _alt(value: str, relation: str, *sources: UUID) -> dict[str, Any]:
    return {
        "kind": "fact_version",
        "ref": str(uuid4()),
        "relation": relation,
        "value": value,
        "sources": [{"kind": "chunk", "ref": str(s)} for s in sources],
    }


def test_the_why_not_adapter_names_the_recorded_runner_up_and_places_its_sources() -> None:
    body = _body(
        _alt("12 March", "replaced", A),  # an earlier copy of the chosen value: not a runner-up
        _alt("10 March", "replaced", A),
        _alt("14 March", "runner_up", B, C),
    )
    out = adapter.why_not_output(body, PLACES.get)
    assert out is not None
    assert out["runner_up"] == "14 March" and out["relation"] == "runner_up"
    assert out["sources"] == ["gmail:t1/m1", f"unresolved:{C}"]
    assert out["model_calls"] == 0
    # Without a runner-up, the replaced value is the answer to "why not?".
    fallback = adapter.why_not_output(_body(_alt("10 March", "replaced", A)), PLACES.get)
    assert fallback is not None and fallback["runner_up"] == "10 March"
    assert fallback["sources"] == ["plan@1"]
    # Nothing but the chosen value: no Why-not, which the scorer counts as missing.
    assert adapter.why_not_output(_body(_alt("12 March", "current", A)), PLACES.get) is None


def test_adapted_why_nots_score_as_the_scorer_says() -> None:
    gold = [
        {
            "conflict_id": "x1",
            "selected": "12 March",
            "runner_ups": [{"value": "10 March", "sources": ["plan@1"]}],
        },
        {
            "conflict_id": "x2",
            "selected": "Hall A",
            "runner_ups": [{"value": "Hall B", "sources": ["gmail:t1/m1"]}],
        },
    ]
    good = adapter.why_not_output(_body(_alt("10 March", "runner_up", A)), PLACES.get)
    wrong_source = adapter.why_not_output(
        _body(_alt("Hall B", "runner_up", A, B), chosen="Hall A"), PLACES.get
    )
    outputs = adapter.outputs({"x1": good, "x2": wrong_source, "x3": None})
    assert set(outputs["why_not"]) == {"x1", "x2"}
    scored = why_not.score(gold, outputs)
    assert scored["coverage"] == 1.0 and scored["resolved_rate"] == 0.5
    assert scored["score"] == 0.5 and scored["model_call_free_rate"] == 1.0
    assert why_not.score(gold, adapter.outputs({"x1": good, "x2": None}))["coverage"] == 0.5


def test_world_sources_carry_the_version_documents_and_drive_files_have() -> None:
    assert world_source("cs401-syllabus", 2) == "cs401-syllabus@2"
    assert world_source("drive:demo-checklist", 1) == "drive:demo-checklist@1"
    assert world_source("gmail:exam-hall/m1", 1) == "gmail:exam-hall/m1"
    assert world_source("calendar:cs401-lecture", None) == "calendar:cs401-lecture"


def _section_12() -> list[str]:
    """The "Requirement" column of the MVP 2 plan's §12 acceptance table."""
    text = README.read_text(encoding="utf-8")
    section = text[text.index("## 12. MVP 2 acceptance evidence") : text.index("**Test Plan cases")]
    return re.findall(r"^\| (?!Requirement \||---)(.+?) \| ", section, re.M)


def test_every_section_12_metric_is_in_the_coverage_table() -> None:
    requirements = _section_12()
    assert len(requirements) == 28
    listed = {row.requirement for row in coverage.TABLE}
    assert sorted(set(requirements) - listed) == []
    assert all(r.startswith("§8") for r in listed - set(requirements))


def test_every_real_run_metric_has_a_part_and_an_output_the_run_produces() -> None:
    for row in coverage.TABLE:
        assert row.status in coverage.STATUSES, row
        assert row.by, row
        if row.status == coverage.REAL_RUN:
            assert row.part in coverage.PARTS and row.output, row
    assert coverage.real_run_outputs("world_model") == set(SCORERS)
    assert coverage.real_run_outputs("api") == {"identity", "e13"}
    # The only open metrics are the ones the table gives a reason for; reranking waits on R9.
    statuses = {row.metric: row.status for row in coverage.TABLE}
    assert statuses["E15 relevance@5, correctness unchanged"] == "pending_r9"
    assert set(real_run.headline({k: {"score": 0} for k in SCORERS})) == {
        "E05",
        "E11",
        "E21",
        "REQ-4.10-05",
    }


def test_the_runner_prints_the_coverage_table(capsys: pytest.CaptureFixture[str]) -> None:
    assert run.main(["--coverage"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("| §12 requirement |")
    assert "yes (world_model)" in printed and "pending r9" in printed
    with pytest.raises(SystemExit):
        run.main([])


def test_the_real_run_checks_catch_broken_plumbing_and_invariants() -> None:
    diagnostics: dict[str, Any] = {
        "world_model": {
            "api_status": {"brief_post:201": 2, "why_not:200": 3},
            "brief_unresolved_citations": [],
            "graph": {"unnamed": 0},
        }
    }
    scores: dict[str, Any] = {name: {"score": 1.0} for name in SCORERS}
    scores["why_not"].update(coverage=1.0, model_call_free_rate=1.0)
    assert real_run.checks(scores, diagnostics) == []
    diagnostics["world_model"]["api_status"]["brief_post:409"] = 1
    diagnostics["world_model"]["brief_unresolved_citations"] = ["unresolved:x"]
    scores["why_not"]["model_call_free_rate"] = 0.5
    scores["e13"] = {"score": 1.0, "e13_violations": 1}
    diagnostics["api"] = {"e13": {"errors": []}}
    failed = real_run.checks(scores, diagnostics)
    assert len(failed) == 4
    assert any(f.startswith("E13") for f in failed)
    assert any("model call" in f for f in failed)
