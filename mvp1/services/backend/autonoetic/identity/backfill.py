"""Identity backfill for data that existed before MVP2 1 (A20).

Migration ``0029_identity`` gave every MVP 1 entity its name and address as aliases (origin
``backfill``) using SQL. ``backfill_user`` finishes the job for one user, idempotently:

1. re-normalizes the ``backfill`` aliases with the Python normalizer (diacritics, titles,
   token order), so blocking keys match what intake writes;
2. runs mention intake over every active item that has connector observations (calendar
   attendees, email headers, Drive owners), exactly as a new sync would.

Run it per user with ``python -m autonoetic.identity backfill <user_id> ...``. Re-running it
changes nothing.
"""

import sys
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, select

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import EntityAlias, IdentityObservation, SourceItem
from autonoetic.identity.normalize import alias_hash, name_block_key, name_tokens, normalize_email
from autonoetic.identity.resolver import intake_item


def renormalize(engine: Engine, user_id: UUID) -> int:
    changed = 0
    with tenant_transaction(engine, user_id) as session:
        for alias in session.scalars(select(EntityAlias).where(EntityAlias.origin == "backfill")):
            if alias.alias_type == "name":
                key = name_block_key(alias.value_display)
            else:
                key = normalize_email(alias.value_display) or alias.value_normalized
            if not key or key == alias.value_normalized:
                continue
            alias.value_normalized = key
            alias.value_hash = alias_hash(alias.alias_type, key)
            alias.tokens = name_tokens(key) if alias.alias_type == "name" else []
            changed += 1
    return changed


def backfill_user(engine: Engine, user_id: UUID, now: datetime) -> dict[str, int]:
    renamed = renormalize(engine, user_id)
    with tenant_transaction(engine, user_id) as session:
        items = sorted(
            set(
                session.scalars(
                    select(IdentityObservation.source_item_id)
                    .join(SourceItem, SourceItem.id == IdentityObservation.source_item_id)
                    .where(SourceItem.status == "active")
                )
            ),
            key=str,
        )
    mentions = 0
    for item_id in items:  # one transaction per item: a long backfill holds no big lock
        with tenant_transaction(engine, user_id) as session:
            mentions += intake_item(session, user_id, item_id, now)
    return {"renormalized": renamed, "items": len(items), "mentions": mentions}


def main(argv: list[str]) -> int:
    from autonoetic.clock import SystemClock
    from autonoetic.config import get_settings
    from autonoetic.db.engine import make_engine

    if len(argv) < 2 or argv[0] != "backfill":
        print("usage: python -m autonoetic.identity backfill <user_id> [<user_id> ...]")
        return 2
    engine = make_engine(get_settings().database_url)
    now = SystemClock().now()
    for raw in argv[1:]:
        print(raw, backfill_user(engine, UUID(raw), now))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
