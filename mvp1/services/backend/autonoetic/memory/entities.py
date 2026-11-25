"""Minimal entities (A1): per user, no merging.

A mention resolves to the user's own entity, else to an entity with the same email, else to an
active entity of the same type with the same normalised name and no conflicting email. Two
people who share a name but have different emails stay separate; two who share a name and have
no emails are treated as one (an accepted MVP 1 limitation; identity resolution is MVP 2).
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Entity, User
from autonoetic.extraction.verify import name_key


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
