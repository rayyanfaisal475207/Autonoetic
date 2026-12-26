"""MVP1 11: the internal evaluation view's API is evaluator-only, reads through the evaluation
login, and shows the latest run with its targets and cases; /me tells the web app about roles
and demo accounts."""

import json
from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant

pytestmark = pytest.mark.integration


def signed_in(database: Database, tenant: Tenant, *, with_eval: bool = True) -> TestClient:
    app = create_app(
        settings=Settings(environment="test"),
        engine=database.app,
        clock=SimulatedClock(START),
        eval_engine=database.eval if with_eval else None,
    )
    client = TestClient(app)
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
        ).status_code
        == 204
    )
    return client


def grant(database: Database, tenant: Tenant) -> None:
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO user_roles (user_id, role, granted_at, granted_by)"
                " VALUES (:u, 'evaluator', now(), 'test')"
            ),
            {"u": tenant.user_id},
        )


def record_run(database: Database, subject: Tenant, metrics: dict[str, object]) -> UUID:
    """A recorded run, written the way the harness writes it (the evaluation login)."""
    run_id = uuid4()
    with database.eval.begin() as conn:
        dataset = conn.execute(
            text(
                "INSERT INTO dataset_versions (id, dataset, version, partition, world_ids,"
                " content_hash, created_at) VALUES (gen_random_uuid(), 'worlds_dev', :v,"
                " 'development', ARRAY['dev-01'], :h, now()) RETURNING id"
            ),
            {"v": f"v-{run_id.hex[:6]}", "h": f"sha256:{run_id.hex}"},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO eval_runs (id, dataset_version_id, world_id, condition,"
                " config_version, git_sha, model_keys, prompt_versions, status, metrics,"
                " started_at, finished_at) VALUES (:i, :d, 'dev-01', 'C', 'unfrozen', 'abc1234',"
                " '{\"answer\": \"stub/stub-v1\"}', '{}', 'succeeded', :m, :s, :f)"
            ),
            {
                "i": run_id,
                "d": dataset,
                "m": json.dumps(metrics),
                "s": START,
                "f": START + timedelta(minutes=3),
            },
        )
        for case_id, correct in (("Q-001", True), ("Q-017", False)):
            conn.execute(
                text(
                    "INSERT INTO eval_case_results (eval_run_id, case_id, user_id, output_ref,"
                    " auto_scores, latency_ms, error) VALUES (:r, :c, :u, :o, :a, 12.5, NULL)"
                ),
                {
                    "r": run_id,
                    "c": case_id,
                    "u": subject.user_id,
                    "o": json.dumps({"answer": "7 March", "status": "answered"}),
                    "a": json.dumps({"behaviour": {"behaviour_correct": correct}}),
                },
            )
    return run_id


@pytest.fixture
def evaluator(database: Database) -> Iterator[Tenant]:
    tenant = make_tenant(database.app, START, label="evaluator")
    grant(database, tenant)
    yield tenant


def test_an_evaluator_sees_the_latest_run_with_its_targets_and_cases(
    database: Database, evaluator: Tenant
) -> None:
    run_id = record_run(
        database,
        evaluator,
        {
            "e06_recall_at_10": 0.7917,
            "e08_grounded_rate": 1.0,
            "e08_unsupported_rate": 0.0,
            "e12_residue": 0,
            "e13_violations": 0,
            "forbidden_claims": 0,
        },
    )
    client = signed_in(database, evaluator)
    me = client.get("/api/v1/me").json()
    assert me["roles"] == ["evaluator"] and me["demo_world"] is None

    runs = client.get("/api/v1/eval/runs", params={"world_id": "dev-01"}).json()
    latest = next(r for r in runs if r["id"] == str(run_id))
    assert latest["partition"] == "development" and latest["condition"] == "C"
    checks = {c["metric"]: c for c in latest["checks"]}
    assert checks["e06_recall_at_10"]["passed"] is False  # 0.79 < 0.85
    assert checks["e06_recall_at_10"]["provisional"] is True
    assert checks["e12_residue"]["passed"] is True and checks["e13_violations"]["passed"] is True

    detail = client.get(f"/api/v1/eval/runs/{run_id}").json()
    assert [c["case_id"] for c in detail["cases"]] == ["Q-001", "Q-017"]
    assert detail["cases"][1]["scores"]["behaviour"]["behaviour_correct"] is False
    assert client.get(f"/api/v1/eval/runs/{uuid4()}").status_code == 404


def test_an_mvp3_run_shows_its_proactive_tiles_and_invariants(
    database: Database, evaluator: Tenant
) -> None:
    """M3-20: a run the MVP 3 harness recorded carries tiles (product against target, or
    not_available while the stage is not built) and the six TC-SAFE-02 invariants."""
    tiles = [
        {
            "metric": "E18",
            "name": "Timing",
            "key": "delivery_f1",
            "label": "Delivery F1 (E18)",
            "comparator": ">=",
            "target": 0.7,
            "provisional": True,
            "reference": 1.0,
            "product": 0.8452,
            "status": "measured",
        },
        {
            "metric": "E17",
            "name": "Need detection",
            "key": "score",
            "label": "Need decision F1 (E17)",
            "comparator": ">=",
            "target": 0.75,
            "provisional": True,
            "reference": 1.0,
            "product": None,
            "status": "not_available",
        },
    ]
    run_id = record_run(
        database,
        evaluator,
        {
            "mvp3": {
                "tiles": tiles,
                "invariants": {"cross_user_leakage": 0, "deletion_residue": 0},
                "stages": {"timing": "measured", "need": "needs_database"},
            }
        },
    )
    client = signed_in(database, evaluator)
    detail = client.get(f"/api/v1/eval/runs/{run_id}").json()
    shown = {t["metric"]: t for t in detail["proactive"]["tiles"]}
    assert shown["E18"]["value"] == 0.8452 and shown["E18"]["passed"] is True
    assert shown["E17"]["status"] == "not_available" and shown["E17"]["passed"] is None
    assert detail["proactive"]["invariants_passed"] is True
    listed = client.get("/api/v1/eval/runs", params={"world_id": "dev-01"}).json()
    assert next(r for r in listed if r["id"] == str(run_id))["proactive"] is not None
    other = make_tenant(database.app, START, label="not-evaluator-mvp3")
    assert signed_in(database, other).get(f"/api/v1/eval/runs/{run_id}").status_code == 404


def test_anyone_else_gets_404_and_an_unconfigured_view_says_so(
    database: Database, evaluator: Tenant
) -> None:
    run_id = record_run(database, evaluator, {})
    other = make_tenant(database.app, START, label="not-evaluator")
    client = signed_in(database, other)
    assert client.get("/api/v1/me").json()["roles"] == []
    assert client.get("/api/v1/eval/runs").status_code == 404
    assert client.get(f"/api/v1/eval/runs/{run_id}").status_code == 404
    # Signed out: 401, as everywhere.
    assert TestClient(client.app).get("/api/v1/eval/runs").status_code == 401

    unconfigured = signed_in(database, evaluator, with_eval=False)
    response = unconfigured.get("/api/v1/eval/runs")
    assert response.status_code == 503 and response.json()["code"] == "service_unavailable"


def test_the_application_role_cannot_read_evaluation_tables_or_grant_roles(
    database: Database, evaluator: Tenant
) -> None:
    from sqlalchemy.exc import ProgrammingError

    from autonoetic.db.engine import tenant_transaction

    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, evaluator.user_id) as session:
            session.execute(text("SELECT count(*) FROM eval_runs"))
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, evaluator.user_id) as session:
            session.execute(
                text(
                    "INSERT INTO user_roles (user_id, role, granted_at, granted_by)"
                    " VALUES (:u, 'evaluator', now(), 'self')"
                ),
                {"u": evaluator.user_id},
            )


def test_me_names_the_demo_world(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="demo")
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO demo_accounts (user_id, world_id, loaded_at, state_digest)"
                " VALUES (:u, :w, now(), 'sha256:x')"
            ),
            {"u": tenant.user_id, "w": f"dev-{tenant.user_id.hex[:6]}"},
        )
    me = signed_in(database, tenant).get("/api/v1/me").json()
    assert me["demo_world"] == f"dev-{tenant.user_id.hex[:6]}"
