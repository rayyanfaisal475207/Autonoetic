"""Configuration versions (SRS QUAL-06).

A configuration version names everything that decides an output apart from the data: models,
prompts, thresholds and budgets. It is content-addressed (``<workflow>-<hash>``), so two runs
with the same configuration record the same version, and the content is registered once in
``config_versions``, so any version can be reproduced from its hash.
"""

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import ConfigVersion


def canonical(content: dict[str, Any]) -> str:
    return json.dumps(content, sort_keys=True, separators=(",", ":"), default=str)


def config_version(workflow: str, content: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The version ID for this configuration, and the content it stands for."""
    body = {"workflow": workflow, **content}
    digest = hashlib.sha256(canonical(body).encode()).hexdigest()
    return f"{workflow}-{digest[:16]}", body


def register(session: Session, version: str, content: dict[str, Any], now: datetime) -> None:
    """Record the version's content once; the same version is never written twice."""
    session.execute(
        insert(ConfigVersion)
        .values(
            id=version,
            parent_id=None,
            content=content,
            content_hash=hashlib.sha256(canonical(content).encode()).hexdigest(),
            created_by="system",
            created_at=now,
            frozen=False,
            frozen_at=None,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
