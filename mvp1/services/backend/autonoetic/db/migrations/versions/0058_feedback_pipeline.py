"""The feedback pipeline: handler statuses, rejected feedback and the new types (MVP 1–3
completion R2; REQ-4.17-02, -04, -07).

Revision ID: 0058_feedback_pipeline
Revises: 0059_connectors_deletion
Create Date: 2027-01-01

* ``feedback_events.handler_status`` is ``pending``, ``applied``, ``rejected`` or ``dead``
  (``autonoetic_contracts.feedback``). An event is stored first and its typed handler applies it
  outside that transaction; a failed attempt leaves it ``pending`` and it is retried 5 times,
  then dead-lettered (``dead``). Invalid feedback is stored as ``rejected`` with a
  ``reject_reason`` code. ``attempts`` counts the attempts of the current ``round`` (a user's
  retry of a dead event starts the next round), ``last_error`` names the last failure's
  exception class (a code, never a message) and ``handled_at`` is when it became applied,
  rejected or dead.
* Events stay immutable (REQ-4.17-05): ``app_rw`` may update only those handling columns and the
  stored ``response`` (column grants), and ``feedback_events_handling`` refuses any other change
  and any status move outside pending → applied, rejected or dead and dead → pending. Applied
  and rejected events are final.
* The citation check holds for every event that isn't rejected: a rejection records what was
  sent, even a citation without its ``citation_ref``.
* ``feedback_type`` accepts ``save`` (a fact: confirm's synonym), ``ignore``, ``acted``,
  ``completed`` and ``not_completed`` (a suggestion; REQ-4.17-02). The list in force is read in
  either form a list CHECK takes and extended, so no type another migration added is dropped.
* ``suggestions.engagement`` and ``engagement_at``: what became of a suggestion after it was
  shown, as the user reported it: ``ignored`` or an action outcome (``acted``, ``completed``,
  ``not_completed``), the latest winning. Nothing else reads it until MVP 4's actions.
* ``activity_events.event_type`` accepts ``app.suggestion_acted``, ``app.suggestion_completed``
  and ``app.suggestion_not_completed``: the behaviour inputs of the action outcomes.
* ``feedback_target_foreign(target_type, target_id)`` (SECURITY DEFINER, ``app_rw``): whether
  the target exists and belongs to another user. A boolean only, so the API can write a security
  audit event for feedback on another user's target while answering 404 exactly as for a
  missing one.

Existing events: ``applied`` ones stay applied. The only ``pending`` ones were a whole answer's
relevance, which is stored only; storing it was its whole effect, so they become ``applied``
(their handler now applies such a rating the same way, at once).

Downgrade: forward-only.
"""

from alembic import op

revision = "0058_feedback_pipeline"
down_revision = "0059_connectors_deletion"
branch_labels = None
depends_on = None


def _extend(table: str, constraint: str, column: str, added: tuple[str, ...]) -> str:
    """Replace a list CHECK with the values in force plus ``added`` (``= ANY`` form).

    The values in force are read in either form a list CHECK takes: quoted literals (``IN``
    lists) and the single array literal ``'{a,b}'::text[]`` an earlier extension wrote. Values
    may hold dots (activity event types)."""
    values = ", ".join(f"'{v}'" for v in added)
    return f"""
        DO $$
        DECLARE
          cdef text;
          allowed text[];
        BEGIN
          SELECT pg_get_constraintdef(c.oid) INTO cdef
          FROM pg_constraint c
          WHERE c.conname = '{constraint}' AND c.conrelid = '{table}'::regclass;
          SELECT array_agg(DISTINCT v) INTO allowed FROM (
            SELECT m[1] AS v FROM regexp_matches(cdef, '''([A-Za-z0-9_.]+)''', 'g') AS m
            UNION
            SELECT btrim(unnest(string_to_array(m[1], ',')), ' "')
            FROM regexp_matches(cdef, '''[{{]([^}}]*)[}}]''', 'g') AS m
          ) AS found WHERE v <> '';
          IF allowed IS NULL THEN
            RAISE EXCEPTION 'no values read from %', '{constraint}';
          END IF;
          ALTER TABLE {table} DROP CONSTRAINT {constraint};
          EXECUTE format(
            'ALTER TABLE {table} ADD CONSTRAINT {constraint}'
            ' CHECK ({column} = ANY (%L::text[]))',
            ARRAY(SELECT DISTINCT unnest(allowed || ARRAY[{values}]::text[]) ORDER BY 1));
        END $$;
    """


def upgrade() -> None:
    op.execute(
        _extend(
            "feedback_events",
            "feedback_events_feedback_type_check",
            "feedback_type",
            ("save", "ignore", "acted", "completed", "not_completed"),
        )
    )
    op.execute(
        _extend(
            "activity_events",
            "activity_events_event_type_check",
            "event_type",
            ("app.suggestion_acted", "app.suggestion_completed", "app.suggestion_not_completed"),
        )
    )
    op.execute(
        """
        ALTER TABLE feedback_events DROP CONSTRAINT feedback_events_handler_status_check;
        UPDATE feedback_events SET handler_status = 'applied' WHERE handler_status = 'pending';
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_handler_status_check
          CHECK (handler_status IN ('pending', 'applied', 'rejected', 'dead'));
        ALTER TABLE feedback_events
          ADD COLUMN reject_reason text CHECK (reject_reason ~ '^[a-z][a-z_]{0,63}$'),
          ADD COLUMN attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
          ADD COLUMN round integer NOT NULL DEFAULT 1 CHECK (round >= 1),
          ADD COLUMN last_error text CHECK (length(last_error) BETWEEN 1 AND 100),
          ADD COLUMN handled_at timestamptz;
        UPDATE feedback_events SET handled_at = created_at;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_rejected_has_reason
          CHECK ((handler_status = 'rejected') = (reject_reason IS NOT NULL));
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_pending_unhandled
          CHECK (handler_status <> 'pending' OR handled_at IS NULL);
        ALTER TABLE feedback_events DROP CONSTRAINT feedback_events_check;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_citation_check
          CHECK (handler_status = 'rejected'
                 OR (target_type = 'citation') = (citation_ref IS NOT NULL));
        CREATE INDEX feedback_events_pending_idx ON feedback_events (user_id, created_at)
          WHERE handler_status IN ('pending', 'dead');

        GRANT UPDATE (handler_status, reject_reason, attempts, round, last_error, handled_at,
                      response) ON feedback_events TO app_rw;

        CREATE FUNCTION feedback_events_handling() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.id <> OLD.id OR NEW.user_id <> OLD.user_id
             OR NEW.client_event_id <> OLD.client_event_id
             OR NEW.target_type <> OLD.target_type OR NEW.target_id <> OLD.target_id
             OR NEW.citation_ref IS DISTINCT FROM OLD.citation_ref
             OR NEW.feedback_type <> OLD.feedback_type OR NEW.payload <> OLD.payload
             OR NEW.created_at <> OLD.created_at OR NEW.undoes IS DISTINCT FROM OLD.undoes
             OR NEW.seq <> OLD.seq THEN
            RAISE EXCEPTION 'feedback events are immutable' USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF OLD.handler_status IN ('applied', 'rejected') THEN
            RAISE EXCEPTION 'an applied or rejected feedback event is final'
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF NOT (
               (OLD.handler_status = 'pending' AND NEW.handler_status = 'pending'
                AND NEW.round = OLD.round AND NEW.attempts >= OLD.attempts)
            OR (OLD.handler_status = 'pending' AND NEW.handler_status IN ('applied', 'rejected', 'dead')
                AND NEW.round = OLD.round AND NEW.attempts >= OLD.attempts)
            OR (OLD.handler_status = 'dead' AND NEW.handler_status = 'pending'
                AND NEW.round = OLD.round + 1 AND NEW.attempts = 0)
          ) THEN
            RAISE EXCEPTION 'feedback handler status cannot move from % to %',
              OLD.handler_status, NEW.handler_status USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER feedback_events_handling BEFORE UPDATE ON feedback_events
          FOR EACH ROW EXECUTE FUNCTION feedback_events_handling();

        ALTER TABLE suggestions
          ADD COLUMN engagement text
            CHECK (engagement IN ('ignored', 'acted', 'completed', 'not_completed')),
          ADD COLUMN engagement_at timestamptz,
          ADD CONSTRAINT suggestions_engagement_at_check CHECK ((engagement IS NULL) = (engagement_at IS NULL));

        -- Another user's target, to audit: true or false only, never the row.
        CREATE FUNCTION feedback_target_foreign(p_target_type text, p_target_id uuid)
        RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT CASE p_target_type
            WHEN 'fact' THEN EXISTS (
              SELECT 1 FROM facts WHERE id = p_target_id AND user_id <> app_user_id())
            WHEN 'suggestion' THEN EXISTS (
              SELECT 1 FROM suggestions WHERE id = p_target_id AND user_id <> app_user_id())
            WHEN 'message' THEN EXISTS (
              SELECT 1 FROM chat_messages WHERE id = p_target_id AND user_id <> app_user_id())
            WHEN 'citation' THEN EXISTS (
              SELECT 1 FROM chat_messages WHERE id = p_target_id AND user_id <> app_user_id())
            ELSE false
          END
        $$;
        REVOKE ALL ON FUNCTION feedback_target_foreign(text, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION feedback_target_foreign(text, uuid) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
