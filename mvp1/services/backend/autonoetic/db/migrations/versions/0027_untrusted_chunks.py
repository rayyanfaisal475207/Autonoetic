"""Provenance and injection flags on chunks (MVP2 5, SAFE-07).

Revision ID: 0027_untrusted_chunks
Revises: 0026_gmail
Create Date: 2026-12-08

* ``chunks.provenance``: ``document`` (uploads and Drive files) or ``email`` (Gmail messages and
  ``.eml`` uploads). Email is the most hostile input class (mvp2/README.md §11): every email
  excerpt passed to a model is wrapped as untrusted.
* ``chunks.injection_rule``: the injection detector's rule (``autonoetic/safety/injection.py``)
  when it flagged the chunk, else null. A flagged chunk keeps its evidence value but is never
  the only support for an answer claim, a fact, a commitment or a goal.

Risks checked: both columns are added with a constant default (or null), which PostgreSQL 11+
records in the catalogue without rewriting the table, so the migration is quick on a large
``chunks`` table and takes its lock only briefly. Every existing chunk becomes ``document``
with no flag: MVP 1 retrieval, answers and extraction behave exactly as before. The CHECK on
``injection_rule`` lists the detector's rules; a new rule needs a migration. Row-level
security on ``chunks`` is unchanged.

Downgrade: forward-only. To undo, restore the pre-migration backup; reparsing an email item
recomputes both columns.
"""

from alembic import op

revision = "0027_untrusted_chunks"
down_revision = "0026_gmail"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE chunks
          ADD COLUMN provenance text NOT NULL DEFAULT 'document'
            CHECK (provenance IN ('document', 'email')),
          ADD COLUMN injection_rule text
            CHECK (injection_rule IN ('addressed_to_ai', 'override', 'fence_break',
                                      'mode_switch', 'fake_citation'));
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
