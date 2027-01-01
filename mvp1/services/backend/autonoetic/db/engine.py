"""Engines and transaction scopes.

Every user-scoped transaction sets ``app.user_id`` with ``set_config(..., true)``, which lasts
only until the transaction ends, so a pooled connection never carries a tenant into the next
request. Code that touches user data must use ``tenant_transaction``.

The same statement sets ``app.product_terms_version`` to the current product terms version, so
``product_consent_active()`` counts only a consent to those terms (migration 0063).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from autonoetic.auth.terms import product_terms

_SET_TENANT = text(
    "SELECT set_config('app.user_id', :user_id, true),"
    " set_config('app.product_terms_version', :terms_version, true)"
)


def _tenant(user_id: UUID) -> dict[str, str]:
    return {"user_id": str(user_id), "terms_version": product_terms().version}


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, future=True)


@contextmanager
def tenant_transaction(engine: Engine, user_id: UUID) -> Iterator[Session]:
    """One transaction with RLS scoped to ``user_id``. Commits on success, rolls back on error."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        session.execute(_SET_TENANT, _tenant(user_id))
        yield session


@contextmanager
def anonymous_transaction(engine: Engine) -> Iterator[Session]:
    """A transaction with no tenant: RLS hides every user-scoped row.

    Used only to call the SECURITY DEFINER authentication functions.
    """
    with Session(engine, expire_on_commit=False) as session, session.begin():
        yield session


def set_tenant(session: Session, user_id: UUID) -> None:
    """Set the tenant inside an already-open transaction (for example right after login)."""
    session.execute(_SET_TENANT, _tenant(user_id))
