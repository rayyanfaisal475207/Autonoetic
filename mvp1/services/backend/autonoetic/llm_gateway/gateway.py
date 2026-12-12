"""The model gateway: the only way Autonoetic code calls a language or embedding model.

Callers name a **route** (``"extraction"``, ``"answer"``, ``"judge"``, ``"embedding"``...), not a
model. Configuration maps each route to an adapter and a model, so switching models is a
settings change. For every call the gateway:

1. resolves the route;
2. applies the provider policy (real data stays local; hosted models are opt-in) and, for
   hosted models, the spend cap: refusals are audited and raised;
3. sends the request and, for structured output, validates the reply against the Pydantic
   type, asking the model **once** to repair an invalid reply (E03);
4. records tokens, latency and cost (E26, E28) and returns the output with its provenance.
"""

import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from autonoetic.clock import Clock
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.errors import (
    BudgetExceededError,
    GatewayError,
    PolicyBlockedError,
    ProviderError,
    StructuredOutputError,
    UnknownRouteError,
)
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.pricing import estimate_prompt_tokens
from autonoetic.llm_gateway.sinks import AuditSink, UsageSink
from autonoetic.llm_gateway.types import (
    CallContext,
    CallRecord,
    Completion,
    EmbedResult,
    GenerateResult,
    GenerationParams,
    Message,
    Outcome,
    Provenance,
    ProviderKind,
    StructuredResult,
)

Operation = Literal["generate", "generate_structured", "embed"]
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
MAX_ERROR_TEXT = 2000


@dataclass(frozen=True, slots=True)
class ModelRoute:
    adapter: str
    model: str
    params: GenerationParams = field(default_factory=GenerationParams)


@dataclass(slots=True)
class _Call:
    at: datetime
    operation: Operation
    route_name: str
    route: ModelRoute
    adapter: ModelAdapter
    ctx: CallContext
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    model_revision: str | None = None
    timings: dict[str, float] = field(default_factory=dict)

    @property
    def hosted(self) -> bool:
        return self.adapter.kind is ProviderKind.HOSTED

    def record(self, outcome: Outcome, reason: str | None = None) -> CallRecord:
        return CallRecord(
            at=self.at,
            operation=self.operation,
            route=self.route_name,
            adapter=self.adapter.name,
            provider_kind=self.adapter.kind,
            model=self.route.model,
            purpose=self.ctx.purpose,
            prompt_id=self.ctx.prompt_id,
            prompt_version=self.ctx.prompt_version,
            data_class=self.ctx.data_class,
            user_id=self.ctx.user_id,
            outcome=outcome,
            attempts=self.attempts,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            latency_ms=round(self.latency_ms, 3),
            cost_usd=self.cost_usd,
            reason=reason,
            timings=dict(self.timings) or None,
        )

    def provenance(self, params: GenerationParams, **extra: Any) -> Provenance:
        return Provenance(
            route=self.route_name,
            adapter=self.adapter.name,
            provider_kind=self.adapter.kind,
            model=self.route.model,
            model_revision=self.model_revision,
            prompt_id=self.ctx.prompt_id,
            prompt_version=self.ctx.prompt_version,
            params={**params.as_dict(), **extra},
        )


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    match = _FENCE.match(stripped)
    return match.group(1) if match else stripped


def _describe(error: ValidationError) -> str:
    lines = [
        f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}"
        for e in error.errors(include_url=False)
    ]
    return "\n".join(lines)[:MAX_ERROR_TEXT]


def _schema_instruction(schema: dict[str, Any]) -> Message:
    return Message(
        "system",
        "Reply with only a JSON value that matches this JSON Schema, with no other text:\n"
        + json.dumps(schema, sort_keys=True),
    )


class LlmGateway:
    def __init__(
        self,
        *,
        adapters: Mapping[str, ModelAdapter],
        routes: Mapping[str, ModelRoute],
        clock: Clock,
        policy: ProviderPolicy | None = None,
        spend_cap: SpendCap | None = None,
        usage: UsageSink | None = None,
        audit: AuditSink | None = None,
    ) -> None:
        self._adapters = dict(adapters)
        self._routes = dict(routes)
        self._clock = clock
        self.policy = policy or ProviderPolicy()
        self.spend_cap = spend_cap or SpendCap(0.0)
        self._usage_sinks: list[UsageSink] = [usage] if usage is not None else []
        self._audit = audit

    @property
    def routes(self) -> dict[str, ModelRoute]:
        return dict(self._routes)

    def add_usage_sink(self, sink: UsageSink) -> UsageSink:
        """Also report usage to ``sink`` (for example, one evaluation run's log)."""
        self._usage_sinks.append(sink)
        return sink

    def remove_usage_sink(self, sink: UsageSink) -> None:
        self._usage_sinks.remove(sink)

    # --- public operations ----------------------------------------------------------------------

    def generate(
        self,
        ctx: CallContext,
        route: str,
        messages: Sequence[Message],
        *,
        params: GenerationParams | None = None,
    ) -> GenerateResult:
        call = self._start(ctx, route, "generate")
        params = params or call.route.params
        completion = self._complete(call, messages, params, None)
        record = self._finish(call, Outcome.OK)
        return GenerateResult(completion.text, call.provenance(params), record)

    def generate_structured[T: BaseModel](
        self,
        ctx: CallContext,
        route: str,
        messages: Sequence[Message],
        output_type: type[T],
        *,
        params: GenerationParams | None = None,
    ) -> StructuredResult[T]:
        call = self._start(ctx, route, "generate_structured")
        params = params or call.route.params
        schema = output_type.model_json_schema()
        conversation = [_schema_instruction(schema), *messages]
        provenance_extra = {"output_type": output_type.__name__}

        first = self._complete(call, conversation, params, schema)
        try:
            value = output_type.model_validate_json(_strip_fence(first.text))
        except ValidationError as error:
            errors = _describe(error)
        else:
            record = self._finish(call, Outcome.OK)
            provenance = call.provenance(params, **provenance_extra)
            return StructuredResult(value, first.text, False, provenance, record)

        repair = [
            *conversation,
            Message("assistant", first.text),
            Message(
                "user",
                "That reply does not match the schema:\n"
                f"{errors}\n"
                "Reply again with only the corrected JSON.",
            ),
        ]
        second = self._complete(call, repair, params, schema)
        try:
            value = output_type.model_validate_json(_strip_fence(second.text))
        except ValidationError as error:
            self._finish(call, Outcome.INVALID, "schema_invalid_after_repair")
            raise StructuredOutputError(
                f"route {route!r}: output is not a valid {output_type.__name__} after one repair",
                raw_text=second.text,
                errors=_describe(error),
            ) from error
        record = self._finish(call, Outcome.REPAIRED)
        provenance = call.provenance(params, **provenance_extra)
        return StructuredResult(value, second.text, True, provenance, record)

    def embed(self, ctx: CallContext, route: str, texts: Sequence[str]) -> EmbedResult:
        call = self._start(ctx, route, "embed")
        if call.hosted:
            self._check_budget(call, sum(len(t) for t in texts), 0)
        started = time.perf_counter()
        try:
            batch = call.adapter.embed(call.route.model, texts)
        except GatewayError as exc:
            self._fail(call, started, exc)
            raise
        except Exception as exc:
            self._fail(call, started, exc)
            raise ProviderError(f"{call.adapter.name}: {type(exc).__name__}") from exc
        call.attempts += 1
        call.latency_ms += (time.perf_counter() - started) * 1000
        call.input_tokens += batch.input_tokens
        call.model_revision = batch.model_revision
        if call.hosted:
            call.cost_usd += self.spend_cap.charge(call.route.model, batch.input_tokens, 0)
        record = self._finish(call, Outcome.OK)
        return EmbedResult(batch.vectors, call.provenance(GenerationParams(max_tokens=0)), record)

    # --- internals -------------------------------------------------------------------------------

    def _start(self, ctx: CallContext, route_name: str, operation: Operation) -> _Call:
        route = self._routes.get(route_name)
        if route is None:
            raise UnknownRouteError(f"no model route named {route_name!r}")
        adapter = self._adapters.get(route.adapter)
        if adapter is None:
            raise UnknownRouteError(
                f"route {route_name!r} uses adapter {route.adapter!r}, which is not configured"
            )
        call = _Call(self._clock.now(), operation, route_name, route, adapter, ctx)
        try:
            self.policy.check(ctx, adapter.kind)
        except PolicyBlockedError as exc:
            self._refuse(call, Outcome.BLOCKED, exc.reason)
            raise
        return call

    def _check_budget(self, call: _Call, characters: int, max_output_tokens: int) -> None:
        try:
            self.spend_cap.check(
                call.route.model, estimate_prompt_tokens(characters), max_output_tokens
            )
        except BudgetExceededError:
            self._refuse(call, Outcome.OVER_BUDGET, "spend_cap")
            raise

    def _complete(
        self,
        call: _Call,
        messages: Sequence[Message],
        params: GenerationParams,
        schema: dict[str, Any] | None,
    ) -> Completion:
        if call.hosted:
            characters = sum(len(m.content) for m in messages)
            if schema is not None:
                characters += len(json.dumps(schema))
            self._check_budget(call, characters, params.max_tokens)
        started = time.perf_counter()
        try:
            completion = call.adapter.complete(call.route.model, messages, params, schema)
        except GatewayError as exc:
            self._fail(call, started, exc)
            raise
        except Exception as exc:
            self._fail(call, started, exc)
            raise ProviderError(f"{call.adapter.name}: {type(exc).__name__}") from exc
        call.attempts += 1
        call.latency_ms += (time.perf_counter() - started) * 1000
        call.input_tokens += completion.input_tokens
        call.output_tokens += completion.output_tokens
        call.model_revision = completion.model_revision
        for key, value in (completion.timings or {}).items():  # summed over a repair
            call.timings[key] = round(call.timings.get(key, 0.0) + value, 3)
        if call.hosted:
            call.cost_usd += self.spend_cap.charge(
                call.route.model, completion.input_tokens, completion.output_tokens
            )
        return completion

    def _fail(self, call: _Call, started: float, exc: Exception) -> None:
        call.attempts += 1
        call.latency_ms += (time.perf_counter() - started) * 1000
        self._finish(call, Outcome.ERROR, type(exc).__name__)

    def _refuse(self, call: _Call, outcome: Outcome, reason: str) -> None:
        record = call.record(outcome, reason)
        if self._audit is not None:
            self._audit.blocked(record)
        self._report(call, record)

    def _finish(self, call: _Call, outcome: Outcome, reason: str | None = None) -> CallRecord:
        record = call.record(outcome, reason)
        self._report(call, record)
        return record

    def _report(self, call: _Call, record: CallRecord) -> None:
        for sink in self._usage_sinks:
            sink.record(record)
        if call.ctx.usage is not None:
            call.ctx.usage.record(record)
