"""Briefs the world state outdates (REQ-4.7-16, TC-4.7-07).

Registered on the dependents hook as ``briefs`` (``world_state/dependents.py``): a correction,
an undo, a superseding value or a deletion of a fact marks every live brief citing any version
of it ``outdated``, with the change's kind as the reason, in the same transaction as the change.
The change trigger (``triggers.py``) then remakes it for a meeting in the next 72 hours.

This module reaches no model, connector or network code: the world state imports it.
"""

from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from autonoetic.briefs import store

if TYPE_CHECKING:
    from autonoetic.world_state.dependents import FactChange


def outdate_for_fact_change(session: Session, change: "FactChange") -> int:
    """Mark live briefs citing any version of the changed fact outdated; how many were."""
    from autonoetic.world_state.dependents import fact_version_ids

    versions = fact_version_ids(session, change.fact_id)
    changed = 0
    for row in store.briefs_citing(session, "fact_version", versions):
        if store.mark_outdated(session, row, change.kind.value, change.at):
            changed += 1
    return changed
