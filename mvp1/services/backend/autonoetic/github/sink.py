"""Canonical sink for GitHub items (the ``Sink`` the sync runner calls per item; MVP3 M3-04).

Inside the run's tenant transaction, one issue, pull request, commit or release becomes:

* a ``source_items`` row (kind ``issue``, ``pull_request``, ``commit`` or ``release``),
  idempotent on ``kind:key`` and the hash of the kept fields;
* a ``github_items`` row with exactly the kept fields (``github.normalize``): titles, bodies,
  states, commit messages and times, the authors' and assignees' logins. Never a diff or code;
* the item's identity observations, replaced: the author (login; for a commit also the git
  author's name and address) and the assignees (logins). Identity resolution runs on them at
  once (``identity.resolver.intake_item``, REQ-4.8-01, -02): a login is alias evidence of its
  own, and the same login always resolves to the same person;
* when its text changed, a new ``document_versions`` row with its chunks, ``provenance =
  repository``: searchable and citable, checked by the injection detector and quoted as
  untrusted, like email (SAFE-07). Repository text is not sent to extraction: an issue is
  already a structured record, and nothing is inferred from it about anyone's work;
* ``source_item.changed`` / ``source_item.deleted`` outbox events (IDs only).

Nothing here records behaviour activity: GitHub is not an approved behaviour source
(``config/behaviour/behaviour-v1.yaml``), so no productivity, effort or failure is inferred
from a repository's activity or its silence (REQ-4.6-07, TC-4.6-03).

A record GitHub no longer returns in a full listing leaves use: its item becomes
``deleted_at_provider`` and its identity evidence is retracted; the rows stay until the user
deletes the item or disconnects with deletion (the deletion cascade).
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DocumentVersion,
    EntityAlias,
    GitHubItemRow,
    IdentityObservation,
    SourceItem,
)
from autonoetic.db.outbox import add_event
from autonoetic.email.observations import self_addresses
from autonoetic.github.normalize import RepoFormatError, RepoItem, from_structured
from autonoetic.identity.resolver import intake_item
from autonoetic.memory.cleanup import remove_orphan_entities
from autonoetic.parsing.chunker import chunk_document
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument
from autonoetic.parsing.service import record_parse_result

PROVENANCE = "repository"
KIND_LABEL = {
    "issue": "Issue",
    "pull_request": "Pull request",
    "commit": "Commit",
    "release": "Release",
}
STATE_TEXT = {
    "open": "open",
    "closed": "closed",
    "merged": "merged",
    "committed": "committed",
    "published": "published",
}


def item_title(item: RepoItem) -> str:
    """The ``source_items`` title: ``#12 Fix the login page``, a commit's first line, a tag."""
    if item.kind in ("issue", "pull_request"):
        text = f"#{item.key} {item.title or ''}".strip()
    elif item.kind == "commit":
        first = (item.message or "").splitlines()[0] if item.message else ""
        text = first or f"Commit {item.key[:7]}"
    else:
        text = item.title or item.key
    return text[:255]


@dataclass
class GitHubSink:
    user_id: UUID
    source_id: UUID
    repository: str  # owner/repo
    data_class: str
    sensitivity: str
    now: datetime
    seen: set[str] = field(default_factory=set)
    unreadable: list[str] = field(default_factory=list)

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        self.seen.add(item.provider_item_id)
        row = session.scalar(
            select(SourceItem).where(
                SourceItem.source_id == self.source_id,
                SourceItem.provider_item_id == item.provider_item_id,
            )
        )
        if item.deleted:
            return remove(session, row, self.now) if row is not None else False
        try:
            fields = from_structured(dict(item.structured or {}))
        except RepoFormatError:
            self.unreadable.append(item.provider_item_id)
            return False
        if (
            row is not None
            and row.status == "active"
            and row.provider_version == item.provider_version
        ):
            return False  # redelivery (the cursor's overlap) or unchanged
        row = self._upsert_item(session, row, item, fields)
        record = self._upsert_record(session, row, fields)
        self._observe(session, row, fields)
        self._describe(session, row, record, fields)
        emit_item_event(session, EventType.SOURCE_ITEM_CHANGED, row, self.now)
        return True

    def _upsert_item(
        self, session: Session, row: SourceItem | None, item: SourceItemEnvelope, fields: RepoItem
    ) -> SourceItem:
        title = item_title(fields)
        if row is None:
            row = SourceItem(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                provider_item_id=item.provider_item_id,
                item_kind=item.item_kind.value,
                title=title,
                provider_version=item.provider_version,
                provider_modified_at=item.provider_modified_at,
                first_seen_at=self.now,
                last_seen_at=self.now,
                status="active",
                privacy_level=item.privacy_level.value,
                sensitivity=self.sensitivity,
                origin_fingerprint=item.origin_fingerprint,
                data_class=self.data_class,
                row_version=1,
            )
            session.add(row)
            session.flush()
            return row
        row.title = title
        row.provider_version = item.provider_version
        row.provider_modified_at = item.provider_modified_at
        row.last_seen_at = self.now
        row.status = "active"  # reopened, restored, or simply changed
        row.row_version += 1
        return row

    def _upsert_record(self, session: Session, item: SourceItem, fields: RepoItem) -> GitHubItemRow:
        values = record_values(fields)
        record = session.scalar(
            select(GitHubItemRow).where(GitHubItemRow.source_item_id == item.id)
        )
        if record is None:
            record = GitHubItemRow(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                source_item_id=item.id,
                created_at=self.now,
                updated_at=self.now,
                row_version=1,
                **values,
            )
            session.add(record)
            session.flush()
            return record
        for key, value in values.items():
            setattr(record, key, value)
        record.updated_at = max(self.now, record.created_at)
        record.row_version += 1
        return record

    def _observe(self, session: Session, item: SourceItem, fields: RepoItem) -> None:
        """The item's identity observations become exactly its people; then resolution."""
        session.execute(
            delete(IdentityObservation).where(IdentityObservation.source_item_id == item.id)
        )
        mine = self_addresses(session, self.user_id)
        observed = fields.modified_at or self.now
        people: list[tuple[str, str | None, str | None, str | None]] = []
        if fields.author_login or fields.author_name or fields.author_email:
            people.append(("author", fields.author_login, fields.author_name, fields.author_email))
        people += [
            ("assignee", login, None, None)
            for login in fields.assignee_logins
            if login != fields.author_login
        ]
        for role, login, name, email in people:
            address = email.lower() if email else None
            session.add(
                IdentityObservation(
                    id=uuid7(self.now),
                    user_id=self.user_id,
                    source_item_id=item.id,
                    role=role,
                    email=address,
                    display_name=name,
                    response_status=None,
                    is_self=bool(address) and address in mine,
                    observed_at=observed,
                    github_login=login,
                )
            )
        session.flush()
        intake_item(session, self.user_id, item.id, self.now)

    def _describe(
        self, session: Session, item: SourceItem, record: GitHubItemRow, fields: RepoItem
    ) -> None:
        """Version the item's text; chunk it under its title, with its state and times."""
        heading = f"{KIND_LABEL[fields.kind]} {item.title} ({self.repository})"
        text_parts = [fields.body or "", fields.message or ""]
        paragraphs = [p for part in text_parts for p in part.split("\n\n") if p.strip()]
        status = status_sentence(fields)
        text = "\n\n".join([heading, *paragraphs, status])
        digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        current = session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.source_item_id == item.id)
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        )
        if current is not None and current.content_hash == digest:
            return
        number = (
            session.scalar(
                select(func.max(DocumentVersion.version_no)).where(
                    DocumentVersion.source_item_id == item.id
                )
            )
            or 0
        ) + 1
        version = DocumentVersion(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_item_id=item.id,
            version_no=number,
            artifact_id=None,
            provider_revision_id=record.content_hash,
            content_hash=digest,
            parse_status="parsing",
            ocr_used=False,
            searchable=False,
            created_at=self.now,
            updated_at=self.now,
        )
        session.add(version)
        session.flush()
        blocks = [Block(BlockKind.HEADING, heading, level=1)]
        blocks += [Block(BlockKind.PARAGRAPH, p) for p in paragraphs]
        blocks.append(Block(BlockKind.PARAGRAPH, status))
        chunks = chunk_document(ParsedDocument(tuple(blocks)), version.id)
        record_parse_result(
            session,
            version,
            status="parsed",
            chunks=chunks,
            error_code=None,
            page_count=None,
            now=self.now,
            provenance=PROVENANCE,
            announce_parsed=False,
        )


def record_values(fields: RepoItem) -> dict[str, object]:
    """The ``github_items`` columns of a record: the kept fields, nothing else."""
    return {
        "kind": fields.kind,
        "item_key": fields.key,
        "title": fields.title,
        "body": fields.body,
        "message": fields.message,
        "state": fields.state,
        "state_reason": fields.state_reason,
        "draft": fields.draft,
        "prerelease": fields.prerelease,
        "author_login": fields.author_login,
        "assignee_logins": list(fields.assignee_logins),
        "provider_created_at": fields.created_at,
        "provider_updated_at": fields.updated_at,
        "closed_at": fields.closed_at,
        "merged_at": fields.merged_at,
        "committed_at": fields.committed_at,
        "published_at": fields.published_at,
        "html_url": fields.html_url,
        "content_hash": fields.content_hash,
    }


def status_sentence(fields: RepoItem) -> str:
    """A factual line about the record's state and times; no judgement of anyone's work."""
    label = KIND_LABEL[fields.kind]
    parts = [f"{label} state: {STATE_TEXT[fields.state]}."]
    stamps = (
        ("Opened", fields.created_at if fields.kind in ("issue", "pull_request") else None),
        ("Closed", fields.closed_at if fields.state == "closed" else None),
        ("Merged", fields.merged_at),
        ("Committed", fields.committed_at),
        ("Published", fields.published_at),
    )
    parts += [f"{name}: {moment.date().isoformat()}." for name, moment in stamps if moment]
    return " ".join(parts)


def remove(session: Session, item: SourceItem, now: datetime) -> bool:
    """GitHub no longer has the record (a deleted issue, a force-pushed commit): it leaves use
    and its identity evidence is retracted."""
    if item.status != "active":
        return False
    item.status = "deleted_at_provider"
    item.last_seen_at = now
    item.row_version += 1
    session.execute(
        delete(EntityAlias).where(
            EntityAlias.source_item_id == item.id, EntityAlias.origin == "observation"
        )
    )
    session.execute(
        delete(IdentityObservation).where(IdentityObservation.source_item_id == item.id)
    )
    session.flush()
    remove_orphan_entities(session, item.user_id, now)
    emit_item_event(session, EventType.SOURCE_ITEM_DELETED, item, now)
    return True


def emit_item_event(
    session: Session, event_type: EventType, row: SourceItem, now: datetime
) -> None:
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=event_type,
            user_id=row.user_id,
            aggregate_type="source_item",
            aggregate_id=row.id,
            aggregate_version=row.row_version,
            occurred_at=now,
            payload={"source_item_id": str(row.id), "item_kind": row.item_kind},
        ),
        created_at=now,
    )
