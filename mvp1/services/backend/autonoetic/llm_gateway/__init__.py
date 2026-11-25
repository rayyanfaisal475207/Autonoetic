"""Provider-independent model gateway (F5). See ``gateway.py`` for the call flow."""

from autonoetic.llm_gateway.errors import (
    BudgetExceededError,
    GatewayError,
    PolicyBlockedError,
    ProviderError,
    StructuredOutputError,
    UnknownRouteError,
    UnsupportedOperationError,
)
from autonoetic.llm_gateway.factory import DEFAULT_ROUTES, build_gateway
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.sinks import DatabaseAuditSink, RecordingAuditSink, UsageLog
from autonoetic.llm_gateway.types import (
    CallContext,
    CallRecord,
    GenerationParams,
    Message,
    Outcome,
    ProviderKind,
)

__all__ = [
    "DEFAULT_ROUTES",
    "BudgetExceededError",
    "CallContext",
    "CallRecord",
    "DatabaseAuditSink",
    "GatewayError",
    "GenerationParams",
    "LlmGateway",
    "Message",
    "ModelRoute",
    "Outcome",
    "PolicyBlockedError",
    "ProviderError",
    "ProviderKind",
    "ProviderPolicy",
    "RecordingAuditSink",
    "SpendCap",
    "StructuredOutputError",
    "UnknownRouteError",
    "UnsupportedOperationError",
    "UsageLog",
    "build_gateway",
]
