"""Shared setup for the identity integration tests: items, observations and aliases written
directly, so each test controls exactly what identity resolution sees."""

import secrets
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Entity,
    EntityAlias,
    IdentityObservation,
    Source,
    SourceItem,
)
from autonoetic.identity.normalize import alias_hash, name_block_key, name_tokens


def source(session: Session, user_id: UUID, source_type: str, now: datetime) -> UUID:
    row = Source(
        id=uuid7(now),
        user_id=user_id,
        source_type=source_type,
        provider_container_id=f"{source_type}-{secrets.token_hex(3)}",
        display_name=source_type,
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        default_authority="unknown",
        default_reliability=0.5,
        default_sensitivity="normal",
        created_at=now,
        row_version=1,
    )
    session.add(row)
    session.flush()
    return row.id


def item(session: Session, user_id: UUID, source_id: UUID, now: datetime, kind: str) -> UUID:
    row = SourceItem(
        id=uuid7(now),
        user_id=user_id,
        source_id=source_id,
        provider_item_id=secrets.token_hex(6),
        item_kind=kind,
        title="Item",
        first_seen_at=now,
        last_seen_at=now,
        status="active",
        privacy_level="full",
        sensitivity="normal",
        origin_fingerprint=secrets.token_hex(4),
        data_class="synthetic",
        row_version=1,
    )
    session.add(row)
    session.flush()
    return row.id


def observe(
    session: Session,
    user_id: UUID,
    item_id: UUID,
    now: datetime,
    *,
    name: str | None,
    email: str | None,
    role: str = "attendee",
    is_self: bool = False,
) -> None:
    session.add(
        IdentityObservation(
            id=uuid7(now),
            user_id=user_id,
            source_item_id=item_id,
            role=role,
            email=email,
            display_name=name,
            response_status=None,
            is_self=is_self,
            observed_at=now,
        )
    )
    session.flush()


def person(
    session: Session,
    user_id: UUID,
    now: datetime,
    name: str,
    *,
    email: str | None = None,
    item_id: UUID | None = None,
    verified: bool = False,
) -> UUID:
    """A person entity with a name alias (and an address), as intake would have left it."""
    entity = Entity(
        id=uuid7(now),
        user_id=user_id,
        entity_type="person",
        display_name=name,
        name_key=name_block_key(name),
        email_key=email,
        is_self=False,
        status="active",
        created_at=now,
        row_version=1,
    )
    session.add(entity)
    session.flush()
    key = name_block_key(name)
    alias(session, user_id, entity.id, now, "name", name, key, item_id=item_id)
    if email:
        alias(session, user_id, entity.id, now, "email", email, email, item_id=item_id,
              verified=verified)  # fmt: skip
    return entity.id


def alias(
    session: Session,
    user_id: UUID,
    entity_id: UUID,
    now: datetime,
    alias_type: str,
    display: str,
    normalized: str,
    *,
    item_id: UUID | None = None,
    verified: bool = False,
) -> None:
    session.add(
        EntityAlias(
            id=uuid7(now),
            user_id=user_id,
            entity_id=entity_id,
            alias_type=alias_type,
            value_display=display,
            value_normalized=normalized,
            value_hash=alias_hash(alias_type, normalized),
            tokens=name_tokens(normalized) if alias_type == "name" else [],
            source_type="user" if item_id is None else "calendar",
            origin="user" if item_id is None else "observation",
            source_item_id=item_id,
            evidence_id=None,
            role="attendee" if item_id else None,
            verified=verified,
            is_role_account=False,
            observed_at=now,
            created_at=now,
        )
    )
    session.flush()
