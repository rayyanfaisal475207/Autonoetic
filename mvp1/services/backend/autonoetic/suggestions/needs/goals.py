"""The goal need types' interface. M3-09's rules fill it (``goal_needs.py``, on the state
``goals.drift`` reads and the pure rules of ``planning.drift``).

=====================  =================================================  =================
type                   rule (main plan, "Need Detector (C23)")            ``margin``
=====================  =================================================  =================
``goal_stalled``       open milestone, no linked activity for 10 days     days inactive
``missing_milestone``  a deadline and no milestone due before it, or a    none
                       milestone without an estimate
``schedule_conflict``  overlapping sessions or events, or two goals       none
                       whose remaining effort exceeds the shared time
``deadline_at_risk``   goal slack (available minus remaining hours) < 0   days of slack
=====================  =================================================  =================

A rule is a function of :class:`~autonoetic.suggestions.needs.base.RuleContext` that returns
findings, registered by type and name::

    from autonoetic.suggestions.needs.base import register

    register(NeedType.GOAL_STALLED, "drift", goal_stalled)

The engine scores, classifies, records and closes its findings like any other's, on schedule
ticks and on ``goal.*``, ``milestone.*``, ``task.*`` and ``plan.*`` events (``triggers.py``).
Two fields carry the goal's state:

* ``target_current=False`` for a completed goal or milestone: no need;
* ``check_in_only=True`` for a changed or abandoned goal, or one past its deadline awaiting a
  decision: the engine refuses every type but ``goal_stalled`` (REQ-4.15-11).

``goal_links`` tells ``contradiction_detected`` which entities an active goal depends on.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.proactive import NeedType

from autonoetic.suggestions.needs.base import RuleContext

GOAL_NEED_TYPES = frozenset(
    {NeedType.GOAL_STALLED, NeedType.MISSING_MILESTONE, NeedType.SCHEDULE_CONFLICT}
)


@dataclass(frozen=True)
class GoalLink:
    """An active goal depends on what is known about an entity (its project, for example)."""

    entity_id: UUID
    goal_id: UUID
    confidence: float
    valid_until: datetime  # the goal's deadline, or how long the link is worth acting on


GoalLinks = Callable[[RuleContext], list[GoalLink]]

_links: list[GoalLinks] = []


def register_goal_links(provider: GoalLinks | None) -> None:
    """Set the provider of active goals' links (``None``: no goals)."""
    _links[:] = [] if provider is None else [provider]


def goal_links(ctx: RuleContext) -> list[GoalLink]:
    return [link for provider in _links for link in provider(ctx)]
