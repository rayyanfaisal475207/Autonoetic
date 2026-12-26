"""Step 2: resolve the meeting (REQ-4.12-04).

* **Event**: the calendar event, usable for planning now (``calendar_event_eligible``) and from
  an allowed source. A brief for a project alone has no event.
* **Participants**: the organizer and attendees as identity resolution placed them (the
  ``entity_aliases`` the event's item produced), redirected to their canonical person after a
  merge, without the user. Each carries how sure the identity is: 0.95 when an address of
  theirs was on the invitation, 0.75 for a name alone. Two attendees called Ali Khan stay two
  people when their addresses differ.
* **Project**: the most confident that applies (each confidence below):

  1. an explicit link: "Prepare me" from a project page (1.0);
  2. a current ``works_on`` or ``member_of`` relationship shared by at least two participants
     (0.85): a meeting of three FYP group members is about their project whether the sources say
     they work on it or are members of it (decision D4, 2026-12-25);
  3. a participant who supervises the project, or supervises the user or another participant
     who works on it (0.55): a supervisor meeting has the user and the supervisor alone, so
     no relationship is shared (M3-23, 2026-12-26). A supervisor with several such projects
     names the one the user or another participant works on, and names none if that leaves
     more than one. A title that names a project (0.6) wins over it, since a supervisor
     also meets about other work; a project's proper name alone (0.5) does not;
  4. a keyword match: every distinctive word of the project's name is in the event title, or
     the title holds the project's course code ("CS401 review" for "CS-401 Machine Learning")
     (0.6); else the project's proper name, the capitalised first word of its name that no
     other project's name has ("Brightline steering meeting" for "Brightline portal rebuild"),
     is in the title (0.5, G5).

  No project: the brief is organised by participants and asks "Which project is this meeting
  about?".
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import BriefContext
from autonoetic.memory.entities import course_code
from autonoetic.retrieval.query import terms_of
from autonoetic.suggestions.detector import GENERIC

ProjectMethod = Literal["explicit", "works_on", "member_of", "supervised_by", "keyword"]
CONFIDENCE: dict[ProjectMethod, float] = {
    "explicit": 1.0,
    "works_on": 0.85,
    "member_of": 0.85,
    "supervised_by": 0.55,
    "keyword": 0.6,
}
SHARED_PREDICATES = ("works_on", "member_of")
NAME_CONFIDENCE = 0.5  # the keyword match by the project's proper name alone
# First words of a name that say what kind of thing it is, not which one.
_COMMON_HEADS = {
    "final", "project", "course", "team", "new", "annual", "group", "semester", "assignment",
    "exam", "research", "client", "internal", "general", "university", "department", "msc",
    "bsc", "phd", "fyp", "module", "capstone", "thesis", "dissertation", "internship", "lab",
}  # fmt: skip
MIN_SHARED_WORKS_ON = 2
EMAIL_IDENTITY = 0.95
NAME_IDENTITY = 0.75
_YEAR = re.compile(r"^(19|20)\d\d$")


class EventNotFoundError(Exception):
    """No such event for this user, or it may not be used for planning."""


class ProjectNotFoundError(Exception):
    """No such project for this user."""


@dataclass(frozen=True)
class Participant:
    entity_id: UUID
    display_name: str
    identity_confidence: float


@dataclass(frozen=True)
class Event:
    id: UUID
    source_item_id: UUID
    source_id: UUID
    title: str
    start_at: datetime | None
    start_date: date | None
    all_day: bool
    recurring_event_id: str | None


@dataclass(frozen=True)
class Project:
    entity_id: UUID
    display_name: str
    method: ProjectMethod
    confidence: float


@dataclass
class Meeting:
    event: Event | None
    participants: list[Participant] = field(default_factory=list)
    project: Project | None = None


def distinctive_terms(value: str) -> set[str]:
    """Words that say what something is about: no stop words, generic meeting words or years."""
    return {t for t in terms_of(value) if t not in GENERIC and not _YEAR.match(t)}


def choose_project(candidates: Iterable[Project]) -> Project | None:
    """The most confident candidate; ties go to the name, then the ID (deterministic)."""
    ranked = sorted(candidates, key=lambda p: (-p.confidence, p.display_name, str(p.entity_id)))
    return ranked[0] if ranked else None


def _proper_name(name: str) -> str | None:
    """The capitalised first word of a project's name, when it names this one project."""
    first = name.split()[0] if name.split() else ""
    word = first.strip(".,:;()'\"").lower()
    if not first[:1].isupper() or len(word) < 4 or word in _COMMON_HEADS or word in GENERIC:
        return None
    return word if word in distinctive_terms(name) else None


def keyword_matches(title: str, projects: Sequence[tuple[UUID, str]]) -> list[Project]:
    """Projects the title names: every distinctive word of the name, or the course code; else,
    for one project only, its proper name (module docstring)."""
    words = distinctive_terms(title)
    code = course_code(title)
    found = []
    for entity_id, name in projects:
        name_terms = distinctive_terms(name)
        if (name_terms and name_terms <= words) or (code and course_code(name) == code):
            found.append(Project(entity_id, name, "keyword", CONFIDENCE["keyword"]))
    if found:
        return found
    heads: dict[str, list[tuple[UUID, str]]] = {}
    for entity_id, name in projects:
        head = _proper_name(name)
        if head:
            heads.setdefault(head, []).append((entity_id, name))
    return [
        Project(entity_id, name, "keyword", NAME_CONFIDENCE)
        for head, named in sorted(heads.items())
        if head in words and len(named) == 1
        for entity_id, name in named
    ]


def works_on_matches(
    pairs: Iterable[tuple[UUID, UUID, str, str]], participants: set[UUID]
) -> list[Project]:
    """Projects at least two participants currently work on or are members of; ``pairs`` are
    (person, project, project name, predicate) from current ``works_on`` and ``member_of``
    relationships. The method is ``works_on`` when two participants share that alone."""
    names: dict[UUID, str] = {}
    people: dict[UUID, set[UUID]] = {}
    working: dict[UUID, set[UUID]] = {}
    for person, project, name, predicate in pairs:
        if person in participants:
            names[project] = name
            people.setdefault(project, set()).add(person)
            if predicate == "works_on":
                working.setdefault(project, set()).add(person)
    found = []
    for project, who in people.items():
        if len(who) < MIN_SHARED_WORKS_ON:
            continue
        method: ProjectMethod = (
            "works_on" if len(working.get(project, ())) >= MIN_SHARED_WORKS_ON else "member_of"
        )
        found.append(Project(project, names[project], method, CONFIDENCE[method]))
    return found


def supervised_matches(
    supervision: Iterable[tuple[UUID, UUID, str, str]],
    pairs: Iterable[tuple[UUID, UUID, str, str]],
    participants: set[UUID],
    self_ids: set[UUID],
) -> list[Project]:
    """Projects a participant supervises (step 2, rule 3). ``supervision`` holds (subject,
    supervisor, subject type, subject name) from current ``supervised_by`` relationships;
    ``pairs`` are the ``works_on`` and ``member_of`` rows :func:`works_on_matches` reads;
    ``self_ids`` are the user's own entities, who attend but are not participants."""
    people = participants | self_ids
    names: dict[UUID, str] = {}
    projects_of: dict[UUID, set[UUID]] = {}
    for person, project, name, _predicate in pairs:
        names[project] = name
        projects_of.setdefault(person, set()).add(project)
    supervised: dict[UUID, set[UUID]] = {}
    for subject, supervisor, kind, name in supervision:
        if supervisor not in participants:
            continue
        if kind == "project":
            names[subject] = name
            supervised.setdefault(supervisor, set()).add(subject)
        elif kind == "person" and subject in people and subject != supervisor:
            supervised.setdefault(supervisor, set()).update(projects_of.get(subject, ()))
    found = []
    for supervisor, projects in sorted(supervised.items(), key=lambda item: str(item[0])):
        if len(projects) > 1:
            theirs = {p for person in people - {supervisor} for p in projects_of.get(person, ())}
            projects = projects & theirs or projects
        if len(projects) == 1:
            project = next(iter(projects))
            found.append(
                Project(project, names[project], "supervised_by", CONFIDENCE["supervised_by"])
            )
    return found


def load_event(session: Session, ctx: BriefContext, event_id: UUID) -> Event:
    row = session.execute(
        text(
            "SELECT e.id, e.source_item_id, e.source_id, coalesce(e.title, ''), e.start_at,"
            " e.start_date, e.all_day, e.recurring_event_id FROM calendar_events e"
            " WHERE e.id = :e AND e.status <> 'cancelled'"
            " AND calendar_event_eligible(e.id, :purpose)"
        ),
        {"e": event_id, "purpose": ctx.purpose.value},
    ).first()
    if row is None or row[2] not in ctx.allowed_source_ids:
        raise EventNotFoundError("no such event")
    return Event(*row)


def participants_of(session: Session, ctx: BriefContext, event: Event) -> list[Participant]:
    rows = session.execute(
        text(
            "SELECT en.id, en.display_name, bool_or(a.alias_type = 'email')"
            " FROM entity_aliases a"
            " JOIN entities en ON en.id = entity_canonical_id(a.entity_id)"
            " WHERE a.source_item_id = :item AND a.role IN ('organizer', 'attendee')"
            " AND NOT en.is_self AND en.status = 'active' AND en.entity_type = 'person'"
            " GROUP BY en.id, en.display_name ORDER BY en.display_name, en.id"
        ),
        {"item": event.source_item_id},
    ).all()
    return [
        Participant(entity_id, name, EMAIL_IDENTITY if by_email else NAME_IDENTITY)
        for entity_id, name, by_email in rows
    ]


def _projects(session: Session, ctx: BriefContext) -> list[tuple[UUID, str]]:
    """Projects known from a source usable for planning: a fact about them that may be used,
    or a mention in an item from an allowed source."""
    rows = session.execute(
        text(
            "SELECT e.id, e.display_name FROM entities e WHERE e.entity_type = 'project'"
            " AND e.status = 'active' AND e.id = entity_canonical_id(e.id)"
            " AND (EXISTS (SELECT 1 FROM facts f JOIN fact_versions v ON v.fact_id = f.id"
            "              WHERE entity_canonical_id(f.subject_entity_id) = e.id"
            "              AND retrieval_eligible('fact_version', v.id, :purpose, true, :now))"
            "      OR EXISTS (SELECT 1 FROM entity_aliases a"
            "                 JOIN source_items i ON i.id = a.source_item_id"
            "                 WHERE entity_canonical_id(a.entity_id) = e.id"
            "                 AND i.status = 'active' AND i.source_id = ANY(:sources)))"
            " ORDER BY e.display_name, e.id"
        ),
        {
            "purpose": ctx.purpose.value,
            "now": ctx.now,
            "sources": sorted(ctx.allowed_source_ids),
        },
    ).all()
    return [(r[0], r[1]) for r in rows]


def _works_on(session: Session, ctx: BriefContext) -> list[tuple[UUID, UUID, str, str]]:
    rows = session.execute(
        text(
            "SELECT entity_canonical_id(r.subject_entity_id), p.id, p.display_name, r.predicate"
            " FROM relationships r"
            " JOIN entities p ON p.id = entity_canonical_id(r.object_entity_id)"
            " WHERE r.predicate IN ('works_on', 'member_of') AND r.rel_status = 'current'"
            " AND r.is_latest"
            " AND p.entity_type = 'project' AND p.status = 'active'"
            " AND r.fact_version_id IS NOT NULL"
            " AND retrieval_eligible('fact_version', r.fact_version_id, :purpose, false, :now)"
        ),
        {"purpose": ctx.purpose.value, "now": ctx.now},
    ).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def _supervision(session: Session, ctx: BriefContext) -> list[tuple[UUID, UUID, str, str]]:
    rows = session.execute(
        text(
            "SELECT s.id, entity_canonical_id(r.object_entity_id), s.entity_type, s.display_name"
            " FROM relationships r"
            " JOIN entities s ON s.id = entity_canonical_id(r.subject_entity_id)"
            " WHERE r.predicate = 'supervised_by' AND r.rel_status = 'current' AND r.is_latest"
            " AND s.entity_type IN ('project', 'person') AND s.status = 'active'"
            " AND r.fact_version_id IS NOT NULL"
            " AND retrieval_eligible('fact_version', r.fact_version_id, :purpose, false, :now)"
        ),
        {"purpose": ctx.purpose.value, "now": ctx.now},
    ).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def _self_ids(session: Session) -> set[UUID]:
    rows = session.execute(
        text("SELECT id FROM entities WHERE is_self AND status = 'active'")
    ).all()
    return {r[0] for r in rows}


def load_project(session: Session, project_id: UUID) -> Project:
    row = session.execute(
        text(
            "SELECT id, display_name FROM entities WHERE id = entity_canonical_id(:p)"
            " AND entity_type = 'project' AND status = 'active'"
        ),
        {"p": project_id},
    ).first()
    if row is None:
        raise ProjectNotFoundError("no such project")
    return Project(row[0], row[1], "explicit", CONFIDENCE["explicit"])


def project_for(
    session: Session, ctx: BriefContext, title: str, participants: Sequence[Participant]
) -> Project | None:
    """The project a meeting is about, by shared ``works_on`` or ``member_of``, by a
    participant's supervision, or keyword (step 2)."""
    people = {p.entity_id for p in participants}
    pairs = _works_on(session, ctx)
    return choose_project(
        works_on_matches(pairs, people)
        + supervised_matches(_supervision(session, ctx), pairs, people, _self_ids(session))
        + keyword_matches(title, _projects(session, ctx))
    )


def resolve_meeting(
    session: Session,
    ctx: BriefContext,
    *,
    event_id: UUID | None,
    project_id: UUID | None,
) -> Meeting:
    """Step 2. ``project_id`` is the explicit link and wins over any inferred project."""
    event = load_event(session, ctx, event_id) if event_id is not None else None
    participants = participants_of(session, ctx, event) if event is not None else []
    if project_id is not None:
        project: Project | None = load_project(session, project_id)
    elif event is not None:
        project = project_for(session, ctx, event.title, participants)
    else:
        project = None
    return Meeting(event=event, participants=participants, project=project)


def overlap(a: set[UUID], b: set[UUID]) -> float:
    """Share of this meeting's participants (``a``) who were also at the other (``b``)."""
    return len(a & b) / len(a) if a else 0.0
