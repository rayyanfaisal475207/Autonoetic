"""Re-anchoring an event's date or place to the document's project (G2, R4).

A conflict, a brief's deadline and a memory answer all need both sources' values on one stored
fact, keyed by (subject, predicate, qualifier). The extraction model often puts an event's
date or place on whatever the sentence starts with: the hall ("Hall C-101 event_time, final
exam"), a student ("Ali Khan has_deadline, midterm examination"), the event itself ("Midterm
examination event_time"), so the two sources' values land on different facts.

When the document names exactly one project, a date or place claim (``event_time``,
``event_location``, ``has_deadline``, ``due_date``) whose subject is not a project is keyed
under that project, with the event's name as the qualifier: the claim's qualifier, else the
subject's name when the subject is an event or task. A claim with no event name keeps its
subject, and so does every claim in a document that names no project or several, unless the
subject's own name holds a course code an existing project has ("CS-401 midterm exam"): then
that project is the one (the code is left out of the event's name).

The event's name is folded the same way for every such claim, anchored or not: "midterm",
"midterm exam" and "midterm examination" are one event (:func:`event_key`). Other predicates'
qualifiers are unchanged.

A date for one event is one fact, whichever of these predicates the model chose (G2; DEV-01
stored the CS-401 midterm's date as ``event_time``, ``has_deadline`` and ``project_status``):
a date-valued status claim with an event qualifier is a ``has_deadline``, and a date claim
joins the fact of the same subject and qualifier that ``event_time``, ``has_deadline`` or
``due_date`` already holds (:func:`when_predicate`).
"""

import re
from uuid import UUID

from autonoetic_contracts.extraction import EntityType, Predicate
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Fact
from autonoetic.extraction.verify import qualifier_key

EVENT_PREDICATES = frozenset(
    {Predicate.EVENT_TIME, Predicate.EVENT_LOCATION, Predicate.HAS_DEADLINE, Predicate.DUE_DATE}
)
_NAMED_BY_SUBJECT = frozenset({EntityType.EVENT, EntityType.TASK})
_CODE = re.compile(r"(?<![A-Za-z])[A-Z]{2,5}[ -]?\d{3,4}(?!\d)")
_EXAM = {"exam", "exams", "examination", "examinations"}


def event_key(qualifier: str | None) -> str | None:
    """An event's qualifier with a trailing word for "exam" dropped, when a word is left."""
    if not qualifier:
        return qualifier
    words = qualifier.split()
    if len(words) > 1 and words[-1] in _EXAM:
        words = words[:-1]
    return " ".join(words)


def anchored(
    predicate: Predicate,
    subject_type: EntityType,
    subject_name: str,
    qualifier: str | None,
    projects: set[UUID],
    coded_project: UUID | None = None,
) -> tuple[UUID, str] | None:
    """The (project, qualifier) to key the claim under, or None to keep it as it is.
    ``coded_project``: the project the subject's course code names, if any."""
    if predicate not in EVENT_PREDICATES or subject_type == EntityType.PROJECT:
        return None
    if len(projects) == 1:
        project = next(iter(projects))
    elif coded_project is not None:
        project = coded_project
    else:
        return None
    named = _CODE.sub(" ", subject_name) if coded_project == project else subject_name
    event = qualifier or (qualifier_key(named) if subject_type in _NAMED_BY_SUBJECT else None)
    if not event:
        return None
    return project, event_key(event) or event


WHEN_PREDICATES = (Predicate.EVENT_TIME, Predicate.HAS_DEADLINE, Predicate.DUE_DATE)
_STATUS = frozenset({Predicate.PROJECT_STATUS, Predicate.MILESTONE_STATUS})


def when_predicate(
    session: Session,
    user_id: UUID,
    subject_id: UUID,
    predicate: Predicate,
    qualifier: str | None,
    dated: bool,
) -> Predicate:
    """The predicate a date claim is stored under (module docstring)."""
    if (
        not dated
        or not qualifier
        or (predicate not in WHEN_PREDICATES and predicate not in _STATUS)
    ):
        return predicate
    found = session.scalar(
        select(Fact.predicate)
        .where(
            Fact.user_id == user_id,
            Fact.subject_entity_id == subject_id,
            Fact.qualifier_key == qualifier,
            Fact.predicate.in_([p.value for p in WHEN_PREDICATES]),
        )
        .order_by(Fact.created_at, Fact.id)
        .limit(1)
    )
    if found is not None:
        return Predicate(found)
    return Predicate.HAS_DEADLINE if predicate in _STATUS else predicate
