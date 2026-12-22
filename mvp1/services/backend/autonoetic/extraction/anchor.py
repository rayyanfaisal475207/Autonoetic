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
subject, and so does every claim in a document that names no project or several.

The event's name is folded the same way for every such claim, anchored or not: "midterm",
"midterm exam" and "midterm examination" are one event (:func:`event_key`). Other predicates'
qualifiers are unchanged.
"""

from uuid import UUID

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.verify import qualifier_key

EVENT_PREDICATES = frozenset(
    {Predicate.EVENT_TIME, Predicate.EVENT_LOCATION, Predicate.HAS_DEADLINE, Predicate.DUE_DATE}
)
_NAMED_BY_SUBJECT = frozenset({EntityType.EVENT, EntityType.TASK})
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
) -> tuple[UUID, str] | None:
    """The (project, qualifier) to key the claim under, or None to keep it as it is."""
    if predicate not in EVENT_PREDICATES or subject_type == EntityType.PROJECT:
        return None
    if len(projects) != 1:
        return None
    event = qualifier or (
        qualifier_key(subject_name) if subject_type in _NAMED_BY_SUBJECT else None
    )
    if not event:
        return None
    return next(iter(projects)), event_key(event) or event
