"""Minimal entities (A1): per user, no merging.

A mention resolves to the user's own entity, else to an entity with the same email, else to an
active entity of the same type with the same normalised name and no conflicting email. Two
people who share a name but have different emails stay separate; two who share a name and have
no emails are treated as one (an accepted MVP 1 limitation; identity resolution is MVP 2).

A project also resolves to one by an alias (G2, R3): the same course code ("CS-401" and "CS-401
Machine Learning"), or a name of two words or more that the other's name begins with
("Brightline portal" and "Brightline portal rebuild"). Never by similarity alone, and only when
one project matches, so two courses or two projects are never joined by a guess.
"""

import re
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Entity, User
from autonoetic.extraction.verify import name_key

# A course code: two to five capitals and three or four digits, with an optional hyphen or space
# ("CS-401", "CS401", "DS 610"). Capitals only, so "Room 101" is not a code.
_CODE = re.compile(r"(?<![A-Za-z])([A-Z]{2,5})[ -]?(\d{3,4})(?!\d)")


def course_code(name: str) -> str | None:
    found = _CODE.search(name)
    return f"{found.group(1)}-{found.group(2)}" if found else None


def _begins_with(longer: str, shorter: str) -> bool:
    words, start = longer.split(), shorter.split()
    return len(start) >= 2 and len(words) > len(start) and words[: len(start)] == start


def _project_alias(session: Session, user_id: UUID, name: str) -> Entity | None:
    """The one active project that ``name`` names by an alias (module docstring), else None."""
    code, key = course_code(name), name_key(name)
    projects = session.scalars(
        select(Entity)
        .where(
            Entity.user_id == user_id,
            Entity.entity_type == "project",
            Entity.status == "active",
            Entity.is_self.is_(False),
        )
        .order_by(Entity.created_at)
    ).all()
    if code:
        by_code = [p for p in projects if course_code(p.display_name) == code]
        # The oldest, if an earlier version left two; a coded name never joins an uncoded one.
        return by_code[0] if by_code else None
    by_name = [
        p
        for p in projects
        if course_code(p.display_name) is None
        and (_begins_with(p.name_key, key) or _begins_with(key, p.name_key))
    ]
    return by_name[0] if len(by_name) == 1 else None


def self_entity(session: Session, user_id: UUID, now: datetime) -> Entity:
    found = session.scalar(select(Entity).where(Entity.user_id == user_id, Entity.is_self))
    if found is not None:
        return found
    user = session.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    entity = Entity(
        id=uuid7(now),
        user_id=user_id,
        entity_type="person",
        display_name=user.display_name or "Me",
        name_key=name_key(user.display_name or "me"),
        email_key=str(user.email).casefold(),
        is_self=True,
        status="active",
        created_at=now,
        row_version=1,
    )
    session.add(entity)
    session.flush()
    return entity


def project_by_code(session: Session, user_id: UUID, name: str) -> UUID | None:
    """The existing project whose course code ``name`` holds ("CS-401 midterm exam"), if any."""
    if course_code(name) is None:
        return None
    found = _project_alias(session, user_id, name)
    return found.id if found is not None else None


def resolve_entity(
    session: Session,
    user_id: UUID,
    *,
    name: str,
    entity_type: str,
    email: str | None,
    is_self: bool,
    now: datetime,
) -> Entity:
    if is_self:
        return self_entity(session, user_id, now)
    email_key = email.casefold() if email else None
    if email_key:
        by_email = session.scalar(
            select(Entity).where(
                Entity.user_id == user_id, Entity.email_key == email_key, Entity.status == "active"
            )
        )
        if by_email is not None:
            return by_email
    key = name_key(name)
    candidates = session.scalars(
        select(Entity)
        .where(
            Entity.user_id == user_id,
            Entity.entity_type == entity_type,
            Entity.name_key == key,
            Entity.status == "active",
            Entity.is_self.is_(False),
        )
        .order_by(Entity.created_at)
    ).all()
    for candidate in candidates:
        if email_key is None or candidate.email_key in (None, email_key):
            if email_key and candidate.email_key is None:
                candidate.email_key = email_key
                candidate.row_version += 1
            return candidate
    if entity_type == "project":
        alias = _project_alias(session, user_id, name)
        if alias is not None:
            return alias
    entity = Entity(
        id=uuid7(now),
        user_id=user_id,
        entity_type=entity_type,
        display_name=name[:300],
        name_key=key,
        email_key=email_key,
        is_self=False,
        status="active",
        created_at=now,
        row_version=1,
    )
    session.add(entity)
    session.flush()
    return entity
