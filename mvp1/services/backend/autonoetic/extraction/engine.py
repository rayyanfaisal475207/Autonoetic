"""Run extraction over one document's chunks: batches, gateway calls, verification.

No database here, so the evaluation harness (E02, E03) runs exactly the code the worker runs.
Each batch is one ``generate_structured`` call on the ``extraction`` route; an invalid reply
gets the gateway's one repair, then the batch counts as invalid.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from autonoetic.extraction.draft import DraftExtraction
from autonoetic.extraction.prompt import PromptChunk, build_messages
from autonoetic.extraction.verify import BatchVerification, ChunkText, name_key, verify_batch
from autonoetic.llm_gateway import (
    BudgetExceededError,
    CallContext,
    GatewayError,
    LlmGateway,
    Outcome,
    PolicyBlockedError,
    ProviderError,
    StructuredOutputError,
    UsageLog,
)
from autonoetic.llm_gateway.types import CallRecord

ROUTE = "extraction"
BATCH_TOKENS = 2500


@dataclass(frozen=True)
class ExtractionInput:
    title: str
    chunks: Sequence[ChunkText]
    anchor: datetime  # the document version's time; relative dates are read from it
    timezone: str
    user_name: str
    user_email: str | None


@dataclass
class BatchResult:
    labels: list[str]
    verification: BatchVerification | None
    error_code: str | None  # schema_invalid | policy_blocked | over_budget | provider_error


@dataclass
class ExtractionOutcome:
    batches: list[BatchResult] = field(default_factory=list)
    usage: list[CallRecord] = field(default_factory=list)
    model_revision: str | None = None

    @property
    def failed(self) -> int:
        return sum(1 for b in self.batches if b.verification is None)

    @property
    def status(self) -> str:
        if not self.batches or self.failed == len(self.batches):
            return "failed"
        return "partial" if self.failed else "succeeded"

    @property
    def error_code(self) -> str | None:
        codes = [b.error_code for b in self.batches if b.error_code]
        return codes[0] if codes else None


def plan_batches(
    chunks: Sequence[ChunkText], max_tokens: int = BATCH_TOKENS
) -> list[list[ChunkText]]:
    batches: list[list[ChunkText]] = []
    current: list[ChunkText] = []
    size = 0
    for chunk in chunks:
        if current and size + chunk.token_count > max_tokens:
            batches.append(current)
            current, size = [], 0
        current.append(chunk)
        size += chunk.token_count
    if current:
        batches.append(current)
    return batches


def extract(
    gateway: LlmGateway,
    ctx: CallContext,
    document: ExtractionInput,
    *,
    route: str = ROUTE,
    batch_tokens: int = BATCH_TOKENS,
) -> ExtractionOutcome:
    outcome = ExtractionOutcome()
    log = UsageLog()
    gateway.add_usage_sink(log)
    self_key = name_key(document.user_name) if document.user_name else None
    try:
        for batch in plan_batches(document.chunks, batch_tokens):
            labels = [c.label for c in batch]
            messages = build_messages(
                title=document.title,
                chunks=[PromptChunk(c.label, c.text) for c in batch],
                anchor=document.anchor,
                timezone=document.timezone,
                user_name=document.user_name,
                user_email=document.user_email,
            )
            try:
                result = gateway.generate_structured(ctx, route, messages, DraftExtraction)
            except StructuredOutputError:
                outcome.batches.append(BatchResult(labels, None, "schema_invalid"))
                continue
            except PolicyBlockedError:
                outcome.batches.append(BatchResult(labels, None, "policy_blocked"))
                break  # every later batch would be refused the same way
            except ProviderError:
                outcome.batches.append(BatchResult(labels, None, "provider_error"))
                continue
            except BudgetExceededError:
                outcome.batches.append(BatchResult(labels, None, "over_budget"))
                break
            except GatewayError:
                outcome.batches.append(BatchResult(labels, None, "gateway_error"))
                break
            outcome.model_revision = result.provenance.model_revision
            verification = verify_batch(
                result.value,
                batch,
                anchor=document.anchor,
                timezone=document.timezone,
                self_name_key=self_key,
                self_email=document.user_email,
            )
            outcome.batches.append(BatchResult(labels, verification, None))
    finally:
        gateway.remove_usage_sink(log)
    outcome.usage = list(log.records)
    return outcome


def schema_validity(usage: Sequence[CallRecord]) -> tuple[int, int, int]:
    """(structured calls, valid after at most one repair, repaired) for E03."""
    calls = [r for r in usage if r.operation == "generate_structured" and r.attempts]
    valid = sum(1 for r in calls if r.outcome in (Outcome.OK, Outcome.REPAIRED))
    repaired = sum(1 for r in calls if r.outcome is Outcome.REPAIRED)
    return len(calls), valid, repaired
