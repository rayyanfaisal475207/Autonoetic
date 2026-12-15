"""R8's slots as the brief prompts' evidence pack (``brief`` v1 and v2, M12; MVP2 8).

R8's pipeline builds the structured sections from the slots (``pipeline.gather``) and asks a
model for the parts a model writes: the meeting's purpose, talking points and a narrative
(``grounding.MODEL_SECTIONS``). With ``AUTONOETIC_BRIEF_PROMPT_VERSION`` "1" or "2" that call
uses the prompts measured in M12/M13 (``briefs.prompt``) instead of R8's ``meeting-brief`` v1:

* :func:`pack_from_slots` turns the slots into a :class:`~autonoetic.briefs.prompt.BriefPack`.
  Every item keeps the evidence IDs R8 found. What brief v2 needs to know is "not current"
  comes from R8's own fields: the before side of each fact change (R8 writes a change as
  ``"<What> changed: <before> → <after>"`` and cites both versions) is a not-current value.
  Conflict questions (``Which … is current: “A” or “B”?``) become disputed conflicts.
* :func:`model_sections` composes the model's answer with ``to_draft`` (v2 removes every
  sentence that states a not-current value) and keeps only the purpose, the talking points and
  the narrative. Every other section stays the slots' own, so R8's grounding and merge run
  unchanged. A ref the pack doesn't have is not dropped silently: it reaches R8's grounding as
  an evidence ID no slot has, so R8 retries once and then keeps only the structured sections,
  as it does for an invented citation from its own prompt. Participants are never taken from
  the model, so no person summary can reach the brief.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from autonoetic_contracts.briefs import (
    ChangeKind,
    MeetingBriefDraft,
    MissingAccess,
    QuestionReason,
)

from autonoetic.briefs.prompt import (
    BriefAnswer,
    BriefPack,
    PackChange,
    PackCommitment,
    PackConflict,
    PackDocument,
    PackEvidence,
    PackFact,
    PackMissing,
    PackPerson,
    to_draft,
)

USER_NAME = "the user"  # the slots don't carry the user's name
# R8's own wording (briefs.changes): a fact change and a conflict question.
_CHANGE = re.compile(r"^(?P<what>.+?) changed: (?P<before>.*) → (?P<after>.*)$", re.S)
_CONFLICT = re.compile(r"^Which (?P<what>.+?) is current: ")
_QUOTED = re.compile(r"“(.*?)”")


@dataclass(frozen=True)
class Frame:
    """What the pack needs about the meeting beyond the slots (from ``pipeline.Gathered``)."""

    title: str
    start: datetime
    timezone: str
    as_of: datetime
    project: str | None
    missing: list[MissingAccess] = field(default_factory=list)


def unknown_evidence(ref: str) -> UUID:
    """The evidence ID a ref the pack doesn't have is passed on as: no slot ever has it."""
    return uuid5(NAMESPACE_URL, f"autonoetic:brief-pack:unknown-ref:{ref}")


class _Refs:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"E{self.n}"


def pack_from_slots(structured: MeetingBriefDraft, frame: Frame) -> BriefPack:
    refs = _Refs()

    def evidence(ids: list[UUID], source: str) -> PackEvidence:
        return PackEvidence(refs.next(), tuple(ids), source)

    purpose = structured.meeting_purpose
    pack = BriefPack(
        title=frame.title,
        start=frame.start,
        timezone=frame.timezone,
        as_of=frame.as_of,
        user_name=USER_NAME,
        project=frame.project,
        meeting=evidence(list(purpose.evidence_ids) if purpose else [], "calendar"),
    )
    subject = frame.project or frame.title
    people: dict[UUID, PackPerson] = {}
    for i, p in enumerate(structured.participants, 1):
        person = PackPerson(f"P{i}", p.entity_id, p.display_name)
        people[p.entity_id] = person
        pack.people.append(person)
        if p.role_context:
            role = evidence(list(p.evidence_ids), "participant role")
            pack.facts.append(
                PackFact(role.ref, p.display_name, "role", "role", p.role_context, None, True, role)
            )
    state = structured.project_state
    if state is not None:
        found = evidence(list(state.evidence_ids), "project state")
        summary = f"{state.summary} ({state.status})" if state.status else state.summary
        pack.facts.append(
            PackFact(found.ref, subject, "project state", "state", summary, None, True, found)
        )
        for m in state.milestones:
            mine = evidence(list(m.evidence_ids), "milestone")
            value = str(m.due) if m.due is not None else (m.status or m.title)
            pack.facts.append(
                PackFact(mine.ref, subject, m.title, "milestone", value, m.due, True, mine)
            )
    for d in structured.deadlines:
        found = evidence(list(d.evidence_ids), "deadline")
        pack.facts.append(
            PackFact(found.ref, d.subject, "deadline", "due", str(d.due), d.due, True, found)
        )
    for c in structured.changes_since_last:
        match = _CHANGE.match(c.description)
        found = evidence(list(c.evidence_ids), "change")
        if c.change_kind is ChangeKind.FACT_VERSION and match and c.before_version_id:
            what, before = match["what"], match["before"]
            pack.changes.append(
                PackChange(
                    found.ref,
                    subject,
                    what,
                    before,
                    match["after"],
                    c.before_version_id,
                    c.after_version_id,
                    c.changed_at,
                    found,
                )
            )
            # The before side has been replaced: brief v2 never states it outside the change.
            old = evidence(list(c.evidence_ids), "replaced value")
            pack.facts.append(PackFact(old.ref, subject, what, "value", before, None, False, old))
        else:
            pack.documents.append(PackDocument(found.ref, c.description, c.after_version_id, found))
    for k in structured.commitments:
        owner = None
        if k.owner_entity_id is not None:
            owner = people.get(k.owner_entity_id) or PackPerson(
                f"P{len(pack.people) + 1}", k.owner_entity_id, "someone not at the meeting"
            )
        found = evidence(list(k.evidence_ids), "commitment")
        pack.commitments.append(
            PackCommitment(found.ref, k.action, owner, k.uncertain, k.due, found, k.commitment_id)
        )
    for q in structured.questions:
        what = _CONFLICT.match(q.text)
        values = _QUOTED.findall(q.text)
        if q.reason is not QuestionReason.CONFLICT or what is None or len(values) < 2:
            continue
        ids = list(q.evidence_ids)
        sides = []
        for value in values:
            side = evidence(ids, "conflict")
            sides.append(
                PackFact(side.ref, subject, what["what"], "value", value, None, True, side)
            )
        pack.conflicts.append(PackConflict(what["what"], tuple(sides), None, None))
    for doc in structured.documents_to_review:
        found = evidence(list(doc.evidence_ids), "document")
        pack.documents.append(PackDocument(found.ref, doc.why, doc.document_version_id, found))
    pack.missing = [
        PackMissing(m.source_type.value, m.reason.value, m.effect) for m in frame.missing
    ]
    return pack


def _with_unknown(answer: BriefAnswer, pack: BriefPack) -> BriefPack:
    """The pack plus every ref the model's purpose, talking points or narrative cites that the
    pack doesn't have, each as evidence no slot has (R8's grounding then refuses it)."""
    known = pack.evidence()
    cited = [
        *(answer.meeting_purpose.refs if answer.meeting_purpose else []),
        *(r for t in answer.talking_points for r in t.refs),
        *(answer.narrative.refs if answer.narrative else []),
    ]
    people = {p.ref for p in pack.people}  # a person ref is no evidence: dropped, as in eval
    unknown = [r for r in dict.fromkeys(cited) if r not in known and r not in people]
    if not unknown:
        return pack
    extra = [
        PackDocument(r, "", unknown_evidence(r), PackEvidence(r, (unknown_evidence(r),), "none"))
        for r in unknown
    ]
    return BriefPack(**{**pack.__dict__, "documents": [*pack.documents, *extra]})


def model_sections(answer: BriefAnswer, pack: BriefPack, version: str) -> MeetingBriefDraft:
    """The model's purpose, talking points and narrative as R8's grounding takes them."""
    draft = to_draft(answer, _with_unknown(answer, pack), version).draft
    return MeetingBriefDraft(
        meeting_purpose=draft.meeting_purpose,
        talking_points=draft.talking_points,
        narrative=draft.narrative,
    )


__all__ = ["Frame", "model_sections", "pack_from_slots", "unknown_evidence"]
