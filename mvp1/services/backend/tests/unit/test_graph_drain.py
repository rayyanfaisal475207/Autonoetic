"""The graph queue and the backlog drain schedule (MVP2 3). The drain itself runs against
real stores in ``tests/integration/test_graph_projection.py``."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from autonoetic_contracts.events import EventEnvelope, EventType
from prometheus_client import REGISTRY

from autonoetic.projection.graph.drain import GraphDrainSchedule
from autonoetic.workers.runtime import GRAPH_QUEUE, GRAPH_TASK, TASK, publisher

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


def _event(event_type: EventType) -> EventEnvelope:
    aggregate = uuid4()
    return EventEnvelope(
        event_id=uuid4(),
        event_type=event_type,
        user_id=uuid4(),
        aggregate_type="test",
        aggregate_id=aggregate,
        aggregate_version=1,
        occurred_at=NOW,
        idempotency_key=f"{event_type.value}:{aggregate}:1",
    )


def _sends(graph_enabled: bool, event: EventEnvelope) -> list[tuple[str, str | None]]:
    sent: list[tuple[str, str | None]] = []

    def send_task(name: str, args: list[Any], queue: str | None = None) -> None:
        sent.append((name, queue))

    publisher(send_task, graph_enabled=graph_enabled)(event)
    return sent


def test_graph_events_also_go_to_the_graph_queue_when_the_graph_is_on() -> None:
    changed = _event(EventType.FACT_VERSION_CREATED)
    assert _sends(True, changed) == [(TASK, None), (GRAPH_TASK, GRAPH_QUEUE)]
    assert _sends(False, changed) == [(TASK, None)]


def test_events_the_graph_does_not_use_stay_on_the_main_queue() -> None:
    assert _sends(True, _event(EventType.CHUNKS_CREATED)) == [(TASK, None)]


def test_each_user_with_a_backlog_is_asked_for_once_a_minute() -> None:
    a, b = uuid4(), uuid4()
    backlog = {"users": [a, b], "rows": 7}
    sent: list[UUID] = []
    schedule = GraphDrainSchedule(
        lambda limit: (backlog["users"][:limit], backlog["rows"]),  # type: ignore[index]
        sent.append,
    )
    assert schedule.tick(NOW) == 2
    assert REGISTRY.get_sample_value("autonoetic_graph_projection_backlog") == 7
    assert schedule.tick(NOW + timedelta(seconds=30)) == 0  # Neo4j may still be down
    assert schedule.tick(NOW + timedelta(seconds=61)) == 2
    backlog.update(users=[], rows=0)
    assert schedule.tick(NOW + timedelta(seconds=200)) == 0
    assert REGISTRY.get_sample_value("autonoetic_graph_projection_backlog") == 0
    assert sent == [a, b, a, b] and schedule.sent_at == {}
