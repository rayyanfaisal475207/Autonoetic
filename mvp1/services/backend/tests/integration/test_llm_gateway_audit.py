"""F5 done-when: a planted real-data request to a hosted model is blocked and audited.

The audit row is written in its own transaction, so it survives the caller's rollback.
"""

from collections.abc import Sequence
from typing import Any

import pytest
from autonoetic_contracts.enums import DataClass

from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import (
    CallContext,
    DatabaseAuditSink,
    GenerationParams,
    LlmGateway,
    Message,
    ModelRoute,
    PolicyBlockedError,
    ProviderKind,
    ProviderPolicy,
    SpendCap,
)
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.types import Completion, EmbeddingBatch
from autonoetic.policy.context import AuthContext
from tests.integration.helpers import Database, make_tenant, owner_rows

pytestmark = pytest.mark.integration


class NeverCalledHosted:
    kind = ProviderKind.HOSTED
    name = "anthropic"

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        raise AssertionError("real data reached a hosted model")

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        raise AssertionError("real data reached a hosted model")


def test_real_data_to_a_hosted_model_is_blocked_and_audited(
    database: Database, clock: SimulatedClock
) -> None:
    tenant = make_tenant(database.app, clock.now(), label="gateway", data_class=DataClass.REAL)
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(), "anthropic": NeverCalledHosted()},
        routes={"extraction": ModelRoute("anthropic", "claude-opus-5-5")},
        clock=clock,
        policy=ProviderPolicy(hosted_enabled=True),
        spend_cap=SpendCap(100.0),
        audit=DatabaseAuditSink(database.app),
    )
    auth = AuthContext(user_id=tenant.user_id, session_id=tenant.user_id, data_class=DataClass.REAL)
    ctx = CallContext.for_user(auth, purpose="extraction", prompt_id="extract", prompt_version="1")

    with pytest.raises(PolicyBlockedError):  # the caller's own transaction rolls back
        with tenant_transaction(database.app, tenant.user_id):
            gateway.generate(ctx, "extraction", [Message("user", "private note text")])

    rows = owner_rows(
        database,
        "SELECT actor, target_type, target_id, details FROM audit_log "
        "WHERE user_id = :u AND action = 'llm.call_blocked'",
        u=tenant.user_id,
    )
    assert len(rows) == 1
    actor, target_type, target_id, details = rows[0]
    assert (actor, target_type, target_id) == ("system", "model_route", "extraction")
    assert details["reason"] == "real_data_to_unapproved_provider"
    assert details["data_class"] == "real" and details["provider_kind"] == "hosted"
    assert "private note text" not in str(details)  # audit holds codes, never content
