"""Audit writer.

Audit rows are append-only and hash-chained by the database. ``details`` holds IDs and short
codes only: never content, credentials or personal text. The application role can insert
audit rows but cannot read, change or delete them.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import AuditLog

MAX_DETAIL_STRING = 128


class Actor(StrEnum):
    USER = "user"
    SYSTEM = "system"
    ADMIN = "admin"
    SUPPORT = "support"


def _check_details(details: dict[str, Any]) -> None:
    for key, value in details.items():
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, str) and len(item) > MAX_DETAIL_STRING:
                raise ValueError(
                    f"audit detail {key!r} is too long; audit holds IDs and codes only"
                )
            if isinstance(item, dict):
                raise ValueError(f"audit detail {key!r} must be a scalar or a list of scalars")


def write_audit(
    session: Session,
    *,
    at: datetime,
    actor: Actor,
    action: str,
    user_id: UUID | None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_hash: str | None = None,
) -> None:
    """Insert one audit row in the caller's transaction (it commits or rolls back with it)."""
    details = details or {}
    _check_details(details)
    # Plain INSERT without RETURNING: the application role has no SELECT on audit_log.
    # The audit_log_chain trigger fills prev_hash and row_hash.
    session.execute(
        insert(AuditLog).values(
            user_id=user_id,
            actor=actor.value,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
            ip_hash=ip_hash,
            created_at=at,
        )
    )
