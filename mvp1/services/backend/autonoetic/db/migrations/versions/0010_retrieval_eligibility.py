"""Retrieval eligibility, MVP 1 clauses (MVP1 5).

Revision ID: 0010_retrieval_eligibility
Revises: 0009_memory
Create Date: 2026-11-26

* ``fact_version_eligible`` now also requires, for current questions, that a supporting
  evidence span sits in the **newest version** of its document. A fact stated only in a
  replaced version is excluded at once, before the new version is even extracted; it answers
  only historical questions. A version the user created needs product-use consent.
* ``retrieval_eligible(kind, id, purpose, include_history, as_of)`` is the one entry point
  every retriever, proactive gate and action precondition calls (implementation plan,
  "Retrieval eligibility"). It dispatches to the rule for chunks, fact versions and calendar
  events; any other kind is ineligible (fails closed).
"""

from alembic import op

revision = "0010_retrieval_eligibility"
down_revision = "0009_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fact_version_eligible(p_version_id uuid, p_purpose text,
                                                         p_include_history boolean,
                                                         p_as_of timestamptz)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT fv.claim_status <> 'deleted'
               AND (fv.claim_status = 'current'
                    OR (p_include_history AND fv.claim_status IN ('superseded', 'disputed')))
               AND (p_include_history OR fv.valid_until IS NULL OR fv.valid_until > p_as_of)
               AND ((fv.created_by = 'user' AND product_consent_active()) OR EXISTS (
                     SELECT 1 FROM fact_version_evidence fe
                     JOIN evidence e ON e.id = fe.evidence_id
                     JOIN source_items i ON i.id = e.source_item_id
                     WHERE fe.fact_version_id = fv.id AND fe.role = 'supports'
                       AND i.status = 'active'
                       AND (p_include_history OR document_version_is_current(e.document_version_id))
                       AND source_eligible(i.source_id, p_purpose)))
            FROM fact_versions fv WHERE fv.id = p_version_id), false)
        $$;

        CREATE FUNCTION retrieval_eligible(p_kind text, p_id uuid, p_purpose text,
                                           p_include_history boolean, p_as_of timestamptz)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT CASE p_kind
            WHEN 'chunk' THEN chunk_eligible(p_id, p_purpose, p_include_history)
            WHEN 'fact_version' THEN fact_version_eligible(p_id, p_purpose, p_include_history, p_as_of)
            WHEN 'calendar_event' THEN calendar_event_eligible(p_id, p_purpose)
            ELSE false
          END
        $$;
        GRANT EXECUTE ON FUNCTION retrieval_eligible(text, uuid, text, boolean, timestamptz) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
