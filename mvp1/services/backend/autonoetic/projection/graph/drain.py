"""Draining the graph backlog (MVP2 3, ADR 006).

Items the projector could not write (Neo4j off or down) stay ``pending`` in
``projection_status``: that table is the durable backlog, so an outage loses nothing. The
scheduler lists the users with pending rows every poll (``projection_pending_users``, a
SECURITY DEFINER function only the sync role may call) and asks the graph worker to drain
each one; :class:`GraphDrainSchedule` keeps it from asking for the same user more than once
a minute while Neo4j is still down. The drain projects the user and then verifies the graph
residue of deletions that Neo4j could not confirm before.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from autonoetic.deletion.graph import verify_graph_deletions
from autonoetic.metrics import GRAPH_PROJECTION_BACKLOG
from autonoetic.projection.graph.projector import STORE, ProjectionResult, project_user
from autonoetic.projection.graph.repository import GraphRepository

Listing = Callable[[int], tuple[list[UUID], int]]
"""Up to ``limit`` users with pending rows, and the number of pending rows in all."""


def pending_listing(engine: Engine) -> Listing:
    """The backlog through the sync role's functions (migration 0032)."""

    def listing(limit: int) -> tuple[list[UUID], int]:
        with Session(engine) as session:
            users = session.scalars(
                text("SELECT projection_pending_users(:store, :limit)"),
                {"store": STORE, "limit": limit},
            )
            ids = [UUID(str(u)) for u in users]
            backlog = session.scalar(text("SELECT projection_backlog(:store)"), {"store": STORE})
        return ids, int(backlog or 0)

    return listing


@dataclass
class GraphDrainSchedule:
    """Requests a drain for each user with a backlog, at most once per ``resend_after``."""

    listing: Listing
    send: Callable[[UUID], None]
    resend_after: timedelta = timedelta(seconds=60)
    limit: int = 100
    sent_at: dict[UUID, datetime] = field(default_factory=dict)

    def tick(self, now: datetime) -> int:
        users, backlog = self.listing(self.limit)
        GRAPH_PROJECTION_BACKLOG.set(backlog)
        self.sent_at = {u: t for u, t in self.sent_at.items() if now - t < self.resend_after}
        sent = 0
        for user_id in users:
            if user_id in self.sent_at:
                continue
            self.send(user_id)
            self.sent_at[user_id] = now
            sent += 1
        return sent


def drain_user(
    engine: Engine, graph: GraphRepository, *, user_id: UUID, now: datetime
) -> tuple[ProjectionResult, int]:
    """Project the user's backlog; once the graph is in line, verify the deletions Neo4j
    could not confirm. Returns the projection and the graph residue still left (0 = all
    verified)."""
    result = project_user(engine, graph, user_id=user_id, now=now)
    residue = (
        verify_graph_deletions(engine, graph, user_id=user_id, now=now) if result.complete else 0
    )
    return result, residue
