"""F5 done-when: a scorecard run is repeatable. Also: scorers, schema validity, the CLI."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.llm_gateway import build_gateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.types import Message
from pydantic import ValidationError

from autonoetic_eval.scorecards import load_suite, run_suite
from autonoetic_eval.scorecards.__main__ import main
from autonoetic_eval.scorecards.suite import Suite, Task

SMOKE = Path(__file__).resolve().parents[1] / "scorecards" / "suites" / "gateway-smoke.yaml"
START = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)

ORACLE = {
    "scholarship": {"subject": "scholarship application", "date": "2026-06-12", "time": "16:00"},
    "Bilal": {"owner": "Bilal", "action": "send the revised budget", "due": "2026-03-10"},
    "robotics": {"event": "robotics club demo", "location": "Seminar Room B"},
    "thesis defence": {"answerable": False, "answer": None},
}


def oracle(model: str, messages: Sequence[Message], schema: dict[str, Any] | None) -> str:
    text = messages[-1].content
    for key, answer in ORACLE.items():
        if key in text:
            return json.dumps(answer)
    if "library" in text:
        return "It is open until 23:00."
    return "Tuesday."


def _gateway(stub: StubAdapter) -> LlmGateway:
    route = ModelRoute("stub", "stub-v1")
    return LlmGateway(
        adapters={"stub": stub},
        routes={"extraction": route, "answer": route},
        clock=SimulatedClock(START),
    )


def test_the_smoke_suite_is_valid() -> None:
    suite = load_suite(SMOKE)
    assert len(suite.tasks) == 6 and len(suite.sha256) == 64
    assert {t.scorer for t in suite.tasks} == {"exact", "contains", "fields"}


def test_a_run_is_repeatable() -> None:
    suite = load_suite(SMOKE)
    first = run_suite(
        suite, build_gateway(Settings(), clock=SimulatedClock(START)), repeats=3, started_at=START
    )
    second = run_suite(
        suite, build_gateway(Settings(), clock=SimulatedClock(START)), repeats=3, started_at=START
    )
    assert first["run_id"] == second["run_id"]
    assert json.dumps(first["results"], sort_keys=True) == json.dumps(
        second["results"], sort_keys=True
    )
    results = first["results"]
    assert results["configuration"]["extraction"] == {
        "adapter": "stub",
        "model": "stub-v1",
        "max_tokens": 2048,
    }
    assert results["usage"]["cost_usd"] == 0.0 and results["usage"]["calls"] == 18
    assert all(len(t["scores"]) == 3 for t in results["tasks"])


def test_correct_answers_score_one() -> None:
    report = run_suite(
        load_suite(SMOKE), _gateway(StubAdapter(responder=oracle)), repeats=1, started_at=START
    )
    results = report["results"]
    assert results["score"] == {"mean": 1.0, "sd": 0.0}
    assert results["schema_validity"] == {
        "structured_calls": 4,
        "valid": 4,
        "repaired": 0,
        "rate": 1.0,
    }


def test_repaired_and_invalid_outputs_count_in_schema_validity() -> None:
    suite = load_suite(SMOKE)
    only = Suite.model_validate(suite.model_dump() | {"tasks": [suite.tasks[0].model_dump()]})
    valid = json.dumps(ORACLE["scholarship"])
    stub = StubAdapter(replies=["{}", valid, "nope", "still nope"])
    report = run_suite(only, _gateway(stub), repeats=2, started_at=START)
    task = report["results"]["tasks"][0]
    assert task["outcomes"] == ["repaired", "invalid"] and task["scores"] == [1.0, 0.0]
    assert report["results"]["schema_validity"]["rate"] == 0.5
    assert report["results"]["score"] == {"mean": 0.5, "sd": 0.707107}


def test_tasks_are_checked_for_their_scorer() -> None:
    base = {
        "task_id": "t",
        "route": "answer",
        "prompt_id": "p",
        "prompt_version": "1",
        "messages": [{"role": "user", "content": "q"}],
    }
    with pytest.raises(ValidationError, match="fields scorer"):
        Task.model_validate(
            base
            | {"kind": "structured", "output_type": "deadline", "scorer": "exact", "expected": "x"}
        )
    with pytest.raises(ValidationError, match="output_type"):
        Task.model_validate(
            base | {"kind": "structured", "output_type": "nope", "scorer": "fields", "expected": {}}
        )
    with pytest.raises(ValidationError, match="contains expects"):
        Task.model_validate(base | {"kind": "generate", "scorer": "contains", "expected": "x"})


def test_the_cli_writes_a_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AUTONOETIC_LLM_ROUTES", "AUTONOETIC_LLM_HOSTED_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    from autonoetic.config import get_settings

    get_settings.cache_clear()
    assert main(["run", str(SMOKE), "--repeats", "1", "--out", str(tmp_path)]) == 0
    [path] = list(tmp_path.glob("gateway-smoke-*.json"))
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["results"]["repeats"] == 1 and "timing" in report
