"""Values passed through the model gateway.

Nothing here holds prompt or answer text beyond the call itself: usage records and audit rows
carry IDs, counts and short codes only, so they can be kept and exported without content.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID

from autonoetic_contracts.enums import DataClass

from autonoetic.policy.context import AuthContext


class ProviderKind(StrEnum):
    """Where a model runs. Decides which data may reach it (D-04)."""

    STUB = "stub"  # deterministic, in-process; tests and CI
    LOCAL = "local"  # a model server on our own machines (Ollama, llama.cpp, vLLM)
    HOSTED = "hosted"  # a third-party API; synthetic data only


class Outcome(StrEnum):
    OK = "ok"
    REPAIRED = "repaired"  # structured output valid after the one repair attempt
    INVALID = "invalid"  # structured output still invalid after the repair attempt
    BLOCKED = "blocked"  # refused by the data-class policy or the hosted opt-in
    OVER_BUDGET = "over_budget"  # refused by the spend cap
    ERROR = "error"  # the provider failed
    CIRCUIT_OPEN = "circuit_open"  # skipped: the target's circuit is open (REQ-4.22-04)
    TEMPLATE = "template"  # every model step failed; the route's template answered
    UNAVAILABLE = "unavailable"  # every step failed and there was no template: abstain


ChainStepName = Literal["champion", "fallback", "template", "abstain"]


@dataclass(frozen=True, slots=True)
class ChainStep:
    """One step of a route's fallback chain (REQ-4.22-06), as codes only: which step, the
    adapter and model it used, how it ended, and a short reason code when it did not."""

    step: ChainStepName
    adapter: str
    model: str
    outcome: str
    reason: str | None = None


Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str


class RunUsage(Protocol):
    """Receives the usage of every call made for one run (an answer, an extraction)."""

    def record(self, record: "CallRecord") -> None: ...


@dataclass(frozen=True, slots=True)
class CallContext:
    """Who a call is for and why. ``data_class`` decides which providers may receive it.
    ``usage``, when set, also receives every call's record, so a run counts its own calls
    even when other requests share the gateway."""

    data_class: DataClass
    purpose: str  # for example "extraction", "answer", "judge", "scorecard"
    prompt_id: str
    prompt_version: str
    user_id: UUID | None = None
    usage: RunUsage | None = field(default=None, compare=False, repr=False)

    @classmethod
    def for_user(
        cls, auth: AuthContext, *, purpose: str, prompt_id: str, prompt_version: str
    ) -> "CallContext":
        return cls(
            data_class=auth.data_class,
            purpose=purpose,
            prompt_id=prompt_id,
            prompt_version=prompt_version,
            user_id=auth.user_id,
        )

    @classmethod
    def synthetic(cls, *, purpose: str, prompt_id: str, prompt_version: str) -> "CallContext":
        """A call about synthetic data with no user behind it (scorecards, dataset tools)."""
        return cls(
            data_class=DataClass.SYNTHETIC,
            purpose=purpose,
            prompt_id=prompt_id,
            prompt_version=prompt_version,
        )


@dataclass(frozen=True, slots=True)
class GenerationParams:
    max_tokens: int = 1024
    # Sampling settings are sent only to adapters that accept them; current Claude models
    # reject them, so the hosted adapter leaves them out.
    temperature: float | None = None
    seed: int | None = None
    num_ctx: int | None = None  # Ollama context window; a longer prompt is refused, not cut
    think: bool | None = None  # Ollama: false turns a reasoning model's thinking off
    reasoning_effort: str | None = None  # OpenAI-compatible APIs, e.g. "none" or "low"

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "seed": self.seed,
        }
        for key in ("num_ctx", "think", "reasoning_effort"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return out


@dataclass(frozen=True, slots=True)
class Completion:
    """What an adapter returns for one request."""

    text: str
    input_tokens: int
    output_tokens: int
    model_revision: str | None = None  # the exact model the provider reports, when it does
    stop_reason: str | None = None
    # What the server reports about its own time, in ms (Ollama: load, prefill, decode, total)
    # and the token counts behind it. ``None`` when the provider does not report it.
    timings: dict[str, float] | None = None


@dataclass(frozen=True, slots=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    input_tokens: int
    model_revision: str | None = None


@dataclass(frozen=True, slots=True)
class Provenance:
    """Everything needed to say which model, prompt and settings produced an output."""

    route: str
    adapter: str
    provider_kind: ProviderKind
    model: str
    model_revision: str | None
    prompt_id: str
    prompt_version: str
    params: dict[str, Any] = field(default_factory=dict)
    # The fallback chain as it ran (REQ-4.22-06): one step for a champion that answered.
    steps: tuple[ChainStep, ...] = ()

    @property
    def fallback_used(self) -> bool:
        return any(s.step != "champion" and s.outcome in ("ok", "repaired") for s in self.steps)

    @property
    def template_used(self) -> bool:
        """The output is a fixed template (REQ-4.22-06): no model wrote it, and the product says
        so. ``params["template"]`` names which."""
        return any(s.step == "template" for s in self.steps)


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One gateway call for token, latency and cost accounting (E26, E28). No content."""

    at: datetime
    operation: Literal["generate", "generate_structured", "embed"]
    route: str
    adapter: str
    provider_kind: ProviderKind
    model: str
    purpose: str
    prompt_id: str
    prompt_version: str
    data_class: DataClass
    user_id: UUID | None
    outcome: Outcome
    attempts: int
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float
    reason: str | None = None  # short code for blocked, over-budget and failed calls
    timings: dict[str, float] | None = None  # the server's own time (``Completion.timings``)
    step: ChainStepName = "champion"  # the fallback chain's step (REQ-4.22-06)


@dataclass(frozen=True, slots=True)
class GenerateResult:
    text: str
    provenance: Provenance
    usage: CallRecord


@dataclass(frozen=True, slots=True)
class StructuredResult[T]:
    value: T
    raw_text: str
    repaired: bool
    provenance: Provenance
    usage: CallRecord


@dataclass(frozen=True, slots=True)
class EmbedResult:
    vectors: list[list[float]]
    provenance: Provenance
    usage: CallRecord
