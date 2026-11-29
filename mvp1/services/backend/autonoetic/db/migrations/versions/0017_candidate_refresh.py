"""Let the calendar list be refreshed: unlisted candidates can be removed (MVP1 7).

Revision ID: 0017_candidate_refresh
Revises: 0016_demo_roles
Create Date: 2026-11-30

``calendar_candidates`` held the calendar list as it was at connect time, so a calendar the
user deleted or unsubscribed from in Google stayed on offer (found in the staging proof). The
list is now refreshed at reconnect and during the hourly reconciliation. A candidate Google no
longer lists is deleted, unless a source was ever created from it: those keep their row, so
the calendar's state (``permission_lost``, stopped, retained data) stays visible. This
migration grants the one privilege that needs. Row-level security (migration 0008) still
confines it to the tenant's own rows.
"""

from alembic import op

revision = "0017_candidate_refresh"
down_revision = "0016_demo_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT DELETE ON calendar_candidates TO app_rw;")


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
