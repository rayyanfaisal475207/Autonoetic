"""Product-use consent counts only for the current terms version (REQ-4.1-01).

Revision ID: 0063_product_terms_version
Revises: 0060_accounts_documents_audit
Create Date: 2027-01-01

* ``product_consent_active()`` also requires the consent's ``version`` to be the current one,
  which every tenant transaction sets in ``app.product_terms_version`` from
  ``config/accounts/product-terms.json``. So when the terms change, a user who accepted an
  older version is asked to accept the new one before their data is used again: data routes
  answer ``consent_required``, and retrieval, proactive gates, syncing and actions stop too,
  because they all call this one function.
* With no version set (a session that never opened a tenant transaction), any active product
  consent still counts, as before.

Forward-only, like every migration.
"""

from alembic import op

revision = "0063_product_terms_version"
down_revision = "0060_accounts_documents_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION product_consent_active() RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT EXISTS (SELECT 1 FROM consents
                         WHERE user_id = app_user_id() AND consent_type = 'product'
                           AND withdrawn_at IS NULL
                           AND version = COALESCE(
                             NULLIF(current_setting('app.product_terms_version', true), ''),
                             version))
        $$;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
