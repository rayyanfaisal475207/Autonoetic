"""Suggestion generator v1 records (MVP3 M3-11; REQ-4.15-05 to -08, -10, -17; REQ-4.10-04, -05).

``suggestion_candidates`` takes the ``SuggestionCandidate`` v1 columns beside MVP 1's: which
generator wrote the row, the candidate type, its natural-language fields (each with the
evidence IDs it was filled from), the action affordance and its target, the rank, the runner-up
it lost to and its losing factors, the need confidence, duplicate risk, action-safety and timing
confidences, the evidence package's status, the delivery band, the evidence behind each score
component (for the Why), the source items it cites (for deletion), reason codes, the scheduled
timing decision a delivery-time revalidation is for, and the configuration version.
``components`` holds the intervention score's seven terms, as before.

* ``gate`` accepts the v1 gates (AUTH, FRESH, CONFLICT, UNRESOLVED, NOT_DUPLICATE, NOT_BLOCKED,
  BUDGET, REVALIDATE_AT_DELIVERY) beside MVP 1's names; ``status`` accepts ``runner_up``.
* A v1 row is complete; a runner-up names the winner and its losing factors; the top candidate
  is nobody's runner-up; a field-less row only once redacted.
* The application may now UPDATE candidates, only to redact the text of one whose evidence was
  deleted or became unusable (``suggestions.service``).
* ``suggestions`` links the candidate it was delivered from (checked at commit: the card is
  written before its pass's candidate records) and stores its generator, delivery
  band, action affordance and whether it is phrased as a question; ``suggestions.rule`` and
  ``notifications.need_type`` accept the nine allow-listed need types (the lists in force are
  read and extended, so no type another migration added is dropped).

Expand-only: every column is nullable or has a default, every existing row is v0 and satisfies
the new CHECKs, and MVP 1 code reads and writes the tables as before. RLS is unchanged.

Downgrade: forward-only. To undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0045_suggestion_generator"
down_revision = "0042_behaviour_observations"
branch_labels = None
depends_on = None

NEED_TYPES = (
    "meeting_prep_due",
    "deadline_at_risk",
    "goal_stalled",
    "missing_milestone",
    "schedule_conflict",
    "commitment_due",
    "deadline_changed",
    "catchup_due",
    "contradiction_detected",
)
V1_GATES = (
    "AUTH",
    "FRESH",
    "CONFLICT",
    "UNRESOLVED",
    "NOT_DUPLICATE",
    "NOT_BLOCKED",
    "BUDGET",
    "REVALIDATE_AT_DELIVERY",
)
CANDIDATE_TYPES = (
    "'review_documents', 'prepare_brief', 'schedule_session', 'resolve_conflict', "
    "'confirm_deadline', 'follow_up_commitment', 'read_catchup'"
)
AFFORDANCES = "'none', 'open_brief', 'accept_plan', 'draft_calendar_event', 'draft_task'"
BANDS = "'silent', 'insight', 'normal', 'high', 'critical'"


def _extend(table: str, constraint: str, column: str, added: tuple[str, ...]) -> str:
    """Replace a list CHECK with the values in force plus ``added`` (``= ANY`` form)."""
    values = ", ".join(f"'{v}'" for v in added)
    return f"""
        DO $$
        DECLARE
          allowed text[];
        BEGIN
          SELECT array_agg(DISTINCT m[1]) INTO allowed
          FROM pg_constraint c,
               regexp_matches(pg_get_constraintdef(c.oid), '''([A-Za-z_]+)''', 'g') AS m
          WHERE c.conname = '{constraint}' AND c.conrelid = '{table}'::regclass;
          ALTER TABLE {table} DROP CONSTRAINT {constraint};
          EXECUTE format(
            'ALTER TABLE {table} ADD CONSTRAINT {constraint}'
            ' CHECK ({column} = ANY (%L::text[]))',
            ARRAY(SELECT DISTINCT unnest(allowed || ARRAY[{values}]::text[]) ORDER BY 1));
        END $$;
    """


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE suggestion_candidates
          ADD COLUMN generator                text NOT NULL DEFAULT 'v0'
                                              CHECK (generator IN ('v0', 'v1')),
          ADD COLUMN candidate_type           text CHECK (candidate_type IN ({CANDIDATE_TYPES})),
          ADD COLUMN fields                   jsonb NOT NULL DEFAULT '[]'::jsonb,
          ADD COLUMN action_affordance        text CHECK (action_affordance IN ({AFFORDANCES})),
          ADD COLUMN action_target            jsonb,
          ADD COLUMN rank                     smallint CHECK (rank BETWEEN 1 AND 3),
          ADD COLUMN runner_up_of             uuid,
          ADD COLUMN losing_factors           jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          ADD COLUMN need_confidence          double precision
                                              CHECK (need_confidence BETWEEN 0 AND 1),
          ADD COLUMN duplicate_risk           double precision
                                              CHECK (duplicate_risk BETWEEN 0 AND 1),
          ADD COLUMN action_safety_confidence double precision
                                              CHECK (action_safety_confidence BETWEEN 0 AND 1),
          ADD COLUMN timing_confidence        double precision
                                              CHECK (timing_confidence BETWEEN 0 AND 1),
          ADD COLUMN package_status           text
                                              CHECK (package_status IN
                                                     ('sufficient', 'partial', 'insufficient')),
          ADD COLUMN delivery_band            text CHECK (delivery_band IN ({BANDS})),
          ADD COLUMN component_evidence       jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          ADD COLUMN source_item_ids          uuid[] NOT NULL DEFAULT '{{}}',
          ADD COLUMN reason_codes             text[] NOT NULL DEFAULT '{{}}',
          ADD COLUMN delivery_of              uuid,
          ADD COLUMN config_version           text REFERENCES config_versions (id),
          ADD COLUMN redacted_at              timestamptz;

        ALTER TABLE suggestion_candidates ADD CONSTRAINT suggestion_candidates_runner_up_fk
          FOREIGN KEY (runner_up_of, user_id) REFERENCES suggestion_candidates (id, user_id)
          DEFERRABLE INITIALLY DEFERRED;
        ALTER TABLE suggestion_candidates ADD CONSTRAINT suggestion_candidates_delivery_of_fk
          FOREIGN KEY (delivery_of, user_id) REFERENCES timing_decisions (id, user_id);
        ALTER TABLE suggestion_candidates ADD CONSTRAINT suggestion_candidates_v1_check
          CHECK (generator = 'v0' OR (
            candidate_type IS NOT NULL AND action_affordance IS NOT NULL AND rank IS NOT NULL
            AND need_confidence IS NOT NULL AND duplicate_risk IS NOT NULL
            AND action_safety_confidence IS NOT NULL AND package_status IS NOT NULL
            AND delivery_band IS NOT NULL AND config_version IS NOT NULL
            AND (redacted_at IS NOT NULL OR jsonb_array_length(fields) >= 1)
            AND (rank = 1) = (runner_up_of IS NULL)
            AND (rank = 1 OR losing_factors <> '{{}}'::jsonb)
            AND (runner_up_of IS NULL OR runner_up_of <> id)
            AND (action_affordance <> 'none' OR action_target IS NULL)));
        CREATE INDEX suggestion_candidates_items_idx
          ON suggestion_candidates USING gin (source_item_ids) WHERE generator = 'v1';
        CREATE INDEX suggestion_candidates_need_idx ON suggestion_candidates (need_id);

        GRANT UPDATE ON suggestion_candidates TO app_rw;

        ALTER TABLE suggestions
          ADD COLUMN candidate_id      uuid,
          ADD COLUMN generator         text NOT NULL DEFAULT 'v0'
                                       CHECK (generator IN ('v0', 'v1')),
          ADD COLUMN delivery_band     text CHECK (delivery_band IN ({BANDS})),
          ADD COLUMN action_affordance text CHECK (action_affordance IN ({AFFORDANCES})),
          ADD COLUMN as_question       boolean NOT NULL DEFAULT false;
        ALTER TABLE suggestions ADD CONSTRAINT suggestions_candidate_fk
          FOREIGN KEY (candidate_id, user_id) REFERENCES suggestion_candidates (id, user_id)
          DEFERRABLE INITIALLY DEFERRED;
        ALTER TABLE suggestions ADD CONSTRAINT suggestions_v1_check
          CHECK (generator = 'v0' OR (candidate_id IS NOT NULL AND delivery_band IS NOT NULL
                                      AND action_affordance IS NOT NULL));
        """
    )
    op.execute(
        _extend("suggestion_candidates", "suggestion_candidates_gate_check", "gate", V1_GATES)
    )
    op.execute(
        _extend(
            "suggestion_candidates", "suggestion_candidates_status_check", "status", ("runner_up",)
        )
    )
    op.execute(_extend("suggestions", "suggestions_rule_check", "rule", NEED_TYPES))
    op.execute(_extend("notifications", "notifications_need_type_check", "need_type", NEED_TYPES))


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
