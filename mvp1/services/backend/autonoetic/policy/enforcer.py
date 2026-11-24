"""PolicyEnforcer: deterministic source and consent checks for one authenticated request.

The rules live in the database (migration 0004: ``product_consent_active``,
``source_permitted``, ``source_eligible``), so the API, retrievers, proactive gates and actions
all apply one definition. The enforcer only runs inside a tenant transaction, so RLS already
limits every check to the caller's own data: another user's source is simply never eligible.

A source is eligible for a purpose only if:

* product-use consent is active;
* the source's retained data is ``usable`` and nothing blocks retrieval
  (``permission_lost``, ``excluded``, ``deleting``, ``consent_withdrawn``, ``sensitivity``);
* the purpose is allowed (explicit toggle, or the default: chat, proactive and planning on;
  actions and research export off);
* no source-specific consent has been withdrawn.
"""

from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.policy.context import AuthContext


class ConsentRequiredError(Exception):
    """Product-use consent is not active; only account and consent management is allowed."""


class PolicyEnforcer:
    def __init__(self, session: Session, ctx: AuthContext) -> None:
        self._session = session
        self.ctx = ctx

    def product_consent_active(self) -> bool:
        return bool(self._session.execute(text("SELECT product_consent_active()")).scalar_one())

    def require_product_consent(self) -> None:
        if not self.product_consent_active():
            raise ConsentRequiredError("product-use consent is not active")

    def source_eligible(self, source_id: UUID, purpose: SourcePurpose) -> bool:
        return bool(
            self._session.execute(
                text("SELECT source_eligible(:s, :p)"), {"s": source_id, "p": purpose.value}
            ).scalar_one()
        )

    def eligible_source_ids(self, purpose: SourcePurpose) -> set[UUID]:
        """Every source whose data may be used for ``purpose`` right now.

        Retrievers must filter candidates to this set (and revalidate before output);
        evidence from any other source is never returned.
        """
        rows = self._session.execute(
            text("SELECT id FROM sources WHERE source_eligible(id, :p)"), {"p": purpose.value}
        )
        return {row[0] for row in rows}
