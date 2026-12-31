"""When v1 runs without the user asking: schedule ticks and canonical change events.

* **Tick**: the ``need_detection`` job (``config/scheduling/schedules-v1.yaml``, hourly (P)) runs
  every rule, so a window that opens or a validity that ends is seen even when nothing changed.
* **Change events**: a consumer runs only the rules the event can affect
  (:data:`TYPES_BY_EVENT`), in the event's own delivery. A calendar item is looked at when its
  event changes; a document only through the facts and conflicts it produces.

Both do nothing while ``AUTONOETIC_NEED_DETECTOR`` is ``v0``. A pass that changes no record
writes nothing, not even a run, so both are idempotent.
"""

import time
from collections import Counter
from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.proactive import NeedType
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import User
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.runs.record import RunSpec, Steps, record_run
from autonoetic.suggestions.needs.base import registered_types
from autonoetic.suggestions.needs.config import NeedsConfig, default_config
from autonoetic.suggestions.needs.engine import ALL_TYPES, context, evaluate
from autonoetic.suggestions.needs.store import apply, compare, lock_user

WORKFLOW = "need_detection"
UNCHANGED = "unchanged"

_DEADLINES = frozenset({NeedType.DEADLINE_AT_RISK, NeedType.DEADLINE_CHANGED})
_FACTS = _DEADLINES | {NeedType.CONTRADICTION_DETECTED}
_GOALS = frozenset(
    {
        NeedType.GOAL_STALLED,
        NeedType.MISSING_MILESTONE,
        NeedType.SCHEDULE_CONFLICT,
        NeedType.DEADLINE_AT_RISK,
        NeedType.CONTRADICTION_DETECTED,
    }
)
_CALENDAR = frozenset(
    {
        NeedType.MEETING_PREP_DUE,
        NeedType.CONTRADICTION_DETECTED,
        NeedType.SCHEDULE_CONFLICT,
    }
)
TYPES_BY_EVENT: dict[EventType, frozenset[NeedType]] = {
    EventType.SOURCE_ITEM_CHANGED: _CALENDAR,
    EventType.SOURCE_ITEM_DELETED: _CALENDAR,
    EventType.FACT_VERSION_CREATED: _FACTS,
    EventType.FACT_SUPERSEDED: _FACTS,
    EventType.FACT_DISPUTED: _FACTS,
    EventType.FACT_DELETED: _FACTS,
    EventType.CONFLICT_OPENED: _FACTS,
    EventType.CONFLICT_RESOLVED: _FACTS,
    EventType.GOAL_CREATED: _GOALS,
    EventType.GOAL_STATUS_CHANGED: _GOALS,
    EventType.MILESTONE_CHANGED: _GOALS,
    EventType.TASK_CHANGED: _GOALS,
    EventType.PLAN_SESSION_DECIDED: _GOALS,
    EventType.PLAN_STATUS_CHANGED: _GOALS,
}


def types_for(event: EventEnvelope) -> frozenset[NeedType]:
    """The need types whose rules an event can affect; none for an event v1 ignores."""
    if (
        event.event_type in (EventType.SOURCE_ITEM_CHANGED, EventType.SOURCE_ITEM_DELETED)
        and event.payload.get("item_kind") != "calendar_event"
    ):
        return frozenset()  # a document: its facts and conflicts have events of their own
    return TYPES_BY_EVENT.get(event.event_type, frozenset()) & registered_types()


def run_pass(
    engine: Engine,
    *,
    user_id: UUID,
    now: datetime,
    graph: GraphRepository | None = None,
    types: Collection[NeedType] = ALL_TYPES,
    config: NeedsConfig | None = None,
) -> str:
    """One background detection pass; its outcome code, such as ``detected_1.uncertain_2``."""
    with tenant_transaction(engine, user_id) as session:
        return detect(session, user_id=user_id, now=now, graph=graph, types=types, config=config)


def detect(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    graph: GraphRepository | None = None,
    types: Collection[NeedType] = ALL_TYPES,
    config: NeedsConfig | None = None,
) -> str:
    """:func:`run_pass` in the caller's tenant transaction (the evaluation runs a
    counterfactual case's pass inside a savepoint it then rolls back)."""
    chosen = config or default_config()
    started = time.perf_counter()
    steps = Steps()
    user = session.get(User, user_id)
    if user is None or user.status != "active":
        return "no_user"
    lock_user(session, user_id)
    ctx = context(
        session,
        user_id=user_id,
        now=now,
        timezone=user.timezone,
        graph=graph,
        config=chosen,
    )
    with steps.step("detect"):
        evaluated = evaluate(ctx, types)
    changes = compare(
        session,
        evaluated,
        types=types,
        config_version=chosen.version,
        now=now,
        requested=False,
    )
    if not changes:
        return UNCHANGED
    counts = Counter(e.status.value for e in evaluated)
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow=WORKFLOW,
            trigger="system",
            config_version=chosen.version,
            config=chosen.content,
            limits={},
        ),
        status="succeeded",
        termination_reason="recorded",
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "types": sorted(t.value for t in types),
            "statuses": dict(sorted(counts.items())),
            "opened": len(changes.insert),
            "closed": len(changes.close),
        },
        started_at=now,
        now=now,
    )
    apply(
        session,
        changes,
        user_id=user_id,
        run_id=run.id,
        config_version=chosen.version,
        now=now,
    )
    return ".".join(f"{k}_{counts[k]}" for k in sorted(counts)) or "closed"


def on_event(
    engine: Engine, event: EventEnvelope, *, now: datetime, graph: GraphRepository | None
) -> str:
    """The change trigger: the consumer ``need_detector``."""
    types = types_for(event)
    if not types:
        return UNCHANGED
    return run_pass(engine, user_id=event.user_id, now=now, graph=graph, types=types)
