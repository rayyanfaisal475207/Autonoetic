"""Re-evaluate what depends on a fact when it changes (REQ-4.7-16; TC-4.7-07).

When a fact version is corrected, superseded or deleted, or a correction is undone, the world
state calls every registered re-evaluator with a :class:`FactChange`, inside the same
transaction, so a dependent never outlives the value it was built on:

* ``suggestions`` (built in): every suggestion still pending (shown or snoozed) that cites a
  version of the fact is withdrawn, which also withdraws its insight-feed item, so the pending
  notification is cancelled;
* ``briefs`` (built in, MVP2 8): every live brief that cites a version of the fact is marked
  ``outdated`` with the change's kind as the reason (``briefs/outdated.py``);
* ``plans`` (built in, R5): every proposed plan that cites an evidence span supporting a
  version of the fact, in the plan or in one of its sessions, is planned again
  (``evidence_changed`` trigger; the new plan supersedes it). Plans the user already decided
  stay as decided: their sessions are the user's own choice.

A re-evaluator returns how many dependents it changed. Registration is per process and by name
(registering a name again replaces it), so a module registers once at import. Re-evaluators run
in name order; an exception rolls the whole change back, as any failure in the transaction does.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import FactVersion


class ChangeKind(StrEnum):
    CORRECTED = "corrected"  # a user correction became current
    SUPERSEDED = "superseded"  # the current value was replaced or retired by evidence
    DELETED = "deleted"  # the user deleted the fact
    UNDONE = "undone"  # a correction was undone and the previous value restored


@dataclass(frozen=True)
class FactChange:
    user_id: UUID
    fact_id: UUID
    kind: ChangeKind
    previous_version_id: UUID | None  # the version that was current before the change
    current_version_id: UUID | None  # the version that is current after it (None: no value)
    reason: str  # the selection reason code that caused it
    at: datetime


Reevaluator = Callable[[Session, FactChange], int]

_registry: dict[str, Reevaluator] = {}


def register(name: str, reevaluator: Reevaluator) -> None:
    """Call ``reevaluator`` on every fact change (replaces a re-evaluator of the same name)."""
    _registry[name] = reevaluator


def unregister(name: str) -> None:
    _registry.pop(name, None)


def registered() -> list[str]:
    return sorted(_registry)


def notify(session: Session, change: FactChange) -> dict[str, int]:
    """Run every re-evaluator on ``change``; what each one changed, by name."""
    return {name: _registry[name](session, change) for name in sorted(_registry)}


def fact_version_ids(session: Session, fact_id: UUID) -> list[UUID]:
    return list(session.scalars(select(FactVersion.id).where(FactVersion.fact_id == fact_id)))


def withdraw_suggestions(session: Session, change: FactChange) -> int:
    """Withdraw pending suggestions that cite any version of the changed fact."""
    # Imported here: suggestions read the world state, so a module-level import would be
    # circular.
    from autonoetic.db.models import Suggestion, SuggestionEvidence
    from autonoetic.suggestions.service import withdraw

    versions = fact_version_ids(session, change.fact_id)
    if not versions:
        return 0
    pending = session.scalars(
        select(Suggestion)
        .join(SuggestionEvidence, SuggestionEvidence.suggestion_id == Suggestion.id)
        .where(
            SuggestionEvidence.evidence_kind == "fact_version",
            SuggestionEvidence.evidence_ref.in_(versions),
            Suggestion.status.in_(("shown", "snoozed")),
        )
        .distinct()
    ).all()
    for suggestion in sorted(pending, key=lambda s: str(s.id)):
        withdraw(session, suggestion, "changed", change.at)
    return len(pending)


register("suggestions", withdraw_suggestions)


def outdate_briefs(session: Session, change: FactChange) -> int:
    """Mark live briefs that cite any version of the changed fact outdated."""
    # Imported here: briefs read the world state, so a module-level import would be circular.
    from autonoetic.briefs.outdated import outdate_for_fact_change

    return outdate_for_fact_change(session, change)


register("briefs", outdate_briefs)


def replan_plans(session: Session, change: FactChange) -> int:
    """Ask for a new plan for each proposed plan citing the changed fact's evidence."""
    # Imported here: plans read the world state, so a module-level import would be circular.
    from sqlalchemy import or_

    from autonoetic.db.models import FactVersionEvidence, PlanProposalRow, PlanSessionRow
    from autonoetic.plans.requests import evidence_changed

    versions = fact_version_ids(session, change.fact_id)
    if not versions:
        return 0
    spans = list(
        session.scalars(
            select(FactVersionEvidence.evidence_id)
            .where(FactVersionEvidence.fact_version_id.in_(versions))
            .distinct()
        )
    )
    if not spans:
        return 0
    in_session = select(PlanSessionRow.plan_id).where(PlanSessionRow.evidence_ids.overlap(spans))
    plans = session.scalars(
        select(PlanProposalRow.id)
        .where(
            PlanProposalRow.status == "proposed",
            or_(PlanProposalRow.evidence_ids.overlap(spans), PlanProposalRow.id.in_(in_session)),
        )
        .order_by(PlanProposalRow.id)
    ).all()
    version = str(change.current_version_id or change.kind.value)
    return sum(
        evidence_changed(
            session,
            user_id=change.user_id,
            plan_id=plan_id,
            fact_id=change.fact_id,
            version=f"{version}:{change.at.isoformat()}",
            now=change.at,
        )
        for plan_id in plans
    )


register("plans", replan_plans)
