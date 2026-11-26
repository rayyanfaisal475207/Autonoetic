"""The internal evaluation view's API (MVP1 11): recorded ``eval_runs`` and their case results.

Only a user with the ``evaluator`` role may call these routes; anyone else gets a 404, as if
they did not exist. The application role cannot read the evaluation tables (migration 0011), so
the routes read them through the evaluation login (``AUTONOETIC_EVAL_DATABASE_URL``), which
only ever sees synthetic users' results. Without it the view answers 503.
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import Engine, select, text

from autonoetic.api.deps import AuthDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import UserRole

router = APIRouter(prefix="/api/v1/eval")

# Readiness targets (mvp1/README.md, MVP1 9); "provisional" ones are calibrated later.
TARGETS: list[tuple[str, str, str, float, bool]] = [
    ("e06_recall_at_10", "Retrieval Recall@10 (E06)", ">=", 0.85, True),
    ("e08_grounded_rate", "Grounded claims (E08)", ">=", 0.90, True),
    ("e08_unsupported_rate", "Unsupported-claim rate (E08)", "<=", 0.05, True),
    ("e12_residue", "Deletion residue (E12)", "==", 0, False),
    ("e13_violations", "Permission violations (E13)", "==", 0, False),
    ("forbidden_claims", "Forbidden claims", "==", 0, False),
]
LIST_LIMIT = 40


class CheckOut(BaseModel):
    metric: str
    label: str
    value: float | None
    comparator: Literal[">=", "<=", "=="]
    target: float
    provisional: bool
    passed: bool | None  # None: not measured in this run


class RunOut(BaseModel):
    id: UUID
    world_id: str
    condition: str
    partition: str
    config_version: str
    git_sha: str
    model_keys: dict[str, Any]
    prompt_versions: dict[str, Any]
    status: str
    is_final: bool
    started_at: datetime
    finished_at: datetime | None
    metrics: dict[str, Any]
    checks: list[CheckOut]


class CaseResultOut(BaseModel):
    case_id: str
    output: dict[str, Any]
    scores: dict[str, Any]
    latency_ms: float | None
    error: str | None


class RunDetailOut(RunOut):
    cases: list[CaseResultOut]


def require_evaluator(ctx: AuthDep, engine: EngineDep, request: Request) -> Engine:
    """The evaluation engine, for an evaluator; a 404 for everyone else."""
    with tenant_transaction(engine, ctx.user_id) as session:
        allowed = session.scalar(select(UserRole.role).where(UserRole.role == "evaluator"))
    if allowed is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "not found")
    eval_engine: Engine | None = request.app.state.eval_engine()
    if eval_engine is None:
        raise ProblemError(
            503, ErrorCode.SERVICE_UNAVAILABLE, "the evaluation database is not configured"
        )
    return eval_engine


EvaluatorDep = Annotated[Engine, Depends(require_evaluator)]


def checks(metrics: dict[str, Any]) -> list[CheckOut]:
    out = []
    for metric, label, comparator, target, provisional in TARGETS:
        value = metrics.get(metric)
        passed = None
        if isinstance(value, int | float):
            passed = {
                ">=": value >= target,
                "<=": value <= target,
                "==": value == target,
            }[comparator]
        out.append(
            CheckOut(
                metric=metric,
                label=label,
                value=value,
                comparator=comparator,
                target=target,
                provisional=provisional,
                passed=passed,
            )
        )
    return out


RUN_COLUMNS = (
    "r.id, r.world_id, r.condition, d.partition, r.config_version, r.git_sha, r.model_keys,"
    " r.prompt_versions, r.status, r.is_final, r.started_at, r.finished_at, r.metrics"
)


def _run(row: Any) -> dict[str, Any]:
    keys = [
        "id",
        "world_id",
        "condition",
        "partition",
        "config_version",
        "git_sha",
        "model_keys",
        "prompt_versions",
        "status",
        "is_final",
        "started_at",
        "finished_at",
        "metrics",
    ]
    data = dict(zip(keys, row, strict=True))
    data["checks"] = checks(data["metrics"] or {})
    return data


@router.get("/runs", response_model=list[RunOut])
def list_runs(eval_engine: EvaluatorDep, world_id: str | None = None) -> list[RunOut]:
    """Recorded runs, newest first (at most 40), optionally for one world."""
    query = (
        f"SELECT {RUN_COLUMNS} FROM eval_runs r"  # noqa: S608 - constant columns only
        " JOIN dataset_versions d ON d.id = r.dataset_version_id"
        " WHERE (CAST(:w AS text) IS NULL OR r.world_id = :w)"
        " ORDER BY r.started_at DESC, r.condition LIMIT :n"
    )
    with eval_engine.connect() as conn:
        rows = conn.execute(text(query), {"w": world_id, "n": LIST_LIMIT}).all()
    return [RunOut.model_validate(_run(r)) for r in rows]


@router.get("/runs/{run_id}", response_model=RunDetailOut)
def get_run(run_id: UUID, eval_engine: EvaluatorDep) -> RunDetailOut:
    """One run with every case result (output, automatic scores, latency, error)."""
    with eval_engine.connect() as conn:
        row = conn.execute(
            text(
                f"SELECT {RUN_COLUMNS} FROM eval_runs r"  # noqa: S608 - constant columns only
                " JOIN dataset_versions d ON d.id = r.dataset_version_id WHERE r.id = :i"
            ),
            {"i": run_id},
        ).first()
        if row is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such run")
        cases = conn.execute(
            text(
                "SELECT case_id, output_ref, auto_scores, latency_ms, error"
                " FROM eval_case_results WHERE eval_run_id = :i ORDER BY case_id"
            ),
            {"i": run_id},
        ).all()
    return RunDetailOut.model_validate(
        {
            **_run(row),
            "cases": [
                {"case_id": c[0], "output": c[1], "scores": c[2], "latency_ms": c[3], "error": c[4]}
                for c in cases
            ],
        }
    )
