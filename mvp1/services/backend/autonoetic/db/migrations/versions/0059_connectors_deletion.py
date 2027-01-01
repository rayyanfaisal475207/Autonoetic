"""Connectors and deletion (MVP 1-3 completion plan, package R3).

Revision ID: 0059_connectors_deletion
Revises: 0057_email_digest
Create Date: 2027-01-01

REQ-4.21-01, REQ-4.2-14, REQ-4.2-16.

* ``calendar_events``: the API and worker role may delete a row. Source-scope deletion and
  Calendar's Stop and Delete remove each event with its item (``calendar/cleanup.py``); its
  meeting briefs go with it (``ON DELETE CASCADE``, since 0035).
* ``notifications``: the Testing-mode expiry warning is a feed item of kind and need type
  ``connection_expiry`` (``connectors/expiry.py``).

Source-scope requests need no schema change: ``deletion_requests.scope`` has allowed
``source`` since 0003, and a source request's item requests are listed in its ``report``.

The list CHECKs are extended from what is in force, so the order of this and other migrations
that extend them does not matter. Number 0059 is R3's (R2 holds 0058): at landing,
``down_revision`` is the newest revision on main.

Forward-only: to undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0059_connectors_deletion"
down_revision = "0057_email_digest"
branch_labels = None
depends_on = None


def _extend(table: str, constraint: str, column: str, added: tuple[str, ...]) -> str:
    """Replace a list CHECK with the values in force plus ``added`` (``= ANY`` form).

    The values in force are read in either form a list CHECK takes: quoted literals (``IN``
    lists, ``ARRAY['a', ...]``) and the single array literal ``'{a,b}'::text[]`` that an earlier
    extension wrote. Reading only the first form would drop every value of a CHECK already
    extended once (``notifications_need_type_check`` is, by 0044)."""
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
            SELECT m[1] AS v FROM regexp_matches(cdef, '''([A-Za-z_]+)''', 'g') AS m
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
    op.execute("GRANT DELETE ON calendar_events TO app_rw;")
    op.execute(_extend("notifications", "notifications_kind_check", "kind", ("connection_expiry",)))
    op.execute(
        _extend(
            "notifications", "notifications_need_type_check", "need_type", ("connection_expiry",)
        )
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
