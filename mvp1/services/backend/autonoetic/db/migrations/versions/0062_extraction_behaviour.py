"""URL and duration claims (MVP 1–3 completion R6; REQ-4.7-01).

Revision ID: 0062_extraction_behaviour
Revises: 0061_retrieval_answers_memory
Create Date: 2027-01-01

* ``facts.predicate`` also allows ``url_of`` (an entity's web address) and ``duration_of``
  (how long an event or piece of work lasts), the claims the deterministic URL and duration
  extractors add. Which extractor proposed a claim is in its proposal (``extractor``), so no
  column changes.

Forward-only, like every migration.
"""

from alembic import op

revision = "0062_extraction_behaviour"
down_revision = "0061_retrieval_answers_memory"
branch_labels = None
depends_on = None

PREDICATES = (
    "'has_deadline', 'event_time', 'event_location', 'due_date', 'assessment_weight', "
    "'supervised_by', 'member_of', 'works_on', 'email_of', 'handle_of', 'project_status', "
    "'milestone_status', 'prefers_format', 'prefers_notification_style', 'course_code', "
    "'project_title', 'topic_of', 'url_of', 'duration_of'"
)


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE facts DROP CONSTRAINT facts_predicate_check;
        ALTER TABLE facts ADD CONSTRAINT facts_predicate_check
          CHECK (predicate IN ({PREDICATES}));
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
