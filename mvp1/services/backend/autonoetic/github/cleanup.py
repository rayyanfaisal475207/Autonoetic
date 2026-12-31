"""The deletion cascade for GitHub items (REQ-4.21-03): a deleted item takes its record with it.

``deletion.service`` calls :func:`remove_item_github` while it deletes the item's rows; the
item's aliases, observations, chunks and versions go with the item's other rows there.
:func:`github_residue` counts what is left for the E12 check.
"""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import EntityAlias, GitHubItemRow


def remove_item_github(session: Session, *, item_id: UUID) -> int:
    removed = session.execute(delete(GitHubItemRow).where(GitHubItemRow.source_item_id == item_id))
    return int(removed.rowcount or 0)  # type: ignore[attr-defined]


def github_residue(session: Session, item_id: UUID) -> int:
    """The GitHub record and the aliases (logins, names, addresses) the item gave."""
    records = session.scalar(
        select(func.count())
        .select_from(GitHubItemRow)
        .where(GitHubItemRow.source_item_id == item_id)
    )
    aliases = session.scalar(
        select(func.count())
        .select_from(EntityAlias)
        .where(EntityAlias.source_item_id == item_id, EntityAlias.source_type == "github")
    )
    return int(records or 0) + int(aliases or 0)
