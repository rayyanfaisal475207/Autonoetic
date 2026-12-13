"""Step 10: the schema validator and grounding (REQ-4.12-11, REQ-4.12-12, REQ-4.12-14).

* **Schema**: every section is a ``MeetingBrief`` v1 type, so an item without evidence (except
  a ``missing_evidence`` question), an ownerless commitment not marked uncertain or a fact
  change without both versions can't be built at all.
* **Grounding** of the model's draft (:func:`unsupported`): an item is unsupported when it
  cites an evidence ID the slots did not find, or, in a structured section, when it is not
  exactly an item the slots built (a participant with a role the evidence doesn't give is a
  person summary, never accepted). Unsupported items are removed and generation is retried
  once; if the retry still has any, only the structured sections are kept.
* **Permission** (:func:`revalidate`): just before the brief is stored, and again every time it
  is read, every evidence ID is checked with ``retrieval_eligible`` for the planning purpose
  (``history`` for the before side of a change and a disputed value). An item citing anything
  that may no longer be used is dropped: no item ever comes from a disallowed source.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.briefs import BriefQuestion, MeetingBriefDraft, QuestionReason
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import PURPOSE, EvidenceIndex, EvidenceRef

LIST_SECTIONS = (
    "participants",
    "changes_since_last",
    "commitments",
    "deadlines",
    "documents_to_review",
    "talking_points",
    "questions",
)
SINGLE_SECTIONS = ("meeting_purpose", "project_state", "narrative")
# What the model writes; every other section is the slots' own (generate.py).
MODEL_SECTIONS = ("meeting_purpose", "talking_points", "narrative")


@dataclass(frozen=True)
class Unsupported:
    section: str
    position: int  # 0 for a single item

    def code(self) -> str:
        return f"{self.section}:{self.position}"


def item_evidence(item: Any) -> set[UUID]:
    """Every evidence ID an item cites, a project state's milestones included."""
    found = set(getattr(item, "evidence_ids", []) or [])
    for milestone in getattr(item, "milestones", []) or []:
        found |= set(milestone.evidence_ids)
    return found


def _items(draft: MeetingBriefDraft) -> Iterable[tuple[str, int, Any]]:
    for name in SINGLE_SECTIONS:
        item = getattr(draft, name)
        if item is not None:
            yield name, 0, item
    for name in LIST_SECTIONS:
        for position, item in enumerate(getattr(draft, name)):
            yield name, position, item


def unsupported(
    draft: MeetingBriefDraft, structured: MeetingBriefDraft, index: EvidenceIndex
) -> list[Unsupported]:
    """The model draft's items that the slots don't support."""
    found = []
    for section, position, item in _items(draft):
        cited = item_evidence(item)
        gap = isinstance(item, BriefQuestion) and item.reason is QuestionReason.MISSING_EVIDENCE
        if (not cited and not gap) or not all(e in index for e in cited):
            found.append(Unsupported(section, position))
            continue
        if section in MODEL_SECTIONS:
            continue
        # Structured sections belong to the slots: anything else is unsupported.
        built = getattr(structured, section)
        allowed = built if isinstance(built, list) else ([built] if built is not None else [])
        if item not in allowed:
            found.append(Unsupported(section, position))
    return found


def without(draft: MeetingBriefDraft, drop: Sequence[Unsupported]) -> MeetingBriefDraft:
    """The draft with the given items removed."""
    if not drop:
        return draft
    update: dict[str, Any] = {}
    for section in {d.section for d in drop}:
        positions = {d.position for d in drop if d.section == section}
        if section in SINGLE_SECTIONS:
            update[section] = None
        else:
            update[section] = [
                item for i, item in enumerate(getattr(draft, section)) if i not in positions
            ]
    return draft.model_copy(update=update)


def feedback_for(found: Sequence[Unsupported]) -> str:
    codes = ", ".join(u.code() for u in found)
    return (
        "These items were removed because they cite evidence IDs the slots don't give, or "
        f"change a section the system fills: {codes}. Write meeting_purpose, talking_points "
        "and narrative again, citing only evidence IDs copied from the slots."
    )


def merge(structured: MeetingBriefDraft, model: MeetingBriefDraft) -> MeetingBriefDraft:
    """The structured sections, with the model's purpose, talking points and narrative where
    the model wrote them (the template's otherwise)."""
    update: dict[str, Any] = {}
    if model.meeting_purpose is not None:
        update["meeting_purpose"] = model.meeting_purpose
    if model.talking_points:
        update["talking_points"] = model.talking_points
    update["narrative"] = model.narrative
    return structured.model_copy(update=update)


def eligibility(session: Session, refs: Iterable[EvidenceRef], now: datetime) -> dict[UUID, bool]:
    """``retrieval_eligible`` for the planning purpose, for every reference at once."""
    refs = list(refs)
    if not refs:
        return {}
    rows = session.execute(
        text(
            "SELECT t.i, retrieval_eligible(t.k, t.i, :purpose, t.h, :now)"
            " FROM unnest(CAST(:kinds AS text[]), CAST(:ids AS uuid[]),"
            " CAST(:history AS boolean[])) AS t(k, i, h)"
        ),
        {
            "kinds": [r.kind for r in refs],
            "ids": [r.ref for r in refs],
            "history": [r.history for r in refs],
            "purpose": PURPOSE.value,
            "now": now,
        },
    ).all()
    return {row[0]: bool(row[1]) for row in rows}


def revalidate(
    session: Session,
    draft: MeetingBriefDraft,
    index: EvidenceIndex,
    now: datetime,
    allowed_sources: frozenset[UUID] | None = None,
) -> tuple[MeetingBriefDraft, int]:
    """The draft without items citing evidence that may not be used for planning now (or that
    came from outside ``allowed_sources``), and how many items were dropped."""
    allowed = eligibility(session, index.refs.values(), now)
    usable = {
        ref
        for ref, ok in allowed.items()
        if ok
        and (
            allowed_sources is None
            or index.refs[ref].source_id is None
            or index.refs[ref].source_id in allowed_sources
        )
    }
    drop: list[Unsupported] = []
    milestones_dropped = 0
    for section, position, item in _items(draft):
        if isinstance(item, BriefQuestion) and not item.evidence_ids:
            continue  # a missing-evidence question cites nothing
        own = set(item.evidence_ids)
        if not own or not own <= usable:
            drop.append(Unsupported(section, position))
    cleaned = without(draft, drop)
    state = cleaned.project_state
    if state is not None and state.milestones:
        kept = [m for m in state.milestones if set(m.evidence_ids) <= usable]
        milestones_dropped = len(state.milestones) - len(kept)
        if milestones_dropped:
            cleaned = cleaned.model_copy(
                update={"project_state": state.model_copy(update={"milestones": kept})}
            )
    return cleaned, len(drop) + milestones_dropped
