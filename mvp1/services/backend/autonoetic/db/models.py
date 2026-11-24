"""ORM mappings for the foundation schema (migration 0001).

The migration is the source of truth for constraints, grants and RLS policies; these mappings
describe the columns the application reads and writes.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TZ = TIMESTAMP(timezone=True)


class Base(DeclarativeBase):
    type_annotation_map = {UUID: PG_UUID(as_uuid=True), datetime: TZ, dict[str, Any]: JSONB}


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT)
    display_name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    data_class: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    preferred_format: Mapped[str | None] = mapped_column(Text)
    notification_mode: Mapped[str] = mapped_column(Text)
    quiet_hours: Mapped[dict[str, Any]]
    critical_opt_in: Mapped[bool] = mapped_column(Boolean)
    language_prefs: Mapped[list[str]] = mapped_column(JSONB)
    row_version: Mapped[int] = mapped_column(Integer)


class AppSession(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    ip_hash: Mapped[str | None] = mapped_column(Text)
    ua_hash: Mapped[str | None] = mapped_column(Text)
    reauth_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    consent_type: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column(Text)
    granted_at: Mapped[datetime]
    withdrawn_at: Mapped[datetime | None]


class ConnectedAccount(Base):
    __tablename__ = "connected_accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    provider: Mapped[str] = mapped_column(Text)
    provider_account_hash: Mapped[str] = mapped_column(Text)
    display_email: Mapped[str | None] = mapped_column(Text)
    scopes_granted: Mapped[list[str]] = mapped_column(ARRAY(Text))
    status: Mapped[str] = mapped_column(Text)
    oauth_mode: Mapped[str] = mapped_column(Text)
    last_error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    connected_account_id: Mapped[UUID | None]
    source_type: Mapped[str] = mapped_column(Text)
    provider_container_id: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    connection_status: Mapped[str] = mapped_column(Text)
    retained_data_policy: Mapped[str] = mapped_column(Text)
    retrieval_blocked_reason: Mapped[str] = mapped_column(Text)
    collection_started_at: Mapped[datetime | None]
    collection_stopped_at: Mapped[datetime | None]
    default_authority: Mapped[str] = mapped_column(Text)
    default_reliability: Mapped[float] = mapped_column(Float)
    default_sensitivity: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class AuditLog(Base):
    __tablename__ = "audit_log"
    # Insert-only for the application role (no SELECT), so INSERT must not use RETURNING.
    __table_args__ = {"implicit_returning": False}

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[UUID | None]
    actor: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]]
    ip_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]
    prev_hash: Mapped[str | None] = mapped_column(Text)
    row_hash: Mapped[str] = mapped_column(Text)


class ConfigVersion(Base):
    __tablename__ = "config_versions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict[str, Any]]
    content_hash: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    frozen: Mapped[bool] = mapped_column(Boolean)
    frozen_at: Mapped[datetime | None]


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    # Insert-only for the application role (no SELECT), so INSERT must not use RETURNING.
    __table_args__ = {"implicit_returning": False}

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[UUID]
    user_id: Mapped[UUID]
    aggregate_type: Mapped[str] = mapped_column(Text)
    aggregate_id: Mapped[UUID]
    aggregate_version: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]]
    trace_id: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime]
    created_at: Mapped[datetime]
    published_at: Mapped[datetime | None]
    publish_attempts: Mapped[int] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
