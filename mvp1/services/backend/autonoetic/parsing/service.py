"""Parse one document version into chunks (consumer of ``source_item.changed``).

* Idempotent: a version that is no longer ``queued`` or ``parsing`` is skipped, and chunk IDs
  and ``unique(document_version_id, ordinal)`` prevent duplicates on redelivery.
* ``parsed`` when chunks exist, ``partial`` when some PDF pages had no text layer, ``parsed``
  with ``error_code = no_text`` for a document without text, and ``failed`` (``parse_error``)
  when the parser cannot read the content. Parsing never makes a version ``searchable``: the
  projector does, once every chunk is embedded with the active model (REQ-4.3-12,
  ``projection/chunks.py``).
* Writes ``chunks.created`` (for the Chroma projector) and ``document_version.parsed`` in the
  same transaction as the chunks.
* An email (an ``.eml`` upload or a stored Gmail message) also gets its identity observations
  from its headers, in the same transaction, by the same code for both inputs (A17). Its
  chunks are ``provenance = email`` and each is checked by the injection detector
  (``safety/injection.py``); a flagged chunk records the rule (SAFE-07). So is a GitHub
  issue's, pull request's, commit's or release's text (``provenance = repository``, MVP3
  M3-04): anyone who can open an issue writes it.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Artifact, ChunkRow, DocumentVersion, SourceItem
from autonoetic.db.outbox import add_event
from autonoetic.email import NormalizedEmail, to_parsed_document
from autonoetic.email.observations import replace_observations
from autonoetic.ingestion.inspect import (
    CSV_MIME,
    DOCX_MIME,
    EML_MIME,
    GMAIL_MIME,
    PDF_MIME,
    TXT_MIME,
    FileKind,
)
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.parsing.chunker import Chunk, chunk_document
from autonoetic.parsing.parsers import EMAIL_KINDS, ParseError, parse, read_email
from autonoetic.safety.injection import scan

# Text anyone outside the user can write: scanned for injection and wrapped as untrusted.
UNTRUSTED_PROVENANCE = frozenset({"email", "repository"})

KIND_BY_MIME = {
    PDF_MIME: FileKind.PDF,
    DOCX_MIME: FileKind.DOCX,
    TXT_MIME: FileKind.TXT,
    EML_MIME: FileKind.EML,
    CSV_MIME: FileKind.CSV,
    GMAIL_MIME: FileKind.GMAIL,
}


@dataclass(frozen=True)
class ParseOutcome:
    status: str  # parsed | partial | failed | skipped
    chunk_count: int
    error_code: str | None = None


def _event(
    event_type: EventType,
    user_id: UUID,
    version_id: UUID,
    now: datetime,
    payload: dict[str, object],
) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=user_id,
        aggregate_type="document_version",
        aggregate_id=version_id,
        aggregate_version=1,
        occurred_at=now,
        payload=payload,  # type: ignore[arg-type]
    )


def record_parse_result(
    session: Session,
    version: DocumentVersion,
    *,
    status: str,
    chunks: list[Chunk],
    error_code: str | None,
    page_count: int | None,
    now: datetime,
    provenance: str = "document",
    announce_parsed: bool = True,
) -> None:
    """Store the chunks and the outcome. ``announce_parsed`` off (a Google task's text, MVP3
    M3-02) leaves out ``document_version.parsed``, so the version is searchable and citable but
    not sent to extraction: a task is already a structured record."""
    for chunk in chunks:
        finding = scan(chunk.text) if provenance in UNTRUSTED_PROVENANCE else None
        session.add(
            ChunkRow(
                id=chunk.id,
                user_id=version.user_id,
                document_version_id=version.id,
                ordinal=chunk.ordinal,
                text=chunk.text,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                page=chunk.page,
                heading_path=list(chunk.heading_path),
                token_count=chunk.token_count,
                text_hash=chunk.text_hash,
                language=chunk.language,
                provenance=provenance,
                injection_rule=finding.rule if finding is not None else None,
            )
        )
    version.parse_status = status
    version.error_code = error_code
    version.searchable = False  # set by the projector once every chunk is embedded
    if page_count is not None:
        version.page_count = page_count
    if chunks:
        version.language = Counter(c.language for c in chunks).most_common(1)[0][0]
    version.updated_at = now
    session.flush()
    if chunks:
        add_event(
            session,
            _event(
                EventType.CHUNKS_CREATED,
                version.user_id,
                version.id,
                now,
                {"document_version_id": str(version.id), "chunk_count": len(chunks)},
            ),
            created_at=now,
        )
    if not announce_parsed:
        return
    add_event(
        session,
        _event(
            EventType.DOCUMENT_VERSION_PARSED,
            version.user_id,
            version.id,
            now,
            {
                "document_version_id": str(version.id),
                "parse_status": status,
                "chunk_count": len(chunks),
            },
        ),
        created_at=now,
    )


def parse_document_version(
    engine: Engine, store: ObjectStore, *, user_id: UUID, document_version_id: UUID, now: datetime
) -> ParseOutcome:
    with tenant_transaction(engine, user_id) as session:
        version = session.get(DocumentVersion, document_version_id, with_for_update=True)
        if version is None or version.parse_status not in ("queued", "parsing"):
            return ParseOutcome("skipped", 0)
        item = session.get(SourceItem, version.source_item_id)
        if item is None or item.status != "active":
            return ParseOutcome("skipped", 0)  # deleted (or excluded) while queued
        artifact = session.get(Artifact, version.artifact_id) if version.artifact_id else None
        if artifact is None:
            record_parse_result(
                session,
                version,
                status="failed",
                chunks=[],
                error_code="missing_artifact",
                page_count=None,
                now=now,
            )
            return ParseOutcome("failed", 0, "missing_artifact")
        version.parse_status, version.updated_at = "parsing", now
        object_key, mime = artifact.object_key, artifact.mime

    kind = KIND_BY_MIME.get(mime)
    message: NormalizedEmail | None = None
    try:
        if kind is None:
            raise ParseError(f"unsupported MIME type {mime}")
        data = store.get(object_key)
        if kind in EMAIL_KINDS:
            message = read_email(kind, data)
            parsed = to_parsed_document(message)
        else:
            parsed = parse(kind, data)
        chunks = chunk_document(parsed, document_version_id)
        error: str | None = None if chunks else "no_text"
        status = "partial" if parsed.partial and chunks else "parsed"
        page_count = parsed.page_count
    except (ParseError, OSError):
        chunks, error, status, page_count = [], "parse_error", "failed", None
        message = None

    with tenant_transaction(engine, user_id) as session:
        version = session.get(DocumentVersion, document_version_id, with_for_update=True)
        if version is None or version.parse_status != "parsing":
            return ParseOutcome("skipped", 0)  # a concurrent delivery finished first
        record_parse_result(
            session,
            version,
            status=status,
            chunks=chunks,
            error_code=error,
            page_count=page_count,
            now=now,
            provenance="email" if kind in EMAIL_KINDS else "document",
        )
        if message is not None:
            replace_observations(
                session,
                user_id=user_id,
                item_id=version.source_item_id,
                message=message,
                now=now,
            )
    return ParseOutcome(status, len(chunks), error)
