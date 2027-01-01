"""Goals and commitments as chat evidence, and a candidate's sources (MVP 1–3 completion R5;
REQ-4.9-02, REQ-4.9-03).

Revision ID: 0061_retrieval_answers_memory
Revises: 0058_feedback_pipeline
Create Date: 2027-01-01

* ``commitment_eligible(id, purpose, include_history)``: a commitment the user did not reject.
  For a question about the present, it must still be open or uncertain; a done or cancelled
  one answers only questions about the past. One that came from a document needs a supporting
  evidence span that ``fact_version_eligible``'s rule would allow: the item is active, the span
  is in the document's newest version (unless the question is about the past) and the source
  may be used for the purpose. One with no evidence span, which only the user can make, needs
  product-use consent, as a fact version the user made does.
* ``goal_eligible(id, purpose, include_history)``: a goal that is not a draft. For a question
  about the present, it must still be pursued (active, paused, or ``changed``: its completion
  condition changed and waits for the user's confirmation); a completed or abandoned goal
  answers only questions about the past. A goal the
  user stated (origin ``user`` or ``onboarding``) needs product-use consent. One confirmed
  from extraction also needs an eligible evidence span, like a commitment.
* ``retrieval_eligible`` dispatches the two new kinds. Any other kind is still ineligible (it
  fails closed).
* ``retrieval_sources(kind, id)``: the sources a candidate comes from, for the query plan's
  source filter. A chunk's document, a calendar event's calendar, and a fact version's,
  commitment's or goal's supporting evidence. Something only the user stated comes from no
  source, so a question limited to sources never finds it.

* The planning trigger ``evidence_changed`` (REQ-4.7-16): a fact a proposed plan cites was
  corrected, replaced or deleted, so the plan is made again.

Row-level security applies inside these functions as everywhere: they run as the caller.
"""

from alembic import op

revision = "0061_retrieval_answers_memory"
down_revision = "0058_feedback_pipeline"
branch_labels = None
depends_on = None


TRIGGERS = (
    "'weekly_window', 'daily_check', 'deadline_changed', 'goal_stalled', 'missing_milestone', "
    "'schedule_conflict', 'free_time', 'user_request', 'evidence_changed'"
)

# A supporting evidence span that may be used: the same conditions as a fact version's.
_SPAN_ELIGIBLE = """
  JOIN evidence e ON e.id = {link}.evidence_id
  JOIN source_items i ON i.id = e.source_item_id
  WHERE {where}
    AND i.status = 'active'
    AND (p_include_history OR document_version_is_current(e.document_version_id))
    AND source_eligible(i.source_id, p_purpose)
"""


def upgrade() -> None:
    commitment_span = _SPAN_ELIGIBLE.format(
        link="ce", where="ce.commitment_id = c.id AND ce.role = 'supports'"
    )
    goal_span = _SPAN_ELIGIBLE.format(link="ge", where="ge.goal_id = g.id")
    op.execute(
        f"""
        CREATE FUNCTION commitment_eligible(p_commitment_id uuid, p_purpose text,
                                            p_include_history boolean)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT c.confirmation <> 'rejected'
               AND (p_include_history OR c.status IN ('open', 'uncertain'))
               AND CASE
                 WHEN EXISTS (SELECT 1 FROM commitment_evidence ce
                              WHERE ce.commitment_id = c.id AND ce.role = 'supports')
                 THEN EXISTS (SELECT 1 FROM commitment_evidence ce {commitment_span})
                 ELSE product_consent_active()
               END
            FROM commitments c WHERE c.id = p_commitment_id), false)
        $$;

        CREATE FUNCTION goal_eligible(p_goal_id uuid, p_purpose text, p_include_history boolean)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT g.status <> 'draft'
               AND (p_include_history OR g.status IN ('active', 'paused', 'changed'))
               AND product_consent_active()
               AND (g.origin <> 'extraction_confirmed'
                    OR EXISTS (SELECT 1 FROM goal_evidence ge {goal_span}))
            FROM goals g WHERE g.id = p_goal_id), false)
        $$;

        CREATE OR REPLACE FUNCTION retrieval_eligible(p_kind text, p_id uuid, p_purpose text,
                                                      p_include_history boolean,
                                                      p_as_of timestamptz)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT CASE p_kind
            WHEN 'chunk' THEN chunk_eligible(p_id, p_purpose, p_include_history)
            WHEN 'fact_version' THEN fact_version_eligible(p_id, p_purpose, p_include_history, p_as_of)
            WHEN 'calendar_event' THEN calendar_event_eligible(p_id, p_purpose)
            WHEN 'commitment' THEN commitment_eligible(p_id, p_purpose, p_include_history)
            WHEN 'goal' THEN goal_eligible(p_id, p_purpose, p_include_history)
            ELSE false
          END
        $$;

        CREATE FUNCTION retrieval_sources(p_kind text, p_id uuid) RETURNS uuid[]
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE(ARRAY(
            SELECT DISTINCT s FROM (
              SELECT i.source_id AS s FROM chunks c
                JOIN document_versions v ON v.id = c.document_version_id
                JOIN source_items i ON i.id = v.source_item_id
                WHERE p_kind = 'chunk' AND c.id = p_id
              UNION ALL
              SELECT ce.source_id FROM calendar_events ce
                WHERE p_kind = 'calendar_event' AND ce.id = p_id
              UNION ALL
              SELECT i.source_id FROM fact_version_evidence fe
                JOIN evidence e ON e.id = fe.evidence_id
                JOIN source_items i ON i.id = e.source_item_id
                WHERE p_kind = 'fact_version' AND fe.fact_version_id = p_id
                  AND fe.role = 'supports'
              UNION ALL
              SELECT i.source_id FROM commitment_evidence cm
                JOIN evidence e ON e.id = cm.evidence_id
                JOIN source_items i ON i.id = e.source_item_id
                WHERE p_kind = 'commitment' AND cm.commitment_id = p_id
                  AND cm.role = 'supports'
              UNION ALL
              SELECT i.source_id FROM goal_evidence ge
                JOIN evidence e ON e.id = ge.evidence_id
                JOIN source_items i ON i.id = e.source_item_id
                WHERE p_kind = 'goal' AND ge.goal_id = p_id
            ) found ORDER BY s), '{{}}')
        $$;

        GRANT EXECUTE ON FUNCTION commitment_eligible(uuid, text, boolean),
          goal_eligible(uuid, text, boolean), retrieval_sources(text, uuid) TO app_rw;
        """
    )
    for table in ("plan_proposals", "plan_triggers"):
        op.execute(
            f"ALTER TABLE {table} DROP CONSTRAINT {table}_trigger_check;"
            f" ALTER TABLE {table} ADD CONSTRAINT {table}_trigger_check"
            f" CHECK (trigger IN ({TRIGGERS}))"
        )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
