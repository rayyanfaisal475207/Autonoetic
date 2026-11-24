"""Source registration."""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy.orm import Session

from autonoetic.db.models import Source
from autonoetic.policy.audit import Actor, write_audit

UPLOAD_CONTAINER = "uploads"


def register_upload_source(session: Session, user_id: UUID, *, now: datetime) -> UUID:
    """Create the account's "Uploaded documents" source (one per user)."""
    source_id = uuid7(now)
    session.add(
        Source(
            id=source_id,
            user_id=user_id,
            connected_account_id=None,
            source_type="upload",
            provider_container_id=UPLOAD_CONTAINER,
            display_name="Uploaded documents",
            connection_status="connected",
            retained_data_policy="usable",
            retrieval_blocked_reason="none",
            collection_started_at=now,
            # Uploads are the user's own material: explicit, but not automatically authoritative
            # for every claim (authority is refined per document type by extraction rules).
            default_authority="user_explicit",
            default_reliability=0.8,
            default_sensitivity="personal",
            created_at=now,
            row_version=1,
        )
    )
    session.flush()
    write_audit(
        session,
        at=now,
        actor=Actor.SYSTEM,
        action="source.registered",
        user_id=user_id,
        target_type="source",
        target_id=str(source_id),
        details={"source_type": "upload"},
    )
    return source_id
