"""MC6: metric rules that need no database (regressions, model calls, log lines)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from autonoetic_contracts.events import EventType
from prometheus_client import REGISTRY

from autonoetic.llm_gateway.sinks import METRICS
from autonoetic.llm_gateway.types import CallRecord, Outcome
from autonoetic.metrics import DEAD_LETTER_TASKS, regressions, reset_multiprocess_dir
from autonoetic.observability import (
    ContextFilter,
    JsonFormatter,
    accept_trace_id,
    current_trace_id,
    run_scope,
    trace_scope,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def run(world: str, condition: str, minutes: int, **metrics: object) -> dict[str, object]:
    return {
        "world_id": world,
        "condition": condition,
        "metrics": metrics,
        "started_at": T0 + timedelta(minutes=minutes),
    }


def test_a_drop_or_a_broken_invariant_in_the_latest_run_is_a_regression() -> None:
    rows = [
        run("dev-01", "C", 0, e06_mrr=0.50, e08_unsupported_rate=0.10, errors=0),
        run("dev-01", "C", 10, e06_mrr=0.497, e08_unsupported_rate=0.10, errors=0),  # rounding
        run("dev-01", "B", 0, e06_mrr=0.40),
        run("dev-01", "B", 10, e06_mrr=0.30),  # dropped
        run("dev-02", "C", 0, e06_mrr=0.6, e08_unsupported_rate=0.1),
        run("dev-02", "C", 10, e08_unsupported_rate=0.2, e12_residue=1),  # missing, rose, residue
        run("dev-03", "C", 0, errors=2),  # first run: invariants only
    ]
    assert regressions(rows) == {"dev-01": 1, "dev-02": 3, "dev-03": 1}
    # Order of the rows does not matter; the latest by start time is compared.
    assert regressions(list(reversed(rows))) == {"dev-01": 1, "dev-02": 3, "dev-03": 1}


def test_an_ablation_is_compared_with_its_own_runs_not_its_base_condition() -> None:
    """F13: C-graph and C-temporal rows are stored as condition C with their run condition in
    metrics.provenance; a lower C-graph score is no regression of C."""
    ablation = {"run_condition": "C-graph", "base_condition": "C"}
    rows = [
        run("dev-01", "C", 0, e06_mrr=0.60),
        run("dev-01", "C", 10, provenance=ablation, e06_mrr=0.40),  # C-graph's first run
        run("dev-01", "C", 20, e06_mrr=0.60),
    ]
    assert regressions(rows) == {"dev-01": 0}
    rows.append(run("dev-01", "C", 30, provenance=ablation, e06_mrr=0.30))  # C-graph dropped
    assert regressions(rows) == {"dev-01": 1}


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_each_model_call_counts_its_latency_and_tokens_with_codes_only() -> None:
    labels = {"route": "answer", "adapter": "stub"}
    calls = sample("autonoetic_model_calls_total", **labels, outcome="ok")
    tokens = sample("autonoetic_model_tokens_total", route="answer", direction="output")
    seconds = sample("autonoetic_model_call_duration_seconds_count", **labels)
    METRICS.record(
        CallRecord(
            at=T0,
            operation="generate",
            route="answer",
            adapter="stub",
            provider_kind="local",  # type: ignore[arg-type]
            model="stub-v1",
            purpose="answer:C",
            prompt_id="answer",
            prompt_version="1",
            data_class="synthetic",  # type: ignore[arg-type]
            user_id=uuid4(),
            outcome=Outcome.OK,
            attempts=1,
            input_tokens=120,
            output_tokens=30,
            latency_ms=250.0,
            cost_usd=0.0,
        )
    )
    assert sample("autonoetic_model_calls_total", **labels, outcome="ok") == calls + 1
    assert (
        sample("autonoetic_model_tokens_total", route="answer", direction="output") == tokens + 30
    )
    assert sample("autonoetic_model_call_duration_seconds_count", **labels) == seconds + 1


def test_every_dead_letter_series_exists_before_the_first_dead_letter() -> None:
    # Found on the Compose stack (MVP2 3 walk-through): the first deletion.requested dead
    # letter appeared as a new series at 1, increase() read 0 and DeadLetters stayed quiet.
    names = [e.value for e in EventType] + list(DEAD_LETTER_TASKS)
    missing = [
        n
        for n in names
        if REGISTRY.get_sample_value("autonoetic_dead_letters_total", {"event_type": n}) is None
    ]
    assert missing == []


def test_a_worker_start_empties_the_multiprocess_directory_but_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # In Compose the directory is a tmpfs mount point: removing it fails, so only empty it.
    directory = tmp_path / "prometheus"
    (directory / "nested").mkdir(parents=True)
    (directory / "counter_8.db").write_bytes(b"old")
    (directory / "nested" / "x.db").write_bytes(b"old")
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(directory))
    inode = directory.stat().st_ino

    reset_multiprocess_dir()

    assert directory.is_dir()
    assert directory.stat().st_ino == inode
    assert list(directory.iterdir()) == []


def test_trace_ids_are_accepted_only_as_tokens() -> None:
    assert accept_trace_id("abc123def456") == "abc123def456"
    for bad in (None, "", "short", "has spaces in it", "x" * 65, "a@b.example.edu"):
        made = accept_trace_id(bad)
        assert made != bad and len(made) == 32


def test_log_lines_are_json_with_the_trace_and_run_ids() -> None:
    handler_filter, formatter = ContextFilter(), JsonFormatter()

    def line(message: str) -> dict[str, object]:
        record = logging.LogRecord("autonoetic.test", logging.INFO, __file__, 1, message, (), None)
        handler_filter.filter(record)
        return json.loads(formatter.format(record))  # type: ignore[no-any-return]

    outside = line("idle")
    assert (outside["trace_id"], outside["run_id"], outside["level"]) == (None, None, "info")
    run_id = uuid4()
    with trace_scope("trace-0001-abcd") as trace_id, run_scope(run_id):
        inside = line("answer.done")
        assert current_trace_id() == trace_id == "trace-0001-abcd"
    assert (inside["trace_id"], inside["run_id"], inside["message"]) == (
        "trace-0001-abcd",
        str(run_id),
        "answer.done",
    )
    assert current_trace_id() is None
