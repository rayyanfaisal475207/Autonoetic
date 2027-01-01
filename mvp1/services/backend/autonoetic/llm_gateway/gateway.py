"""The model gateway: the only way Autonoetic code calls a language or embedding model.

Callers name a **route** (``"extraction"``, ``"answer"``, ``"judge"``, ``"embedding"``...), not a
model. The model registry maps each route to a champion and, where allowed, a fallback
(``registry.py``, REQ-4.22-02), so switching models is a configuration change. For every call
the gateway:

1. resolves the route;
2. applies the provider policy (real data stays local; hosted models are opt-in) and, for
   hosted models, the spend cap: refusals are audited and raised, and never fall back;
3. sends the request, retrying **once** a recoverable failure (a timeout, a lost connection,
   HTTP 408, 429 or 5xx; REQ-4.22-04), never an invalid request (REQ-4.22-05); for structured
   output, validates the reply against the Pydantic type, asking the model **once** to repair
   an invalid reply (E03);
4. walks the fallback chain when the champion fails (REQ-4.22-06): champion, then the route's
   approved fallback (R0 and R1 outputs only), then a template where the route may have one
   (``model_templates.py``: the caller's, or for text the configured one; a route that states facts
   refuses a template), then abstention (``ModelUnavailableError``, which callers already
   treat as a model failure).
   A target whose circuit is open is skipped (``breaker.py``);
5. records tokens, latency and cost (E26, E28), one record per step, and returns the output
   with its provenance, the chain's steps included (codes only).
"""

import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from autonoetic.clock import Clock
from autonoetic.config.settings import guarded_secret
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.breaker import Breakers
from autonoetic.llm_gateway.errors import (
    BudgetExceededError,
    GatewayError,
    ModelUnavailableError,
    PolicyBlockedError,
    ProviderError,
    StructuredOutputError,
    TemplateRefusedError,
    UnknownRouteError,
)
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.pricing import estimate_prompt_tokens
from autonoetic.llm_gateway.sinks import AuditSink, UsageSink
from autonoetic.llm_gateway.types import (
    CallContext,
    CallRecord,
    ChainStep,
    ChainStepName,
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
from autonoetic.model_templates import TemplateSet, default_templates

Operation = Literal["generate", "generate_structured", "embed"]
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
MAX_ERROR_TEXT = 2000


@dataclass(frozen=True, slots=True)
class ModelRoute:
    adapter: str
    model: str
    params: GenerationParams = field(default_factory=GenerationParams)
    # The approved fallback (REQ-4.22-06): set only on routes the registry allows one.
    fallback: "ModelRoute | None" = None

    @property
    def target(self) -> str:
        """The circuit breaker's name for this target."""
        return f"{self.adapter}:{self.model}"


@dataclass(slots=True)
class _Call:
    at: datetime
    operation: Operation
    route_name: str
    route: ModelRoute
    adapter: ModelAdapter
    ctx: CallContext
    step: ChainStepName = "champion"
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
            step=self.step,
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


TEMPLATE = "template"  # the adapter and model a template step reports


def _text_from(
    template: Callable[[], str], provenance: Provenance, record: CallRecord
) -> GenerateResult:
    return GenerateResult(template(), provenance, record)


def _value_from[T: BaseModel](
    template: Callable[[], T], provenance: Provenance, record: CallRecord
) -> StructuredResult[T]:
    value = template()
    return StructuredResult(value, value.model_dump_json(), False, provenance, record)


def _count_step(route: str, step: ChainStepName, outcome: Outcome) -> None:
    from autonoetic.metrics import MODEL_CHAIN_STEPS

    MODEL_CHAIN_STEPS.labels(route, step, outcome.value).inc()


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
        retries: int = 1,
        breakers: Breakers | None = None,
        secrets: Sequence[str] = (),
        templates: TemplateSet | None = None,
    ) -> None:
        """``secrets``: values that must never reach a model (the settings' secrets,
        REQ-4.22-07): a call whose messages contain one is refused and audited. Only values
        ``guarded_secret`` accepts are kept, so a word can never refuse ordinary text."""
        if retries not in (0, 1):
            raise ValueError("retries: at most one retry (REQ-4.22-04)")
        self._adapters = dict(adapters)
        self._routes = dict(routes)
        self._clock = clock
        self.policy = policy or ProviderPolicy()
        self.spend_cap = spend_cap or SpendCap(0.0)
        self._usage_sinks: list[UsageSink] = [usage] if usage is not None else []
        self._audit = audit
        self.retries = retries
        self.breakers = breakers or Breakers()
        self._secrets = tuple(s for s in secrets if guarded_secret(s))
        self.templates = templates or default_templates()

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
        template: Callable[[], str] | None = None,
    ) -> GenerateResult:
        """``template``: the text to give when every model step fails (REQ-4.22-06); without
        one, a route with a configured template gives its text."""

        def run(call: _Call) -> GenerateResult:
            used = params or call.route.params
            completion = self._complete(call, messages, used, None)
            record = self._finish(call, Outcome.OK)
            return GenerateResult(completion.text, call.provenance(used), record)

        configured = self.templates.for_route(route)
        if template is None and configured is not None:
            template = partial(str, configured.text)
        fill = None if template is None else partial(_text_from, template)
        return self._chain(ctx, route, "generate", run, fill)

    def generate_structured[T: BaseModel](
        self,
        ctx: CallContext,
        route: str,
        messages: Sequence[Message],
        output_type: type[T],
        *,
        params: GenerationParams | None = None,
        template: Callable[[], T] | None = None,
    ) -> StructuredResult[T]:
        """``template``: the value to give when every model step fails (REQ-4.22-06)."""
        schema = output_type.model_json_schema()
        conversation = [_schema_instruction(schema), *messages]
        provenance_extra = {"output_type": output_type.__name__}

        def run(call: _Call) -> StructuredResult[T]:
            used = params or call.route.params
            first = self._complete(call, conversation, used, schema)
            try:
                value = output_type.model_validate_json(_strip_fence(first.text))
            except ValidationError as error:
                errors = _describe(error)
            else:
                record = self._finish(call, Outcome.OK)
                provenance = call.provenance(used, **provenance_extra)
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
            second = self._complete(call, repair, used, schema)
            try:
                value = output_type.model_validate_json(_strip_fence(second.text))
            except ValidationError as error:
                self._finish(call, Outcome.INVALID, "schema_invalid_after_repair")
                raise StructuredOutputError(
                    f"route {route!r}: output is not a valid {output_type.__name__} after one "
                    "repair",
                    raw_text=second.text,
                    errors=_describe(error),
                ) from error
            record = self._finish(call, Outcome.REPAIRED)
            provenance = call.provenance(used, **provenance_extra)
            return StructuredResult(value, second.text, True, provenance, record)

        fill = None if template is None else partial(_value_from, template)
        return self._chain(ctx, route, "generate_structured", run, fill)

    def embed(self, ctx: CallContext, route: str, texts: Sequence[str]) -> EmbedResult:
        def run(call: _Call) -> EmbedResult:
            self._check_secrets(call, texts)
            if call.hosted:
                self._check_budget(call, sum(len(t) for t in texts), 0)
            batch = self._send(call, lambda: call.adapter.embed(call.route.model, texts))
            call.input_tokens += batch.input_tokens
            call.model_revision = batch.model_revision
            if call.hosted:
                call.cost_usd += self.spend_cap.charge(call.route.model, batch.input_tokens, 0)
            record = self._finish(call, Outcome.OK)
            return EmbedResult(
                batch.vectors, call.provenance(GenerationParams(max_tokens=0)), record
            )

        return self._chain(ctx, route, "embed", run, None)

    # --- the fallback chain (REQ-4.22-06) ------------------------------------------------------

    def _chain[R: (GenerateResult, StructuredResult[Any], EmbedResult)](
        self,
        ctx: CallContext,
        route_name: str,
        operation: Operation,
        run: Callable[[_Call], R],
        fill: Callable[[Provenance, CallRecord], R] | None,
    ) -> R:
        route = self._routes.get(route_name)
        if route is None:
            raise UnknownRouteError(f"no model route named {route_name!r}")
        allowed = self.templates.for_route(route_name)
        if fill is not None and allowed is None:
            # A route that states facts abstains: a fixed reply never stands in for it.
            raise TemplateRefusedError(f"route {route_name!r} may not use a template")
        targets: list[tuple[ChainStepName, ModelRoute]] = [("champion", route)]
        if route.fallback is not None:
            targets.append(("fallback", route.fallback))
        steps: list[ChainStep] = []
        last: GatewayError | None = None
        for step, target in targets:
            adapter = self._adapter(route_name, target)
            if not self.breakers.allow(route_name, target.target):
                _count_step(route_name, step, Outcome.CIRCUIT_OPEN)
                steps.append(ChainStep(step, target.adapter, target.model, "circuit_open"))
                continue
            call = self._start(ctx, route_name, operation, target, adapter, step)
            try:
                result = run(call)
            except StructuredOutputError as exc:
                self.breakers.success(route_name, target.target)  # the model is up
                steps.append(
                    ChainStep(step, target.adapter, target.model, "invalid", "schema_invalid")
                )
                last = exc
                continue
            except ProviderError as exc:
                self.breakers.failure(route_name, target.target)
                steps.append(
                    ChainStep(step, target.adapter, target.model, "error", type(exc).__name__)
                )
                last = exc
                continue
            except BaseException:
                self.breakers.release(route_name, target.target)  # refused, never sent
                raise
            self.breakers.success(route_name, target.target)
            outcome = "repaired" if getattr(result, "repaired", False) else "ok"
            steps.append(ChainStep(step, target.adapter, target.model, outcome))
            return replace(result, provenance=replace(result.provenance, steps=tuple(steps)))

        # Steps that call no model (an open circuit, the template, abstention) are counted on
        # the chain metric and kept in the steps, but write no usage record: usage counts calls.
        reason = steps[-1].reason or steps[-1].outcome
        if fill is not None and allowed is not None:
            _count_step(route_name, "template", Outcome.TEMPLATE)
            record = self._step_record(ctx, route_name, operation, "template", Outcome.TEMPLATE)
            # The step names the template: the trace says which fixed reply was given.
            steps.append(ChainStep("template", TEMPLATE, allowed.template_id, "template", reason))
            provenance = self._template_provenance(ctx, route_name, steps)
            params = {"template": allowed.template_id, "template_version": self.templates.version}
            return fill(replace(provenance, params=params), record)

        _count_step(route_name, "abstain", Outcome.UNAVAILABLE)
        steps.append(ChainStep("abstain", TEMPLATE, TEMPLATE, "unavailable", reason))
        if isinstance(last, StructuredOutputError):
            # The model answered, but not in the schema: callers count and keep it (E03).
            last.steps = tuple(steps)  # type: ignore[attr-defined]
            raise last
        raise ModelUnavailableError(
            f"route {route_name!r}: no model step succeeded ({last or reason})",
            steps=tuple(steps),
        ) from last

    def _adapter(self, route_name: str, target: ModelRoute) -> ModelAdapter:
        adapter = self._adapters.get(target.adapter)
        if adapter is None:
            raise UnknownRouteError(
                f"route {route_name!r} uses adapter {target.adapter!r}, which is not configured"
            )
        return adapter

    def _step_record(
        self,
        ctx: CallContext,
        route_name: str,
        operation: Operation,
        step: ChainStepName,
        outcome: Outcome,
        reason: str | None = None,
    ) -> CallRecord:
        return CallRecord(
            at=self._clock.now(),
            operation=operation,
            route=route_name,
            adapter=TEMPLATE,
            provider_kind=ProviderKind.STUB,
            model=TEMPLATE,
            purpose=ctx.purpose,
            prompt_id=ctx.prompt_id,
            prompt_version=ctx.prompt_version,
            data_class=ctx.data_class,
            user_id=ctx.user_id,
            outcome=outcome,
            attempts=0,
            input_tokens=0,
            output_tokens=0,
            latency_ms=0.0,
            cost_usd=0.0,
            reason=reason,
            step=step,
        )

    @staticmethod
    def _template_provenance(
        ctx: CallContext, route_name: str, steps: list[ChainStep]
    ) -> Provenance:
        return Provenance(
            route=route_name,
            adapter=TEMPLATE,
            provider_kind=ProviderKind.STUB,
            model=TEMPLATE,
            model_revision=None,
            prompt_id=ctx.prompt_id,
            prompt_version=ctx.prompt_version,
            steps=tuple(steps),
        )

    # --- internals -------------------------------------------------------------------------------

    def _start(
        self,
        ctx: CallContext,
        route_name: str,
        operation: Operation,
        route: ModelRoute,
        adapter: ModelAdapter,
        step: ChainStepName,
    ) -> _Call:
        call = _Call(self._clock.now(), operation, route_name, route, adapter, ctx, step)
        try:
            self.policy.check(ctx, adapter.kind)
        except PolicyBlockedError as exc:
            self._refuse(call, Outcome.BLOCKED, exc.reason)
            raise
        return call

    def _check_secrets(self, call: _Call, texts: Sequence[str]) -> None:
        """No secret reaches a prompt (REQ-4.22-07): a call that would send one is refused."""
        if any(secret in text for secret in self._secrets for text in texts):
            self._refuse(call, Outcome.BLOCKED, "secret_in_prompt")
            raise PolicyBlockedError(
                "secret_in_prompt", f"route {call.route_name!r}: a secret is in the prompt"
            )

    def _check_budget(self, call: _Call, characters: int, max_output_tokens: int) -> None:
        try:
            self.spend_cap.check(
                call.route.model, estimate_prompt_tokens(characters), max_output_tokens
            )
        except BudgetExceededError:
            self._refuse(call, Outcome.OVER_BUDGET, "spend_cap")
            raise

    def _send[X](self, call: _Call, request: Callable[[], X]) -> X:
        """Send one request, retrying it once after a recoverable failure (REQ-4.22-04).
        Anything else, such as an invalid request, is not retried (REQ-4.22-05)."""
        tries = 0
        while True:
            started = time.perf_counter()
            try:
                out = request()
            except GatewayError as exc:
                self._account(call, started)
                if isinstance(exc, ProviderError) and exc.retryable and tries < self.retries:
                    tries += 1
                    continue
                self._finish(call, Outcome.ERROR, type(exc).__name__)
                raise
            except Exception as exc:
                self._account(call, started)
                self._finish(call, Outcome.ERROR, type(exc).__name__)
                raise ProviderError(f"{call.adapter.name}: {type(exc).__name__}") from exc
            self._account(call, started)
            return out

    @staticmethod
    def _account(call: _Call, started: float) -> None:
        call.attempts += 1
        call.latency_ms += (time.perf_counter() - started) * 1000

    def _complete(
        self,
        call: _Call,
        messages: Sequence[Message],
        params: GenerationParams,
        schema: dict[str, Any] | None,
    ) -> Completion:
        self._check_secrets(call, [m.content for m in messages])
        if call.hosted:
            characters = sum(len(m.content) for m in messages)
            if schema is not None:
                characters += len(json.dumps(schema))
            self._check_budget(call, characters, params.max_tokens)
        completion = self._send(
            call, lambda: call.adapter.complete(call.route.model, messages, params, schema)
        )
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

    def _refuse(self, call: _Call, outcome: Outcome, reason: str) -> None:
        record = call.record(outcome, reason)
        if self._audit is not None:
            self._audit.blocked(record)
        self._report_record(call.ctx, record)

    def _finish(self, call: _Call, outcome: Outcome, reason: str | None = None) -> CallRecord:
        record = call.record(outcome, reason)
        self._report_record(call.ctx, record)
        return record

    def _report_record(self, ctx: CallContext, record: CallRecord) -> None:
        for sink in self._usage_sinks:
            sink.record(record)
        if ctx.usage is not None:
            ctx.usage.record(record)
