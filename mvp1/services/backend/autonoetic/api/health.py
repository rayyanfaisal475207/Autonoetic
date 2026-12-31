"""Liveness and readiness (SDS Table 14 ``/healthz, /readyz``; TC-QUAL-06; MVP3 M3-01).

* ``GET /healthz``: the process answers. No dependency is touched, so a slow database never
  makes the container look dead.
* ``GET /readyz``: the components. ``database`` (PostgreSQL answers ``scheduler_status``),
  ``redis`` (the broker answers PING) and ``scheduler`` (its heartbeat and due-job lag,
  :mod:`autonoetic.scheduling.status`). ``unavailable`` with 503 when the database is down,
  since nothing can be served; ``degraded`` with 200 when Redis is down or the scheduler is
  stale or lagging, since requests are still served and the jobs wait in PostgreSQL.
  ``model`` (MVP3 R1, REQ-4.22-05): ``degraded`` while a model route target's circuit is open
  or half-open; answers then come from the fallback chain (fallback, template or abstention).

Both sit at the root, like ``/metrics``: not under ``/api``, so the web app's proxy never
forwards them, and not in the OpenAPI description. They carry no user data: the scheduler's
numbers are counts and ages across users.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from autonoetic import __version__
from autonoetic.llm_gateway.breaker import model_health
from autonoetic.scheduling.config import default_config
from autonoetic.scheduling.status import scheduler_status


class Liveness(BaseModel):
    status: Literal["ok"]
    version: str


class Component(BaseModel):
    status: str
    detail: dict[str, Any] | None = None


class Readiness(BaseModel):
    status: Literal["ok", "degraded", "unavailable"]
    version: str
    checked_at: datetime
    components: dict[str, Component]


def redis_ping_from(url: str) -> Callable[[], bool]:
    """PING with a one-second budget; a fresh client each time costs a connect, which is fine
    for a probe and never leaves a broken pooled connection behind."""

    def ping() -> bool:
        from redis import Redis

        client = Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        try:
            return bool(client.ping())
        finally:
            client.close()

    return ping


router = APIRouter(include_in_schema=False)


@router.get("/healthz", response_model=Liveness)
def healthz() -> Liveness:
    return Liveness(status="ok", version=__version__)


@router.get("/readyz", response_model=Readiness)
def readyz(request: Request, response: Response) -> Readiness:
    state = request.app.state
    now = state.clock.now()
    components: dict[str, Component] = {}
    config = default_config()
    try:
        status = scheduler_status(state.engine(), config, now=now)
        components["database"] = Component(status="ok")
        components["scheduler"] = Component(
            status=status.state,
            detail={
                "instances": status.instances,
                "last_beat_at": status.last_beat_at.isoformat() if status.last_beat_at else None,
                "heartbeat_age_s": status.heartbeat_age_s,
                "due_jobs": status.due_jobs,
                "due_lag_s": status.due_lag_s,
                "open_runs": status.open_runs,
                "oldest_open_s": status.oldest_open_s,
                "failed_runs_24h": status.failed_runs_24h,
                "last_error": status.last_error,
                "config_version": config.version,
            },
        )
        scheduler_degraded = status.degraded
    except Exception as exc:  # noqa: BLE001 - reported, never raised from a probe
        components["database"] = Component(
            status="unavailable", detail={"error": type(exc).__name__}
        )
        components["scheduler"] = Component(status="unknown")
        scheduler_degraded = True
    try:
        redis_ok = bool(state.redis_ping())
    except Exception:  # noqa: BLE001 - a down broker is a degraded component
        redis_ok = False
    components["redis"] = Component(status="ok" if redis_ok else "unavailable")
    model = model_health()
    components["model"] = Component(status=model.status, detail=model.detail())
    if components["database"].status != "ok":
        overall: Literal["ok", "degraded", "unavailable"] = "unavailable"
        response.status_code = 503
    elif scheduler_degraded or not redis_ok or model.status != "ok":
        overall = "degraded"
    else:
        overall = "ok"
    return Readiness(status=overall, version=__version__, checked_at=now, components=components)
