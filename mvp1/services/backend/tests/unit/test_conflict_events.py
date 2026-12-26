"""``conflict.opened`` / ``conflict.resolved`` reach the workers (contracts 1.6.0, MVP2 2).

By default no worker consumes them: the dispatcher and the graph worker skip them, and the
publisher sends them to the main queue only. Need Detector v1 does, while it is selected
(MVP3 M3-10). Consumers that ignore event types they don't know keep
working.
"""

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from autonoetic_contracts.events import (
    ConflictGroupKind,
    ConflictOpenedPayload,
    EventEnvelope,
    EventType,
)

from autonoetic.workers.dispatch import (
    CONSUMERS,
    GRAPH_CONSUMERS,
    GRAPH_EVENTS,
    WorkerDeps,
    consumers_for,
    dispatch,
    dispatch_graph,
)
from autonoetic.workers.runtime import GRAPH_TASK, TASK, publisher

USER = UUID("0190f5c9-0000-7000-8000-000000000001")
GROUP = UUID("0190f5c9-0000-7000-8000-000000000002")
FACT = UUID("0190f5c9-0000-7000-8000-000000000003")
VERSION = UUID("0190f5c9-0000-7000-8000-000000000004")
AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


def _opened() -> EventEnvelope:
    payload = ConflictOpenedPayload(
        group_id=GROUP,
        fact_id=FACT,
        claim_key="a" * 64,
        predicate="topic_of",
        kind=ConflictGroupKind.VALUE_CONFLICT,
        version_ids=[VERSION],
        reason_code="UNRESOLVED_CONFLICT",
        needs_review=True,
    )
    return EventEnvelope.create(
        event_id=GROUP,
        event_type=EventType.CONFLICT_OPENED,
        user_id=USER,
        aggregate_type="conflict_group",
        aggregate_id=GROUP,
        aggregate_version=1,
        occurred_at=AT,
        payload=payload.to_payload(),
    )


class _NoDeps:
    """Fails loudly if a consumer runs: none should, for an event nobody consumes. The
    dispatcher itself reads only which need detector is selected."""

    need_detector = "v0"

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"a consumer touched deps.{name}")


def test_no_consumer_runs_on_conflict_events() -> None:
    for event_type in (EventType.CONFLICT_OPENED, EventType.CONFLICT_RESOLVED):
        assert event_type not in CONSUMERS
        assert event_type not in GRAPH_CONSUMERS
        assert event_type not in GRAPH_EVENTS
    deps = cast(WorkerDeps, _NoDeps())
    assert dispatch(deps, _opened()) == []
    assert dispatch_graph(deps, _opened()) == []


def test_only_need_detector_v1_consumes_them() -> None:
    deps = _NoDeps()
    for event_type in (EventType.CONFLICT_OPENED, EventType.CONFLICT_RESOLVED):
        assert consumers_for(cast(WorkerDeps, deps), event_type) == []
    deps.need_detector = "v1"
    for event_type in (EventType.CONFLICT_OPENED, EventType.CONFLICT_RESOLVED):
        found = consumers_for(cast(WorkerDeps, deps), event_type)
        assert [name for name, _ in found] == ["need_detector"]


def test_the_publisher_sends_them_to_the_main_queue_only() -> None:
    sent: list[tuple[str, dict[str, Any]]] = []

    def send_task(name: str, args: list[str], **options: Any) -> None:
        assert EventEnvelope.model_validate_json(args[0]) == _opened()
        sent.append((name, options))

    publisher(send_task, graph_enabled=True)(_opened())
    assert sent == [(TASK, {})]
    assert GRAPH_TASK not in [name for name, _ in sent]
