"""ORM mappings for the foundation schema (migration 0001).

The migration is the source of truth for constraints, grants and RLS policies; these mappings
describe the columns the application reads and writes.
"""

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    SmallInteger,
    Text,
    Time,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

TZ = TIMESTAMP(timezone=True)


class Base(DeclarativeBase):
    # none_as_null: Python None is SQL NULL, never the JSON value null (deleting content must
    # leave no value at all; the fact_versions trigger checks for SQL NULL).
    type_annotation_map = {
        UUID: PG_UUID(as_uuid=True),
        datetime: TZ,
        dict[str, Any]: JSONB(none_as_null=True),
    }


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
    # morning, afternoon, evening: the user's stated work times (migration 0040)
    preferred_work_times: Mapped[list[str]] = mapped_column(JSONB, default=list)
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


class GoogleIdentity(Base):
    """A Google account linked for sign-in (migration 0031, AU1). Never holds a token."""

    __tablename__ = "google_identity"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    issuer: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(CITEXT)
    email_verified: Mapped[bool] = mapped_column(Boolean)
    linked_at: Mapped[datetime]
    last_sign_in_at: Mapped[datetime | None] = mapped_column(default=None)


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
    reauth_by: Mapped[datetime | None]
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


class OAuthPending(Base):
    __tablename__ = "oauth_pending"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    provider: Mapped[str] = mapped_column(Text)
    state_hash: Mapped[str] = mapped_column(Text)
    key_id: Mapped[str] = mapped_column(Text)
    enc_verifier: Mapped[bytes] = mapped_column(LargeBinary)
    redirect_uri: Mapped[str] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]


class OAuthTokens(Base):
    __tablename__ = "oauth_tokens"
    __table_args__ = {"schema": "secrets"}

    connected_account_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    key_id: Mapped[str] = mapped_column(Text)
    enc_access: Mapped[bytes] = mapped_column(LargeBinary)
    enc_refresh: Mapped[bytes | None] = mapped_column(LargeBinary)
    access_expires_at: Mapped[datetime | None]
    refresh_expiry_hint: Mapped[datetime | None]
    rotated_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]


class SyncCursor(Base):
    __tablename__ = "sync_cursors"

    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    cursor_type: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    obtained_at: Mapped[datetime | None]
    full_sync_required: Mapped[bool] = mapped_column(Boolean)


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    items_seen: Mapped[int] = mapped_column(Integer)
    items_changed: Mapped[int] = mapped_column(Integer)
    items_deleted: Mapped[int] = mapped_column(Integer)
    cursor_before: Mapped[str | None] = mapped_column(Text)
    cursor_after: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    error_code: Mapped[str | None] = mapped_column(Text)


class SyncFailure(Base):
    __tablename__ = "sync_failures"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    sync_job_id: Mapped[UUID]
    provider_item_id: Mapped[str | None] = mapped_column(Text)
    error_class: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    next_retry_at: Mapped[datetime | None]
    dead_lettered_at: Mapped[datetime | None]
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class SourcePermission(Base):
    __tablename__ = "source_permissions"

    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    allowed: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime]


class SourceItem(Base):
    __tablename__ = "source_items"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    provider_item_id: Mapped[str] = mapped_column(Text)
    item_kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    provider_version: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    provider_modified_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text)
    privacy_level: Mapped[str] = mapped_column(Text)
    sensitivity: Mapped[str] = mapped_column(Text)
    origin_fingerprint: Mapped[str] = mapped_column(Text)
    data_class: Mapped[str] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(Integer)
    # The user's authoritative tag on an upload (migration 0030; REQ-4.3-17).
    authority_tag: Mapped[str | None] = mapped_column(Text, default=None)
    authority_set_at: Mapped[datetime | None] = mapped_column(default=None)
    authority_set_by: Mapped[str | None] = mapped_column(Text, default=None)


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    object_key: Mapped[str] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text)
    original_filename: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    origin: Mapped[str] = mapped_column(Text, default="upload")  # upload | drive | gmail


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    version_no: Mapped[int] = mapped_column(Integer)
    artifact_id: Mapped[UUID | None]
    provider_revision_id: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    parse_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    ocr_used: Mapped[bool] = mapped_column(Boolean)
    ocr_mean_conf: Mapped[float | None] = mapped_column(Float)
    language: Mapped[str | None] = mapped_column(Text)
    searchable: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class Tombstone(Base):
    __tablename__ = "tombstones"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    key_hash: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]


class ChunkRow(Base):
    __tablename__ = "chunks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    document_version_id: Mapped[UUID]
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    heading_path: Mapped[list[str]] = mapped_column(ARRAY(Text))
    token_count: Mapped[int] = mapped_column(Integer)
    text_hash: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    # Migration 0027: document | email, and the injection detector's rule when it flagged it.
    provenance: Mapped[str] = mapped_column(Text, default="document")
    injection_rule: Mapped[str | None] = mapped_column(Text, default=None)


class EmbeddingRef(Base):
    __tablename__ = "embedding_refs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    owner_type: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[UUID]
    collection: Mapped[str] = mapped_column(Text)
    embedding_model_version: Mapped[str] = mapped_column(Text)
    projected_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime]


class ConsumerOffset(Base):
    __tablename__ = "consumer_offsets"

    consumer: Mapped[str] = mapped_column(Text, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    processed_at: Mapped[datetime]


class ProjectionStatus(Base):
    """What the graph projector last wrote for one node or edge (migration 0032, MVP2 3)."""

    __tablename__ = "projection_status"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    store: Mapped[str] = mapped_column(Text, primary_key=True)
    item_kind: Mapped[str] = mapped_column(Text, primary_key=True)  # node | edge
    item_type: Mapped[str] = mapped_column(Text, primary_key=True)  # label or relationship type
    canonical_id: Mapped[UUID] = mapped_column(primary_key=True)
    row_version: Mapped[int] = mapped_column(Integer)
    fingerprint: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)  # projected | pending
    updated_at: Mapped[datetime]


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    store: Mapped[str] = mapped_column(Text)
    checked: Mapped[int] = mapped_column(Integer)
    missing: Mapped[int] = mapped_column(Integer)
    stale: Mapped[int] = mapped_column(Integer)
    orphaned: Mapped[int] = mapped_column(Integer)
    repaired: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class DeletionRequest(Base):
    __tablename__ = "deletion_requests"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    scope: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text)
    verified_at: Mapped[datetime | None]
    report: Mapped[dict[str, Any]]


class DeletionTask(Base):
    __tablename__ = "deletion_tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    request_id: Mapped[UUID]
    store: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    removed: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)
    verified: Mapped[bool] = mapped_column(Boolean)
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime]


class CalendarCandidate(Base):
    __tablename__ = "calendar_candidates"

    connected_account_id: Mapped[UUID] = mapped_column(primary_key=True)
    provider_container_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    display_name: Mapped[str] = mapped_column(Text)
    is_primary: Mapped[bool] = mapped_column(Boolean)
    access_role: Mapped[str | None] = mapped_column(Text)
    time_zone: Mapped[str | None] = mapped_column(Text)
    listed_at: Mapped[datetime]


class CalendarEvent(Base):
    __tablename__ = "calendar_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    provider_event_id: Mapped[str] = mapped_column(Text)
    ical_uid: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    all_day: Mapped[bool] = mapped_column(Boolean)
    start_at: Mapped[datetime | None]
    end_at: Mapped[datetime | None]
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    time_zone: Mapped[str | None] = mapped_column(Text)
    recurrence: Mapped[list[str]] = mapped_column(ARRAY(Text))
    recurring_event_id: Mapped[str | None] = mapped_column(Text)
    original_start_at: Mapped[datetime | None]
    original_start_date: Mapped[date | None] = mapped_column(Date)
    transparency: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str | None] = mapped_column(Text)
    etag: Mapped[str | None] = mapped_column(Text)
    provider_updated_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class IdentityObservation(Base):
    __tablename__ = "identity_observations"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    response_status: Mapped[str | None] = mapped_column(Text)
    is_self: Mapped[bool] = mapped_column(Boolean)
    observed_at: Mapped[datetime]
    # Email only (migration 0026): the exact header, and a shared or automated mailbox.
    header: Mapped[str | None] = mapped_column(Text, default=None)  # from|sender|reply_to|to|cc
    role_account: Mapped[bool] = mapped_column(Boolean, default=False)
    # GitHub only (migration 0051): the author's or assignee's login (REQ-4.8-01, -02).
    github_login: Mapped[str | None] = mapped_column(Text, default=None)


class DriveFile(Base):
    """A picked Google Drive file, beside its ``gdrive_file`` source (migration 0025)."""

    __tablename__ = "drive_files"

    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    file_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(Text)
    provider_version: Mapped[str | None] = mapped_column(Text)
    provider_checksum: Mapped[str | None] = mapped_column(Text)
    content_status: Mapped[str] = mapped_column(Text)  # pending | fetched | too_large | unsupported
    content_error: Mapped[str | None] = mapped_column(Text)
    trashed: Mapped[bool] = mapped_column(Boolean)
    authority_tag: Mapped[str] = mapped_column(Text)  # authoritative | normal
    authority_set_at: Mapped[datetime | None]
    picked_at: Mapped[datetime]
    last_fetched_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class GmailLabel(Base):
    """A label of a connected Google account's mailbox, and whether the user selected it
    (migration 0026). Only selected labels are ever asked for."""

    __tablename__ = "gmail_labels"

    account_id: Mapped[UUID] = mapped_column(primary_key=True)
    label_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(Text)
    label_type: Mapped[str] = mapped_column(Text)  # system | user
    selected: Mapped[bool] = mapped_column(Boolean)
    selected_at: Mapped[datetime | None]
    listed_at: Mapped[datetime]
    gone: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class GmailMailbox(Base):
    """Beside a ``gmail_mailbox`` source: the attachment toggle and the full-sync budget."""

    __tablename__ = "gmail_mailboxes"

    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    account_id: Mapped[UUID]
    attachments_enabled: Mapped[bool] = mapped_column(Boolean)
    attachments_set_at: Mapped[datetime | None]
    last_full_sync_at: Mapped[datetime | None]
    capped: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class GmailMessage(Base):
    """One Gmail message item: IDs, labels and the label-removal grace period."""

    __tablename__ = "gmail_messages"

    source_item_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    message_id: Mapped[str] = mapped_column(Text)
    thread_id: Mapped[str] = mapped_column(Text)
    header_message_id: Mapped[str | None] = mapped_column(Text)
    label_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    history_id: Mapped[int | None] = mapped_column(BigInteger)
    internal_at: Mapped[datetime | None]
    excluded_at: Mapped[datetime | None]
    delete_after: Mapped[datetime | None]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class GmailLabelChange(Base):
    __tablename__ = "gmail_label_history"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    label_id: Mapped[str] = mapped_column(Text)
    change: Mapped[str] = mapped_column(Text)  # added | removed
    observed_at: Mapped[datetime]


class GmailAttachment(Base):
    """An attachment fetched as its own item (attachments on), tied to its message."""

    __tablename__ = "gmail_attachments"

    source_item_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    message_item_id: Mapped[UUID]
    part_id: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)  # fetched | too_large | unsupported
    reason: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime]


class PushChannel(Base):
    """A watch the app opened at Google: a Calendar or Drive channel, or the Gmail watch
    (migration 0028, MVP2 11). The channel token is stored only as its SHA-256."""

    __tablename__ = "push_channels"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    account_id: Mapped[UUID]
    source_id: Mapped[UUID | None]  # None: the account's Drive change list
    provider: Mapped[str] = mapped_column(Text)  # google_calendar | google_drive | gmail
    channel_id: Mapped[str] = mapped_column(Text)
    resource_id: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(Text)
    address_hash: Mapped[str | None] = mapped_column(Text)
    label_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    state: Mapped[str] = mapped_column(Text)  # opening | active | stopping | stopped | failed
    expires_at: Mapped[datetime | None]
    renew_at: Mapped[datetime | None]
    renew_failures: Mapped[int] = mapped_column(Integer)
    last_error_code: Mapped[str | None] = mapped_column(Text)
    last_message_number: Mapped[int | None] = mapped_column(BigInteger)
    last_push_at: Mapped[datetime | None]
    replaced_by: Mapped[UUID | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


class PushDelivery(Base):
    """A webhook delivery already handled: a channel message number or a Pub/Sub message ID."""

    __tablename__ = "push_deliveries"

    channel_row_id: Mapped[UUID] = mapped_column(primary_key=True)
    delivery_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    received_at: Mapped[datetime]


class SyncSchedule(Base):
    __tablename__ = "sync_schedule"

    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    next_poll_at: Mapped[datetime]
    next_reconcile_at: Mapped[datetime]
    last_claimed_at: Mapped[datetime | None]


# --- Evidence-backed memory (migration 0009, MVP1 4) ---------------------------------------------


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    entity_type: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    name_key: Mapped[str] = mapped_column(Text)
    email_key: Mapped[str | None] = mapped_column(Text)
    is_self: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer)


# --- Identity resolution (migration 0029, MVP2 1) ------------------------------------------------


class EntityAlias(Base):
    """One occurrence of a name or address an entity is known by, with its provenance."""

    __tablename__ = "entity_aliases"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    entity_id: Mapped[UUID]
    alias_type: Mapped[str] = mapped_column(Text)  # name | email | handle | github_login | ...
    value_display: Mapped[str] = mapped_column(Text)
    value_normalized: Mapped[str] = mapped_column(Text)
    value_hash: Mapped[str] = mapped_column(Text)
    tokens: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    source_type: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text)  # observation | extraction | user | backfill
    source_item_id: Mapped[UUID | None]
    evidence_id: Mapped[UUID | None]
    role: Mapped[str | None] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_role_account: Mapped[bool] = mapped_column(Boolean, default=False)
    observed_at: Mapped[datetime]
    created_at: Mapped[datetime]


class IdentityCandidate(Base):
    """A scored pair of entities: the review queue when ``status`` is ``needs_review``."""

    __tablename__ = "identity_candidates"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    entity_id: Mapped[UUID]
    candidate_entity_id: Mapped[UUID]
    source_type: Mapped[str] = mapped_column(Text)
    source_item_id: Mapped[UUID | None]
    features: Mapped[dict[str, Any]]
    score: Mapped[float] = mapped_column(Float)
    band: Mapped[str] = mapped_column(Text)  # auto_merge | ask_user | keep_separate
    policy_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text, default=None)  # same | different | not_sure
    suppressed_until: Mapped[datetime | None] = mapped_column(default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    decided_by: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class IdentityDecision(Base):
    """Append-only (REQ-4.8-06)."""

    __tablename__ = "identity_decisions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    decision: Mapped[str] = mapped_column(Text)
    entity_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    candidate_id: Mapped[UUID | None]
    reverses_decision_id: Mapped[UUID | None]
    reason_code: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    policy_version: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class EntityRedirect(Base):
    __tablename__ = "entity_redirects"

    from_entity_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    to_entity_id: Mapped[UUID]
    decision_id: Mapped[UUID]
    created_at: Mapped[datetime]


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    document_version_id: Mapped[UUID]
    chunk_id: Mapped[UUID]
    span_start: Mapped[int] = mapped_column(Integer)
    span_end: Mapped[int] = mapped_column(Integer)
    doc_start: Mapped[int] = mapped_column(Integer)
    doc_end: Mapped[int] = mapped_column(Integer)
    excerpt_hash: Mapped[str] = mapped_column(Text)
    evidence_time: Mapped[datetime]
    observed_at: Mapped[datetime]
    source_authority: Mapped[str] = mapped_column(Text)
    source_reliability: Mapped[float] = mapped_column(Float)
    origin_fingerprint: Mapped[str] = mapped_column(Text)
    sensitivity: Mapped[str] = mapped_column(Text)
    data_class: Mapped[str] = mapped_column(Text)


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    document_version_id: Mapped[UUID]
    task: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(Text)
    adapter: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    model_revision: Mapped[str | None] = mapped_column(Text)
    prompt_id: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    config_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    batches: Mapped[int] = mapped_column(Integer, default=0)
    batches_failed: Mapped[int] = mapped_column(Integer, default=0)
    proposals_total: Mapped[int] = mapped_column(Integer, default=0)
    proposals_accepted: Mapped[int] = mapped_column(Integer, default=0)
    proposals_rejected: Mapped[int] = mapped_column(Integer, default=0)
    proposals_pending: Mapped[int] = mapped_column(Integer, default=0)
    repaired_calls: Mapped[int] = mapped_column(Integer, default=0)
    invalid_calls: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_code: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class ExtractionProposalRow(Base):
    __tablename__ = "extraction_proposals"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    extraction_run_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]]
    evidence_id: Mapped[UUID | None]
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(Text)
    needs_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    decided_by: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[UUID | None]
    fact_version_id: Mapped[UUID | None]
    commitment_id: Mapped[UUID | None]
    created_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]


class Fact(Base):
    __tablename__ = "facts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    subject_entity_id: Mapped[UUID]
    predicate: Mapped[str] = mapped_column(Text)
    qualifier_key: Mapped[str | None] = mapped_column(Text)
    claim_key: Mapped[str] = mapped_column(Text)
    group_status: Mapped[str] = mapped_column(Text)
    current_version_id: Mapped[UUID | None]
    pinned_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class FactVersion(Base):
    __tablename__ = "fact_versions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    fact_id: Mapped[UUID]
    value: Mapped[dict[str, Any] | None]
    value_display: Mapped[str | None] = mapped_column(Text)
    value_hash: Mapped[str] = mapped_column(Text)
    info_type: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime | None]
    valid_until: Mapped[datetime | None]
    evidence_time: Mapped[datetime]
    claim_status: Mapped[str] = mapped_column(Text)
    claim_stability: Mapped[str] = mapped_column(Text)
    verification: Mapped[str] = mapped_column(Text)
    retention_tier: Mapped[str] = mapped_column(Text)
    source_authority: Mapped[str] = mapped_column(Text)
    source_reliability: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    confidence_components: Mapped[dict[str, Any]]
    independent_support_count: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_version_id: Mapped[UUID | None]
    superseded_by_version_id: Mapped[UUID | None]
    selection_reason_code: Mapped[str] = mapped_column(Text)
    selection_reason_detail: Mapped[str | None] = mapped_column(Text)
    stale_after: Mapped[datetime | None]
    sensitivity: Mapped[str] = mapped_column(Text, default="normal")
    extraction_run_id: Mapped[UUID | None]
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]


class FactVersionEvidence(Base):
    __tablename__ = "fact_version_evidence"

    fact_version_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text)


# --- Relationships, conflict groups and corrections (migration 0030, MVP2 2) ----------------------


class Relationship(Base):
    """One version of a relationship; it belongs to its subject (REQ-4.8-07)."""

    __tablename__ = "relationships"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    relationship_key: Mapped[str] = mapped_column(Text)
    owner_entity_id: Mapped[UUID]
    subject_entity_id: Mapped[UUID]
    predicate: Mapped[str] = mapped_column(Text)
    qualifier_key: Mapped[str | None] = mapped_column(Text)
    object_entity_id: Mapped[UUID]
    rel_status: Mapped[str] = mapped_column(Text)  # current | former | possible
    valid_from: Mapped[datetime | None]
    valid_until: Mapped[datetime | None]
    version_no: Mapped[int] = mapped_column(Integer)
    supersedes_version_id: Mapped[UUID | None]
    superseded_by_version_id: Mapped[UUID | None]
    is_latest: Mapped[bool] = mapped_column(Boolean)
    fact_id: Mapped[UUID]
    fact_version_id: Mapped[UUID | None]
    source_authority: Mapped[str] = mapped_column(Text)
    selection_reason_code: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]


class RelationshipEvidence(Base):
    __tablename__ = "relationship_evidence"

    relationship_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text)


class ConflictGroup(Base):
    """An episode in which a fact had competing values, and how it was decided."""

    __tablename__ = "conflict_groups"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    fact_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)  # open | resolved
    needs_review: Mapped[bool] = mapped_column(Boolean)
    opened_reason: Mapped[str] = mapped_column(Text)
    version_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    selected_version_id: Mapped[UUID | None]
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_reason: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class FactCorrection(Base):
    """A user correction and the state it replaced, for undo within 10 minutes."""

    __tablename__ = "fact_corrections"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    fact_id: Mapped[UUID]
    correction_version_id: Mapped[UUID]
    previous_current_version_id: Mapped[UUID | None]
    previous_group_status: Mapped[str] = mapped_column(Text)
    previous_states: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    undo_until: Mapped[datetime]
    undone_at: Mapped[datetime | None] = mapped_column(default=None)


class ConflictResolution(Base):
    """The user's answer on a conflict card and the correction it became (migration 0033)."""

    __tablename__ = "conflict_resolutions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    group_id: Mapped[UUID]
    fact_id: Mapped[UUID]
    choice: Mapped[str] = mapped_column(Text)  # keep | choose | both_wrong
    chosen_version_id: Mapped[UUID | None]
    correction_version_id: Mapped[UUID]
    correction_id: Mapped[UUID]
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class Commitment(Base):
    __tablename__ = "commitments"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    description: Mapped[str] = mapped_column(Text)
    description_key: Mapped[str] = mapped_column(Text)
    owner_entity_id: Mapped[UUID | None]
    counterparty_entity_id: Mapped[UUID | None]
    due_at: Mapped[datetime | None]
    due_date: Mapped[date | None] = mapped_column(Date)
    due_precision: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    confirmation: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    owner_confidence: Mapped[float] = mapped_column(Float)
    extraction_run_id: Mapped[UUID | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    # MVP2 7 (migration 0033): the owner is never assigned silently (REQ-4.12-08).
    uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    responsibility: Mapped[str | None] = mapped_column(Text, default=None)
    owner_confirmed_at: Mapped[datetime | None] = mapped_column(default=None)
    due_confirmed_at: Mapped[datetime | None] = mapped_column(default=None)
    status_set_by: Mapped[str] = mapped_column(Text, default="extraction")
    status_changed_at: Mapped[datetime | None] = mapped_column(default=None)
    # Links and the evidence of its status (migration 0053, MVP3 M3-18).
    goal_id: Mapped[UUID | None] = mapped_column(default=None)
    project_entity_id: Mapped[UUID | None] = mapped_column(default=None)
    task_id: Mapped[UUID | None] = mapped_column(default=None)
    status_evidence: Mapped[str | None] = mapped_column(Text, default=None)
    status_evidence_ref: Mapped[UUID | None] = mapped_column(default=None)


class CommitmentEvidence(Base):
    __tablename__ = "commitment_evidence"

    commitment_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text, default="supports")  # supports | status_update


# --- Grounded chat (migration 0012, MVP1 6) ------------------------------------------------------


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    archived_at: Mapped[datetime | None]


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    session_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    condition: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    grounding: Mapped[str | None] = mapped_column(Text)
    reason_code: Mapped[str | None] = mapped_column(Text)
    trace: Mapped[dict[str, Any]]
    claims: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime]
    # Insertion order: a question and its answer share a timestamp (migration 0014).
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    run_id: Mapped[UUID | None] = mapped_column(default=None)  # the answer run (migration 0020)
    # A regenerated answer points at the answer it replaces (migration 0021).
    regenerated_from: Mapped[UUID | None] = mapped_column(default=None)


class MessageCitation(Base):
    __tablename__ = "message_citations"

    message_id: Mapped[UUID] = mapped_column(primary_key=True)
    claim_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    evidence_kind: Mapped[str] = mapped_column(Text, primary_key=True)
    evidence_ref: Mapped[UUID] = mapped_column(primary_key=True)
    source_item_id: Mapped[UUID | None]
    user_id: Mapped[UUID]


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    client_event_id: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[UUID]
    citation_ref: Mapped[UUID | None]
    feedback_type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]]
    handler_status: Mapped[str] = mapped_column(Text)
    response: Mapped[dict[str, Any]]
    created_at: Mapped[datetime]
    undoes: Mapped[UUID | None] = mapped_column(default=None)  # an undo's rating (0037)
    # Handling (0058): only these and ``handler_status``/``response`` may change, and only
    # along the moves ``autonoetic_contracts.feedback.FEEDBACK_STATUS_MOVES`` lists.
    reject_reason: Mapped[str | None] = mapped_column(Text, default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    round: Mapped[int] = mapped_column(Integer, default=1)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    handled_at: Mapped[datetime | None] = mapped_column(default=None)


# --- Suggestion v0 (migration 0015, MVP1 10) ------------------------------------------------------


class Suggestion(Base):
    __tablename__ = "suggestions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    auth_session_id: Mapped[UUID]
    rule: Mapped[str] = mapped_column(Text)
    topic_key: Mapped[str] = mapped_column(Text)
    state_hash: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    why_now: Mapped[str] = mapped_column(Text)
    action_label: Mapped[str | None] = mapped_column(Text)
    action_href: Mapped[str | None] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    components: Mapped[dict[str, Any]]
    requested: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(Text)
    status_reason: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime]
    snoozed_until: Mapped[datetime | None]
    delivered_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    run_id: Mapped[UUID | None] = mapped_column(default=None)  # migration 0020
    # Generator v1 (migration 0044): the candidate it was delivered from, and how.
    candidate_id: Mapped[UUID | None] = mapped_column(default=None)
    generator: Mapped[str] = mapped_column(Text, default="v0")
    delivery_band: Mapped[str | None] = mapped_column(Text, default=None)
    action_affordance: Mapped[str | None] = mapped_column(Text, default=None)
    as_question: Mapped[bool] = mapped_column(Boolean, default=False)
    # What became of it after it was shown, as the user reported it (migration 0058):
    # ``ignored`` or an action outcome (``acted``, ``completed``, ``not_completed``).
    engagement: Mapped[str | None] = mapped_column(Text, default=None)
    engagement_at: Mapped[datetime | None] = mapped_column(default=None)


class SuggestionEvidence(Base):
    __tablename__ = "suggestion_evidence"

    suggestion_id: Mapped[UUID] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    evidence_kind: Mapped[str] = mapped_column(Text)
    evidence_ref: Mapped[UUID]
    source_item_id: Mapped[UUID | None]
    label: Mapped[str] = mapped_column(Text)
    user_id: Mapped[UUID]


# --- Demo-data mode and internal roles (migration 0016, MVP1 11) ----------------------------------


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(Text, primary_key=True)
    granted_at: Mapped[datetime]
    granted_by: Mapped[str] = mapped_column(Text)


class DemoAccount(Base):
    __tablename__ = "demo_accounts"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    world_id: Mapped[str] = mapped_column(Text)
    loaded_at: Mapped[datetime]
    state_digest: Mapped[str] = mapped_column(Text)
    resets: Mapped[int] = mapped_column(Integer, default=0)


# --- Run records (migration 0020, MC3) ----------------------------------------------------------


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    workflow: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)
    condition: Mapped[str | None] = mapped_column(Text)
    config_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    termination_reason: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    model_calls: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    limits: Mapped[dict[str, Any]]
    latency_ms: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    # Answers only (migration 0024; PERF-02, PERF-03).
    retrieval_ms: Mapped[float | None] = mapped_column(Float, default=None)
    first_token_ms: Mapped[float | None] = mapped_column(Float, default=None)
    # Agent runs only (migration 0034; REQ-4.22-08 to -12). NULL for pipeline runs.
    role: Mapped[str | None] = mapped_column(Text, default=None)
    mode: Mapped[str | None] = mapped_column(Text, default=None)
    run_context: Mapped[dict[str, Any] | None] = mapped_column(default=None)
    limits_used: Mapped[dict[str, Any] | None] = mapped_column(default=None)


class AgentCheckpoint(Base):
    """One durable checkpoint per agent step (migration 0034; REQ-4.22-12). Append-only."""

    __tablename__ = "agent_checkpoints"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    run_id: Mapped[UUID]
    seq: Mapped[int] = mapped_column(Integer)
    node: Mapped[str] = mapped_column(Text)
    state: Mapped[dict[str, Any]]
    counters: Mapped[dict[str, Any]]
    interrupt: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class AgentToolCall(Base):
    """A tool call or delegation by an agent, allowed or refused (migration 0034). Append-only."""

    __tablename__ = "agent_tool_calls"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    run_id: Mapped[UUID]
    step: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(Text)
    tool: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    reason_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]


class DecisionTrace(Base):
    __tablename__ = "decision_traces"

    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    trace: Mapped[dict[str, Any]]
    created_at: Mapped[datetime]


class NeedPrediction(Base):
    """A need detected (migration 0023; REQ-4.15-17). v1's columns and its open record per
    topic: migration 0039 and ``suggestions/needs/store.py``."""

    __tablename__ = "need_predictions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    run_id: Mapped[UUID]
    need_type: Mapped[str] = mapped_column(Text)
    topic_key: Mapped[str] = mapped_column(Text)
    state_hash: Mapped[str] = mapped_column(Text)
    components: Mapped[dict[str, Any]]
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    due_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    detector: Mapped[str] = mapped_column(Text, default="v0")
    subject_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    need_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    valid_until: Mapped[datetime | None] = mapped_column(default=None)
    config_version: Mapped[str | None] = mapped_column(Text, default=None)
    closed_at: Mapped[datetime | None] = mapped_column(default=None)


class SuggestionCandidate(Base):
    """A need scored and gated (migration 0023)."""

    __tablename__ = "suggestion_candidates"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    run_id: Mapped[UUID]
    need_id: Mapped[UUID]
    score: Mapped[float] = mapped_column(Float)
    components: Mapped[dict[str, Any]]
    gate: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    # SuggestionCandidate v1 (migration 0044; suggestions/generator.py, ranker.py).
    generator: Mapped[str] = mapped_column(Text, default="v0")
    candidate_type: Mapped[str | None] = mapped_column(Text, default=None)
    fields: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    action_affordance: Mapped[str | None] = mapped_column(Text, default=None)
    # SQL NULL, not JSON null, for no target: the v1 check allows only that with affordance none.
    action_target: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), default=None
    )
    rank: Mapped[int | None] = mapped_column(Integer, default=None)
    runner_up_of: Mapped[UUID | None] = mapped_column(default=None)
    losing_factors: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    need_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    duplicate_risk: Mapped[float | None] = mapped_column(Float, default=None)
    action_safety_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    timing_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    package_status: Mapped[str | None] = mapped_column(Text, default=None)
    delivery_band: Mapped[str | None] = mapped_column(Text, default=None)
    component_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source_item_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)), default=list)
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    delivery_of: Mapped[UUID | None] = mapped_column(default=None)
    config_version: Mapped[str | None] = mapped_column(Text, default=None)
    redacted_at: Mapped[datetime | None] = mapped_column(default=None)


class TimingDecision(Base):
    """When and where a candidate is delivered, with the reason (migration 0023). v1's
    ``TimingDecision`` columns: migration 0041 and ``timing/store.py``."""

    __tablename__ = "timing_decisions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    run_id: Mapped[UUID]
    candidate_id: Mapped[UUID]
    decision: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    suggestion_id: Mapped[UUID | None]
    decided_at: Mapped[datetime]
    engine: Mapped[str] = mapped_column(Text, default="v0")
    scheduled_for: Mapped[datetime | None] = mapped_column(default=None)
    digest_id: Mapped[UUID | None] = mapped_column(default=None)
    suppress_reason: Mapped[str | None] = mapped_column(Text, default=None)
    latest_useful_at: Mapped[datetime | None] = mapped_column(default=None)
    timing_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    components: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    receptiveness_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    config_version: Mapped[str | None] = mapped_column(Text, default=None)
    reentry_key: Mapped[str | None] = mapped_column(Text, default=None)


class Notification(Base):
    """An insight-feed item (migration 0023; REQ-4.16-01)."""

    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    suggestion_id: Mapped[UUID | None]
    need_type: Mapped[str] = mapped_column(Text)
    topic_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text, default="in_app")
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    read_at: Mapped[datetime | None] = mapped_column(default=None)
    withdrawn_at: Mapped[datetime | None] = mapped_column(default=None)
    # MVP3 M3-13 (migration 0050): delivered as an interruption or a quiet feed item; the time
    # its ID was derived from; when its client first received it; archived after 14 days.
    interrupt: Mapped[bool] = mapped_column(default=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(default=None)
    delivered_at: Mapped[datetime | None] = mapped_column(default=None)
    archived_at: Mapped[datetime | None] = mapped_column(default=None)
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)


class ScheduledNotification(Base):
    """A durable scheduled delivery (migration 0050; REQ-4.16-04, -08; ``NotificationSchedule``)."""

    __tablename__ = "scheduled_notifications"

    notification_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    suggestion_id: Mapped[UUID]
    timing_decision_id: Mapped[UUID]
    channel: Mapped[str] = mapped_column(Text)
    scheduled_for: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(Text, default=None)
    failed_gate: Mapped[str | None] = mapped_column(Text, default=None)
    topic_key: Mapped[str] = mapped_column(Text)
    need_type: Mapped[str] = mapped_column(Text)
    state_hash: Mapped[str] = mapped_column(Text)
    interrupt: Mapped[bool]
    critical: Mapped[bool] = mapped_column(default=False)
    latest_useful_at: Mapped[datetime | None] = mapped_column(default=None)
    subject_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)), default=list)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    config_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    cancelled_at: Mapped[datetime | None] = mapped_column(default=None)


class DigestSettings(Base):
    """The email digest's switch and latest send (migration 0057; REQ-4.16-09)."""

    __tablename__ = "digest_settings"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled_at: Mapped[datetime | None] = mapped_column(default=None)
    last_digest_date: Mapped[date | None] = mapped_column(default=None)
    last_status: Mapped[str | None] = mapped_column(Text, default=None)
    last_sent_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class DeliveryReceipt(Base):
    __tablename__ = "delivery_receipts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    notification_id: Mapped[UUID]
    channel: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime]


class Snooze(Base):
    """Hold back an item, a topic or a need type until a time (migration 0023; REQ-4.16-05)."""

    __tablename__ = "snoozes"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    scope: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    until: Mapped[datetime]
    created_at: Mapped[datetime]
    cancelled_at: Mapped[datetime | None] = mapped_column(default=None)


# --- Meeting briefs (migration 0035, MVP2 8) -----------------------------------------------------


class MeetingBriefRow(Base):
    """A stored ``MeetingBrief`` v1: the run record; its sections are ``brief_items``."""

    __tablename__ = "meeting_briefs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    calendar_event_id: Mapped[UUID | None]
    project_entity_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(Text)  # generated | viewed | outdated
    generation_mode: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)  # user | background | change | regenerate
    event_start_at: Mapped[datetime | None]
    window_start: Mapped[datetime]
    generated_at: Mapped[datetime]
    viewed_at: Mapped[datetime | None] = mapped_column(default=None)
    outdated_at: Mapped[datetime | None] = mapped_column(default=None)
    outdated_reason: Mapped[str | None] = mapped_column(Text, default=None)
    replaced_by: Mapped[UUID | None] = mapped_column(default=None)
    deliver_at: Mapped[datetime | None] = mapped_column(default=None)
    agent_run_id: Mapped[UUID | None]
    config_version: Mapped[str] = mapped_column(Text)
    slot_status: Mapped[dict[str, Any]]
    missing_access: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    confidence: Mapped[dict[str, Any]]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class BriefItem(Base):
    __tablename__ = "brief_items"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    brief_id: Mapped[UUID]
    section: Mapped[str] = mapped_column(Text)
    ordinal: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]]
    entity_id: Mapped[UUID | None] = mapped_column(default=None)
    commitment_id: Mapped[UUID | None] = mapped_column(default=None)


class BriefItemEvidence(Base):
    __tablename__ = "brief_item_evidence"

    brief_item_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_kind: Mapped[str] = mapped_column(Text, primary_key=True)
    evidence_ref: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    brief_id: Mapped[UUID]
    source_item_id: Mapped[UUID | None]
    history: Mapped[bool] = mapped_column(Boolean, default=False)


class BriefFeedback(Base):
    """Section usefulness, citation relevance, convincing, something missing. Append-only."""

    __tablename__ = "brief_feedback"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    brief_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    section: Mapped[str | None] = mapped_column(Text, default=None)
    rating: Mapped[int | None] = mapped_column(Integer, default=None)
    evidence_ref: Mapped[UUID | None] = mapped_column(default=None)
    relevant: Mapped[bool | None] = mapped_column(Boolean, default=None)
    convincing: Mapped[bool | None] = mapped_column(Boolean, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime]


# --- Scheduled jobs (migration 0038, MVP3 M3-01) ------------------------------------------------


class ScheduledJob(Base):
    """One user's durable schedule of one job kind (``job_key`` '' or a source ID)."""

    __tablename__ = "scheduled_jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    job_kind: Mapped[str] = mapped_column(Text)
    job_key: Mapped[str] = mapped_column(Text, default="")
    source_id: Mapped[UUID | None] = mapped_column(default=None)
    recurrence: Mapped[str] = mapped_column(Text)  # daily | weekly | interval
    local_time: Mapped[time | None] = mapped_column(Time, default=None)
    weekday: Mapped[int | None] = mapped_column(SmallInteger, default=None)  # ISO, 1 = Monday
    interval_s: Mapped[int | None] = mapped_column(Integer, default=None)
    time_zone: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean)
    next_run_at: Mapped[datetime | None]
    last_scheduled_for: Mapped[datetime | None] = mapped_column(default=None)
    last_claimed_at: Mapped[datetime | None] = mapped_column(default=None)
    config_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class ScheduledJobRun(Base):
    """One run of a scheduled job; the ID is derived from the job, trigger and time."""

    __tablename__ = "scheduled_job_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    job_id: Mapped[UUID]
    job_kind: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)  # schedule | manual
    scheduled_for: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    dispatched_at: Mapped[datetime | None] = mapped_column(default=None)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    lease_until: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    outcome: Mapped[str | None] = mapped_column(Text, default=None)
    config_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]


class SchedulerHeartbeat(Base):
    """One running scheduler process; no user data (sync role only)."""

    __tablename__ = "scheduler_heartbeats"

    instance: Mapped[str] = mapped_column(Text, primary_key=True)
    started_at: Mapped[datetime]
    beat_at: Mapped[datetime]
    version: Mapped[str] = mapped_column(Text)
    config_version: Mapped[str] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)


# --- Goals, milestones, checkpoints and onboarding (migration 0040, MVP3 M3-05) -------------------


class GoalRow(Base):
    """A user's goal (REQ-4.13-01, -02); the API returns it as the ``Goal`` contract."""

    __tablename__ = "goals"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    goal_type: Mapped[str] = mapped_column(Text, default="one_off")
    status: Mapped[str] = mapped_column(Text)
    target_date: Mapped[date | None] = mapped_column(Date, default=None)
    completion_condition: Mapped[str | None] = mapped_column(Text, default=None)
    completion_condition_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    project_entity_id: Mapped[UUID | None] = mapped_column(default=None)
    priority: Mapped[str] = mapped_column(Text, default="normal")
    origin: Mapped[str] = mapped_column(Text)  # user | onboarding | extraction_confirmed
    user_stated: Mapped[bool] = mapped_column(Boolean)
    proposal_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class GoalEvidence(Base):
    __tablename__ = "goal_evidence"

    goal_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]


class GoalEvent(Base):
    """One entry of a goal's append-only history."""

    __tablename__ = "goal_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    user_id: Mapped[UUID]
    goal_id: Mapped[UUID]
    milestone_id: Mapped[UUID | None] = mapped_column(default=None)
    event: Mapped[str] = mapped_column(Text)
    before: Mapped[dict[str, Any] | None] = mapped_column(default=None)
    after: Mapped[dict[str, Any] | None] = mapped_column(default=None)
    actor: Mapped[str] = mapped_column(Text)  # user | agent | provider_verified | system
    evidence_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime]


class MilestoneRow(Base):
    """A step of a goal (REQ-4.13-03); the ``GoalMilestone`` contract."""

    __tablename__ = "milestones"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    goal_id: Mapped[UUID]
    order_index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(default=None)
    due_date: Mapped[date | None] = mapped_column(Date, default=None)
    due_precision: Mapped[str] = mapped_column(Text, default="none")
    estimate_hours: Mapped[float | None] = mapped_column(Float, default=None)
    completion_condition: Mapped[str | None] = mapped_column(Text, default=None)
    depends_on: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    status: Mapped[str] = mapped_column(Text)
    status_actor: Mapped[str | None] = mapped_column(Text, default=None)
    status_changed_at: Mapped[datetime]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class CheckpointRow(Base):
    """A progress question and its answer (REQ-4.13-12); the ``Checkpoint`` contract."""

    __tablename__ = "checkpoints"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    goal_id: Mapped[UUID]
    milestone_id: Mapped[UUID | None] = mapped_column(default=None)
    session_id: Mapped[UUID | None] = mapped_column(default=None)
    trigger: Mapped[str] = mapped_column(Text)  # session_end | milestone_due
    due_key: Mapped[str | None] = mapped_column(Text, default=None)
    planned_for: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text, default="pending")
    report: Mapped[str | None] = mapped_column(Text, default=None)
    report_source: Mapped[str | None] = mapped_column(Text, default=None)
    reported_at: Mapped[datetime | None] = mapped_column(default=None)
    evidence_id: Mapped[UUID | None] = mapped_column(default=None)
    source_item_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class OnboardingInterview(Base):
    """Whether the interview was answered or skipped (REQ-4.13-04), without its answers."""

    __tablename__ = "onboarding_interviews"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(Text)  # completed | skipped
    questions: Mapped[str] = mapped_column(Text)  # the question set's version
    answered: Mapped[list[str]] = mapped_column(ARRAY(Text))
    skipped: Mapped[list[str]] = mapped_column(ARRAY(Text))
    first_taken_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


# --- Activity events, behaviour features and observations (migration 0042, MVP3 M3-07) ---------


class ActivityEventRow(Base):
    """One normalized activity, without content text (REQ-4.14-01); the ``ActivityEvent``
    contract. ``evidence_id`` is the record it came from (a calendar event, a document version,
    an app session or a task)."""

    __tablename__ = "activity_events"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_type: Mapped[str] = mapped_column(Text)
    source_id: Mapped[UUID | None] = mapped_column(default=None)
    source_item_id: Mapped[UUID | None] = mapped_column(default=None)
    event_type: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime]
    occurred_until: Mapped[datetime | None] = mapped_column(default=None)
    observed_at: Mapped[datetime]
    user_tz: Mapped[str] = mapped_column(Text)
    duration_s: Mapped[int | None] = mapped_column(Integer, default=None)
    duration_kind: Mapped[str] = mapped_column(Text, default="none")
    project_entity_id: Mapped[UUID | None] = mapped_column(default=None)
    goal_id: Mapped[UUID | None] = mapped_column(default=None)
    task_id: Mapped[UUID | None] = mapped_column(default=None)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    privacy_level: Mapped[str] = mapped_column(Text, default="metadata_only")
    evidence_id: Mapped[UUID]
    dedup_key: Mapped[str] = mapped_column(Text)
    config_version: Mapped[str] = mapped_column(Text)
    retention_expires_at: Mapped[datetime]
    created_at: Mapped[datetime]


class BehaviourFeatureRow(Base):
    """A current windowed feature (REQ-4.14-02); the ``BehaviourFeature`` contract."""

    __tablename__ = "behaviour_features"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    feature_key: Mapped[str] = mapped_column(Text)
    subject_kind: Mapped[str | None] = mapped_column(Text, default=None)  # goal | project
    subject_goal_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_project_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_key: Mapped[str] = mapped_column(Text, default="user")
    window_start: Mapped[datetime]
    window_end: Mapped[datetime]
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    support_count: Mapped[int] = mapped_column(Integer)
    duration_kind: Mapped[str | None] = mapped_column(Text, default=None)
    source_event_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    computed_at: Mapped[datetime]
    config_version: Mapped[str] = mapped_column(Text)
    retention_expires_at: Mapped[datetime]


class FeatureSupport(Base):
    """An activity event behind a feature, with the item it came from (for E12)."""

    __tablename__ = "feature_support"

    feature_id: Mapped[UUID] = mapped_column(primary_key=True)
    activity_event_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_item_id: Mapped[UUID | None] = mapped_column(default=None)


class BehaviourObservationRow(Base):
    """A neutral, time-bounded description of a pattern (REQ-4.14-03 to -06); the
    ``Observation`` contract."""

    __tablename__ = "behaviour_observations"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    observation_type: Mapped[str] = mapped_column(Text)
    variant: Mapped[str] = mapped_column(Text, default="")
    subject_kind: Mapped[str | None] = mapped_column(Text, default=None)
    subject_goal_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_project_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_key: Mapped[str] = mapped_column(Text, default="user")
    statement_template_id: Mapped[str] = mapped_column(Text)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB)
    display_text: Mapped[str] = mapped_column(Text)
    support_count: Mapped[int] = mapped_column(Integer)
    distinct_periods: Mapped[int] = mapped_column(Integer)
    periods_in_window: Mapped[int] = mapped_column(Integer)
    window_start: Mapped[datetime]
    window_end: Mapped[datetime]
    feature_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    confidence: Mapped[float] = mapped_column(Float)
    support_score: Mapped[float] = mapped_column(Float)
    consistency_score: Mapped[float] = mapped_column(Float)
    recency_score: Mapped[float] = mapped_column(Float)
    first_observed_at: Mapped[datetime]
    last_reinforced_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(Text, default="candidate")
    reactivation_blocked_until: Mapped[datetime | None] = mapped_column(default=None)
    retention_tier: Mapped[str] = mapped_column(Text, default="durable")
    claim_stability: Mapped[str] = mapped_column(Text, default="behavioural")
    verification: Mapped[str] = mapped_column(Text, default="unverified")
    supersedes_observation_id: Mapped[UUID | None] = mapped_column(default=None)
    config_version: Mapped[str] = mapped_column(Text)
    retention_expires_at: Mapped[datetime]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class BehaviourSuppression(Base):
    """The user suppressed an observation (kept, not used) or deleted it (not derived again),
    until they lift the rule (REQ-4.14-07)."""

    __tablename__ = "behaviour_suppressions"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    mode: Mapped[str] = mapped_column(Text)  # suppress | delete
    observation_type: Mapped[str] = mapped_column(Text)
    variant: Mapped[str] = mapped_column(Text, default="")
    subject_kind: Mapped[str | None] = mapped_column(Text, default=None)
    subject_goal_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_project_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_key: Mapped[str] = mapped_column(Text, default="user")
    observation_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime]


class BehaviourPreference(Base):
    """What the user said when correcting an observation; it takes precedence (REQ-4.14-07)."""

    __tablename__ = "behaviour_preferences"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    observation_type: Mapped[str] = mapped_column(Text)
    subject_kind: Mapped[str | None] = mapped_column(Text, default=None)
    subject_goal_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_project_id: Mapped[UUID | None] = mapped_column(default=None)
    subject_key: Mapped[str] = mapped_column(Text, default="user")
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    observation_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class TaskListCandidate(Base):
    """A task list Google listed for the account (MVP3 M3-02); only a selected list syncs."""

    __tablename__ = "task_list_candidates"

    connected_account_id: Mapped[UUID] = mapped_column(primary_key=True)
    provider_container_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(Text)
    provider_updated_at: Mapped[datetime | None] = mapped_column(default=None)
    listed_at: Mapped[datetime]
    gone: Mapped[bool] = mapped_column(Boolean, default=False)


class TaskRow(Base):
    """A canonical task (REQ-4.6-01 to -03); the API returns it as the ``Task`` contract."""

    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID | None] = mapped_column(default=None)
    source_item_id: Mapped[UUID | None] = mapped_column(default=None)
    provider_task_id: Mapped[str | None] = mapped_column(Text, default=None)
    provider_parent_id: Mapped[str | None] = mapped_column(Text, default=None)
    title: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    status: Mapped[str] = mapped_column(Text)  # open | done | cancelled
    due_at: Mapped[datetime | None] = mapped_column(default=None)
    due_date: Mapped[date | None] = mapped_column(Date, default=None)
    due_precision: Mapped[str] = mapped_column(Text, default="none")
    completed_at: Mapped[datetime | None] = mapped_column(default=None)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[str | None] = mapped_column(Text, default=None)
    goal_id: Mapped[UUID | None] = mapped_column(default=None)
    milestone_id: Mapped[UUID | None] = mapped_column(default=None)
    etag: Mapped[str | None] = mapped_column(Text, default=None)
    provider_updated_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class TaskVersionRow(Base):
    """One version of a task: a completion, reopening, cancellation, due or other change."""

    __tablename__ = "task_versions"

    task_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[UUID]
    change: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(default=None)
    due_date: Mapped[date | None] = mapped_column(Date, default=None)
    due_precision: Mapped[str] = mapped_column(Text, default="none")
    completed_at: Mapped[datetime | None] = mapped_column(default=None)
    etag: Mapped[str | None] = mapped_column(Text, default=None)
    observed_at: Mapped[datetime]


class ContactRow(Base):
    """A Google contact's names, addresses and organization names, and nothing else
    (migration 0045; REQ-4.6-04). Its names and addresses are identity alias evidence."""

    __tablename__ = "contacts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    resource_name: Mapped[str] = mapped_column(Text)
    names: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    emails: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    organizations: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    etag: Mapped[str | None] = mapped_column(Text, default=None)
    provider_updated_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class PlanProposalRow(Base):
    """A plan the Planning Agent proposed (migration 0047; REQ-4.13-17): ``proposal`` is the
    ``PlanProposal`` v1 as proposed, runner-up included; decisions live in ``plan_sessions``."""

    __tablename__ = "plan_proposals"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    agent_run_id: Mapped[UUID]
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="proposed")
    mode: Mapped[str] = mapped_column(Text)
    horizon_start: Mapped[datetime]
    horizon_end: Mapped[datetime]
    goal_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    proposal: Mapped[dict[str, Any]] = mapped_column(JSONB)
    evidence_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)), default=list)
    busy_basis: Mapped[list[list[str]]] = mapped_column(JSONB, default=list)
    config_version: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime]
    superseded_by: Mapped[UUID | None] = mapped_column(default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class PlanSessionRow(Base):
    """One session of a proposed plan (migration 0047; REQ-4.13-11): only accepted or edited
    sessions are ``scheduled``."""

    __tablename__ = "plan_sessions"

    plan_id: Mapped[UUID] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    goal_id: Mapped[UUID]
    milestone_id: Mapped[UUID | None] = mapped_column(default=None)
    proposed_start: Mapped[datetime]
    proposed_end: Mapped[datetime]
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    evidence_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    observation_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)), default=list)
    status: Mapped[str] = mapped_column(Text, default="proposed")
    decision: Mapped[str | None] = mapped_column(Text, default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    calendar_draft_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class PlanTriggerRow(Base):
    """An event trigger waiting for the planning job (migration 0047; REQ-4.13-05)."""

    __tablename__ = "plan_triggers"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    trigger: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[UUID | None] = mapped_column(default=None)
    dedup_key: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None] = mapped_column(default=None)
    plan_id: Mapped[UUID | None] = mapped_column(default=None)


# --- GitHub App read (migration 0051, MVP3 M3-04) ----------------------------------------------


class GitHubInstallation(Base):
    """A GitHub App installation the user connected; no token is ever stored (REQ-4.6-05)."""

    __tablename__ = "github_installations"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    account_id: Mapped[UUID]
    installation_id: Mapped[int] = mapped_column(BigInteger)
    account_login: Mapped[str] = mapped_column(Text)
    account_type: Mapped[str] = mapped_column(Text)
    repository_selection: Mapped[str] = mapped_column(Text)
    permissions: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class GitHubRepoCandidate(Base):
    """A repository the installation covers, as last listed."""

    __tablename__ = "github_repo_candidates"

    installation_row_id: Mapped[UUID] = mapped_column(primary_key=True)
    repository_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[UUID]
    full_name: Mapped[str] = mapped_column(Text)
    private: Mapped[bool] = mapped_column(Boolean, default=True)
    in_installation: Mapped[bool] = mapped_column(Boolean, default=True)
    listed_at: Mapped[datetime]


class GitHubItemRow(Base):
    """An issue, pull request, commit or release: titles, bodies, states, commit messages and
    times only, never a diff or code (migration 0051; REQ-4.6-05)."""

    __tablename__ = "github_items"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    source_id: Mapped[UUID]
    source_item_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    item_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text, default=None)
    body: Mapped[str | None] = mapped_column(Text, default=None)
    message: Mapped[str | None] = mapped_column(Text, default=None)
    state: Mapped[str] = mapped_column(Text)
    state_reason: Mapped[str | None] = mapped_column(Text, default=None)
    draft: Mapped[bool] = mapped_column(Boolean, default=False)
    prerelease: Mapped[bool] = mapped_column(Boolean, default=False)
    author_login: Mapped[str | None] = mapped_column(Text, default=None)
    assignee_logins: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    provider_created_at: Mapped[datetime | None] = mapped_column(default=None)
    provider_updated_at: Mapped[datetime | None] = mapped_column(default=None)
    closed_at: Mapped[datetime | None] = mapped_column(default=None)
    merged_at: Mapped[datetime | None] = mapped_column(default=None)
    committed_at: Mapped[datetime | None] = mapped_column(default=None)
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    html_url: Mapped[str | None] = mapped_column(Text, default=None)
    content_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class GitHubDelivery(Base):
    """A webhook delivery already handled (``X-GitHub-Delivery``), per installation."""

    __tablename__ = "github_deliveries"

    installation_row_id: Mapped[UUID] = mapped_column(primary_key=True)
    delivery_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID]
    event: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime]


# --- Daily briefing (migration 0053, MVP3 M3-18) ------------------------------------------------


class DailyBriefingRow(Base):
    __tablename__ = "daily_briefings"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    local_date: Mapped[date] = mapped_column(Date)
    time_zone: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)  # scheduled | on_demand
    scope: Mapped[str] = mapped_column(Text)  # full | goals_only
    disclosure: Mapped[str | None] = mapped_column(Text, default=None)
    sections: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source_item_ids: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)), default=list)
    notification_id: Mapped[UUID | None] = mapped_column(default=None)
    config_version: Mapped[str] = mapped_column(Text)
    generated_at: Mapped[datetime]
