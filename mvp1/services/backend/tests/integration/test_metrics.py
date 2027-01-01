"""MC6 (QUAL-10, PERF-01): the API's scrape endpoint, trace IDs that follow a request through
the outbox to the worker, worker and relay metrics, and the evaluation-regression gauge."""

import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.config import Settings
from autonoetic.metrics import refresh_eval_regressions
from autonoetic.observability import ContextFilter, JsonFormatter
from autonoetic.workers.runtime import observe_outbox
from tests import docs_fixtures as f
from tests.integration.helpers import PASSWORD, START, Database, Tenant, owner_rows
from tests.integration.test_pipeline import (  # noqa: F401 - fixtures
    SYLLABUS_V1,
    Pipeline,
    pipe,
    tenant,
)

pytestmark = pytest.mark.integration


def api(pipe: Pipeline, tenant: Tenant, **settings: object) -> TestClient:
    client = TestClient(
        create_app(
            settings=Settings(environment="test", **settings),  # type: ignore[arg-type]
            engine=pipe.db.app,
            clock=pipe.clock,
            object_store=pipe.objects,
            eval_engine=pipe.db.eval,
        )
    )
    login = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert login.status_code == 204
    return client


@contextmanager
def json_lines(*names: str) -> Iterator[list[dict[str, object]]]:
    """Collect what ``names`` log, formatted as the processes write it (JSON lines)."""
    lines: list[dict[str, object]] = []
    formatter = JsonFormatter()

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(json.loads(formatter.format(record)))

    handler = Collect()
    handler.addFilter(ContextFilter())
    loggers = [logging.getLogger(name) for name in names]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    try:
        yield lines
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.removeHandler(handler)
            logger.setLevel(level)


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_the_scrape_counts_requests_by_route_template_and_never_by_id(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """TC-PERF-01 (MVP 1 rows): request latency and status by route; no ID in any label."""
    client = api(pipe, tenant)
    secret = uuid4()
    labels = {"method": "GET", "route": "/api/v1/documents/{item_id}"}
    before = sample("autonoetic_http_requests_total", **labels, status="404")
    assert client.get(f"/api/v1/documents/{secret}").status_code == 404
    assert client.get("/api/v1/health").status_code == 200

    scrape = client.get("/metrics")
    assert scrape.status_code == 200
    assert scrape.headers["content-type"].startswith("text/plain")
    body = scrape.text
    assert sample("autonoetic_http_requests_total", **labels, status="404") == before + 1
    assert re.search(
        r'autonoetic_http_request_duration_seconds_bucket\{le="1\.0",method="GET",'
        r'route="/api/v1/health"\} [1-9]',
        body,
    )
    assert str(secret) not in body and tenant.email not in body
    # Not in the API description, not under /api (so the web proxy never forwards it).
    assert "/metrics" not in client.get("/openapi.json").json()["paths"]
    assert api(pipe, tenant, metrics_enabled=False).get("/metrics").status_code == 404


def test_a_trace_id_follows_an_upload_through_the_outbox_to_the_worker(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """The response returns the trace ID; the outbox events carry it; the worker counts its
    events and their lag; the relay reports the backlog it saw."""
    client = api(pipe, tenant)
    sent = "client-trace-0042"
    with json_lines("autonoetic.access") as access:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("syllabus.pdf", f.pdf_lines(SYLLABUS_V1), "application/octet-stream")},
            headers={"X-Trace-Id": sent},
        )
        status = client.get(f"/api/v1/documents/{response.json()['item_id']}/status")
    assert response.status_code == 201, response.text
    assert response.headers["X-Trace-Id"] == sent
    # The access log: one JSON line per response, in its trace, by route template only.
    assert [(line["trace_id"], line["message"].split()[:3]) for line in access] == [  # type: ignore[union-attr]
        (sent, ["POST", "/api/v1/documents", "201"]),
        (status.headers["X-Trace-Id"], ["GET", "/api/v1/documents/{item_id}/status", "200"]),
    ]
    assert response.json()["item_id"] not in json.dumps(access)
    # A header that is not a plain token is replaced, never echoed.
    other = client.get("/api/v1/health", headers={"X-Trace-Id": "<script>"})
    assert re.fullmatch(r"[0-9a-f]{32}", other.headers["X-Trace-Id"])

    traces = owner_rows(
        pipe.db,
        "SELECT DISTINCT trace_id FROM outbox_events WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert traces == [(sent,)]
    observe_outbox(pipe.db.relay, now=pipe.clock.now() + timedelta(seconds=30))
    assert sample("autonoetic_outbox_backlog") >= 1
    assert sample("autonoetic_outbox_oldest_unpublished_seconds") >= 30

    done = sample(
        "autonoetic_worker_events_total",
        event_type="source_item.changed",
        consumer="parser",
        outcome="done",
    )
    lag = sample("autonoetic_projection_lag_seconds_count", consumer="parser")
    with json_lines("autonoetic.workers.dispatch") as worker:
        pipe.drain()
    assert sorted(pipe.ran) == [
        "behaviour_trigger",  # an upload is no approved activity source: it does nothing
        "brief_refresher",
        "chroma_projector",
        "extractor",
        "need_detector",  # v1, the default since M3-26: a change is a detection pass
        "parser",
        "planning_trigger",  # an upload is no calendar event: it plans nothing
    ]
    # The worker logs each event it handled under the request's trace.
    assert {line["trace_id"] for line in worker} == {sent}
    assert sorted(str(line["message"]).split()[0] for line in worker) == sorted(pipe.ran)
    assert (
        sample(
            "autonoetic_worker_events_total",
            event_type="source_item.changed",
            consumer="parser",
            outcome="done",
        )
        == done + 1
    )
    assert sample("autonoetic_projection_lag_seconds_count", consumer="parser") == lag + 1
    # Events the worker wrote while handling the upload carry the same trace.
    assert owner_rows(
        pipe.db,
        "SELECT DISTINCT trace_id FROM outbox_events WHERE user_id = :u",
        u=tenant.user_id,
    ) == [(sent,)]
    observe_outbox(pipe.db.relay, now=pipe.clock.now())
    assert sample("autonoetic_outbox_oldest_unpublished_seconds") == 0


def _eval_run(database: Database, world: str, minutes: int, metrics: dict[str, float]) -> UUID:
    run_id = uuid4()
    with database.eval.begin() as conn:
        dataset = conn.execute(
            text(
                "INSERT INTO dataset_versions (id, dataset, version, partition, world_ids,"
                " content_hash, created_at) VALUES (gen_random_uuid(), 'worlds_dev', :v,"
                " 'development', ARRAY[:w], :h, now()) RETURNING id"
            ),
            {"v": f"v-{run_id.hex[:8]}", "w": world, "h": f"sha256:{run_id.hex}"},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO eval_runs (id, dataset_version_id, world_id, condition,"
                " config_version, git_sha, model_keys, prompt_versions, status, metrics,"
                " started_at, finished_at) VALUES (:i, :d, :w, 'C', 'unfrozen', 'abc1234',"
                " '{}', '{}', 'succeeded', :m, :s, :s)"
            ),
            {
                "i": run_id,
                "d": dataset,
                "w": world,
                "m": json.dumps(metrics),
                "s": START + timedelta(minutes=minutes),
            },
        )
    return run_id


def test_a_drop_in_the_latest_evaluation_run_raises_the_regression_gauge(
    pipe: Pipeline,
) -> None:
    """The EvaluationRegression alert reads this gauge (alert rules: infra/observability)."""
    world = f"mc6-{uuid4().hex[:6]}"
    _eval_run(pipe.db, world, 0, {"e06_mrr": 0.5, "errors": 0})
    refresh_eval_regressions(pipe.db.eval, force=True)
    assert sample("autonoetic_eval_regressions", world=world) == 0
    _eval_run(pipe.db, world, 10, {"e06_mrr": 0.4, "errors": 0})
    refresh_eval_regressions(pipe.db.eval, force=True)
    assert sample("autonoetic_eval_regressions", world=world) == 1


def test_an_answer_reports_retrieval_first_token_and_whole_answer_times(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """E26 by stage (PERF-02, PERF-03, PERF-04): each answer observes all three histograms."""
    from autonoetic.answers.service import AnswerDeps
    from autonoetic.llm_gateway import build_gateway

    client = TestClient(
        create_app(
            settings=Settings(environment="test"),
            engine=pipe.db.app,
            clock=pipe.clock,
            object_store=pipe.objects,
            answers=AnswerDeps(
                engine=pipe.db.app,
                gateway=build_gateway(Settings(environment="test"), clock=pipe.clock),
                vectors=pipe.vectors,
                embedder=pipe.embedder,
            ),
        )
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
        ).status_code
        == 204
    )
    counts = {
        stage: sample("autonoetic_answer_stage_seconds_count", stage=stage, trigger="user")
        for stage in ("retrieval", "first_token", "answer")
    }
    chat = client.post("/api/v1/chat/sessions", json={"title": "timing"}).json()["id"]
    question = "When is the final exam?"
    with json_lines("autonoetic.api.routes_chat") as runs:
        streamed = client.post(f"/api/v1/chat/sessions/{chat}/messages", json={"content": question})
    assert streamed.status_code == 200
    assert "answer.abstained" in streamed.text or "answer.completed" in streamed.text
    # One line for the run, under its run ID and the request's trace; never the question.
    run_id = re.search(r'"run_id":"([0-9a-f-]{36})"', streamed.text)
    assert run_id is not None
    assert [(line["run_id"], line["trace_id"]) for line in runs] == [
        (run_id.group(1), streamed.headers["X-Trace-Id"])
    ]
    assert str(runs[0]["message"]).startswith("answer run ")
    assert question not in json.dumps(runs)
    for stage, before in counts.items():
        assert (
            sample("autonoetic_answer_stage_seconds_count", stage=stage, trigger="user")
            == before + 1
        ), stage
