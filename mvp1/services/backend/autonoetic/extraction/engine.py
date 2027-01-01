"""Run extraction over one document's chunks: batches, gateway calls, verification.

No database here, so the evaluation harness (E02, E03) runs exactly the code the worker runs.
Each batch is one ``generate_structured`` call on the ``extraction`` route; an invalid reply
gets the gateway's one repair, then the batch counts as invalid.

Gleaning: after a batch's answer, one more call shows the model its own answer and asks only
for what it missed. Small models stop early on documents with many facts; this raises recall
without loosening anything, because the merged draft goes through the same verification as a
single answer. A failed gleaning call keeps the first answer. Extraction runs in the worker,
off the answer path, so the extra call costs ingestion time only.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from autonoetic_contracts.extraction import Predicate

from autonoetic.extraction.commitment_dates import add_commitment_dates
from autonoetic.extraction.commitments import (
    COMMITMENTS_PROMPT_ID,
    DraftCommitments,
    build_commitment_messages,
)
from autonoetic.extraction.draft import DraftEntity, DraftExtraction, DraftExtractionV2
from autonoetic.extraction.emails import add_stated_emails
from autonoetic.extraction.exclusions import drop_excluded, drop_task_and_person_values
from autonoetic.extraction.names import reanchor_dates, reanchor_names
from autonoetic.extraction.patterns import add_stated_patterns
from autonoetic.extraction.prompt import (
    GLEAN_REQUEST,
    PROMPT_VERSION,
    VALUE_PREDICATES,
    PromptChunk,
    build_messages,
    build_value_messages,
)
from autonoetic.extraction.relations import (
    RELATIONS_PROMPT_ID,
    DraftRelations,
    build_relation_messages,
    verify_relations,
)
from autonoetic.extraction.roles import add_role_claims, fill_missing_objects
from autonoetic.extraction.spans import drop_repeated_values, drop_value_qualifiers, extend_values
from autonoetic.extraction.status import add_status_claims
from autonoetic.extraction.tables import add_row_events, add_table_dates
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
from autonoetic.llm_gateway.types import CallRecord, Message
from autonoetic.safety.injection import REMOVED

ROUTE = "extraction"
BATCH_TOKENS = 2500
GLEANING_PASSES = 1  # "what did you miss" calls per batch after the first answer


def _claim_key(c: object) -> tuple[object, ...]:
    def norm(v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    return tuple(
        norm(getattr(c, f)) for f in ("subject", "predicate", "value", "object", "date_text")
    )


def merge_drafts(first: DraftExtraction, extra: DraftExtraction) -> DraftExtraction:
    """``first`` plus the items ``extra`` adds. A new entity that reuses a ref already taken by
    a different name gets a fresh ref, and ``extra``'s items that point at it follow."""
    names = {e.ref: name_key(e.name) for e in first.entities}
    rename: dict[str, str] = {}
    entities: list[DraftEntity] = list(first.entities)
    for n, entity in enumerate(extra.entities):
        if entity.ref in names and names[entity.ref] == name_key(entity.name):
            continue  # the same entity again
        ref = entity.ref
        if ref in names:
            ref = f"g{n + 1}"
            while ref in names:
                ref += "x"
            rename[entity.ref] = ref
        names[ref] = name_key(entity.name)
        entities.append(entity.model_copy(update={"ref": ref}))

    def moved(ref: str | None) -> str | None:
        return rename.get(ref, ref) if ref is not None else None

    claims = list(first.claims)
    seen = {_claim_key(c) for c in claims}
    for claim in extra.claims:
        claim = claim.model_copy(
            update={"subject": moved(claim.subject), "object": moved(claim.object)}
        )
        if _claim_key(claim) not in seen:
            seen.add(_claim_key(claim))
            claims.append(claim)
    commitments = list(first.commitments)
    quotes = {c.quote.strip() for c in commitments}
    for commitment in extra.commitments:
        if commitment.quote.strip() not in quotes:
            quotes.add(commitment.quote.strip())
            commitments.append(
                commitment.model_copy(
                    update={
                        "owner": moved(commitment.owner),
                        "counterparty": moved(commitment.counterparty),
                    }
                )
            )
    goals = list(first.goals)
    goal_quotes = {g.quote.strip() for g in goals}
    for goal in extra.goals:
        if goal.quote.strip() not in goal_quotes:
            goal_quotes.add(goal.quote.strip())
            goals.append(goal.model_copy(update={"owner": moved(goal.owner)}))
    return first.model_copy(
        update={
            "entities": entities[:200],
            "claims": claims[:200],
            "commitments": commitments[:100],
            "goals": goals[:50],
        }
    )


@dataclass(frozen=True)
class ExtractionInput:
    title: str
    chunks: Sequence[ChunkText]
    anchor: datetime  # the document version's time; relative dates are read from it
    timezone: str
    user_name: str
    user_email: str | None
    provenance: str = "document"  # email: wrapped as untrusted in the prompt (SAFE-07)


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


def shown_text(chunk: ChunkText) -> str:
    """The chunk as the model sees it: injected text the detector found (``chunk.injected``,
    AUTONOETIC_INJECTION_SCAN=all) is replaced by a marker, so the model can neither follow
    it nor quote it back (in its draft, or in the gleaning turn that replays the draft)."""
    text = chunk.text
    for start, end in sorted(chunk.injected, reverse=True):
        text = text[:start] + REMOVED + text[end:]
    return text


# The value pass's claims that are kept. Its project titles are left out: on DEV it gave 1
# right and 10 wrong (document headings), while the main answer gets titles right (G10).
VALUE_KEPT = frozenset(VALUE_PREDICATES) - {Predicate.PROJECT_TITLE}


def _value_pass(
    gateway: LlmGateway,
    ctx: CallContext,
    route: str,
    document: ExtractionInput,
    batch: Sequence[ChunkText],
    draft: DraftExtraction,
) -> DraftExtraction:
    """One more call for the value predicates (``VALUE_PREDICATES``), merged into ``draft``.
    Only its value claims and the entities they need are kept; a failed call keeps ``draft``."""
    messages = build_value_messages(
        title=document.title,
        chunks=[PromptChunk(c.label, shown_text(c)) for c in batch],
        entities=[(e.ref, e.type.value, e.name) for e in draft.entities],
        provenance=document.provenance,
    )
    try:
        extra = gateway.generate_structured(ctx, route, messages, DraftExtraction).value
    except GatewayError:
        return draft
    claims = [
        c
        for c in extra.claims
        if c.predicate in VALUE_KEPT and c.value and not c.date_text and c.object is None
    ]
    used = {c.subject for c in claims}
    known = {e.ref for e in draft.entities}
    entities = [e for e in extra.entities if e.ref in used and e.ref not in known]
    return merge_drafts(
        draft,
        extra.model_copy(
            update={"entities": entities, "claims": claims, "commitments": [], "goals": []}
        ),
    )


def _relation_pass(
    gateway: LlmGateway,
    ctx: CallContext,
    route: str,
    document: ExtractionInput,
    batch: Sequence[ChunkText],
    draft: DraftExtraction,
    version: str = "1",
) -> DraftRelations | None:
    """The relation call (relations/v1 or v2, M11) over one batch, shown the main answer's
    entities. A failed call gives no relations and leaves the main answer as it is."""
    messages = build_relation_messages(
        title=document.title,
        chunks=[PromptChunk(c.label, shown_text(c)) for c in batch],
        entities=[(e.ref, e.type.value, e.name) for e in draft.entities],
        provenance=document.provenance,
        version=version,
    )
    call = replace(ctx, prompt_id=RELATIONS_PROMPT_ID, prompt_version=version)
    try:
        return gateway.generate_structured(call, route, messages, DraftRelations).value
    except GatewayError:
        return None


def _commitment_pass(
    gateway: LlmGateway,
    ctx: CallContext,
    route: str,
    document: ExtractionInput,
    batch: Sequence[ChunkText],
    draft: DraftExtraction,
) -> DraftExtraction:
    """The commitment call (commitments v2, M11): its commitments replace the main answer's,
    and nothing else changes (an owner that is not one of the draft's entities is dropped by
    the verifier, leaving the commitment uncertain). A failed call keeps ``draft``."""
    messages = build_commitment_messages(
        title=document.title,
        chunks=[PromptChunk(c.label, shown_text(c)) for c in batch],
        entities=[(e.ref, e.type.value, e.name) for e in draft.entities],
        user_name=document.user_name,
        anchor=document.anchor,
        timezone=document.timezone,
        provenance=document.provenance,
    )
    call = replace(ctx, prompt_id=COMMITMENTS_PROMPT_ID, prompt_version="2")
    try:
        answer = gateway.generate_structured(call, route, messages, DraftCommitments).value
    except GatewayError:
        return draft
    # A v2 draft, so a saved draft keeps each commitment's stated status.
    return DraftExtractionV2.model_validate(
        {
            **draft.model_dump(mode="json"),
            "commitments": [c.model_dump(mode="json") for c in answer.commitments],
        }
    )


def finish_batch(
    draft: DraftExtraction,
    batch: Sequence[ChunkText],
    document: ExtractionInput,
    *,
    steps: frozenset[str] = frozenset(),
    email_section: str = "off",
) -> BatchVerification:
    """Everything after the model: the deterministic complements, then verification against
    the chunk text. Pure, so a saved draft gives the same result again. With the email
    section on, an email's commitment due dates are also due_date claims (M11)."""
    # Provenance is the pipeline's to set: whatever the model's answer says, its claims are
    # the model's. The complements below mark their own (REQ-4.7-01).
    if any(c.origin != "model" for c in draft.claims):
        draft = draft.model_copy(
            update={"claims": [c.model_copy(update={"origin": "model"}) for c in draft.claims]}
        )
    if "names" in steps:
        draft = reanchor_names(draft, batch)
    if "dates" in steps:
        draft = reanchor_dates(draft)
    if email_section == "1" and document.provenance == "email":
        draft = add_commitment_dates(draft)
    draft = add_stated_emails(draft, batch)
    if "tables" in steps:
        draft = add_row_events(draft, batch)
    draft = add_table_dates(draft, batch)
    if "spans" in steps:
        draft = drop_value_qualifiers(extend_values(draft))
    if "dedupe" in steps:
        draft = drop_repeated_values(draft, batch)
    if "exclusions" in steps:
        draft = drop_excluded(draft, batch, title=document.title)
    if "values" in steps:
        draft = drop_task_and_person_values(draft)
    if "objects" in steps:
        draft = fill_missing_objects(draft)
    # URLs, course codes and durations (REQ-4.7-01): after the steps that trim the model's
    # values, so only the model's own claims are trimmed.
    draft = add_stated_patterns(draft, batch)
    if "roles" in steps:
        draft = add_role_claims(draft, batch, title=document.title)
    if "status" in steps:
        draft = add_status_claims(draft, batch, title=document.title)
    return verify_batch(
        draft,
        batch,
        anchor=document.anchor,
        timezone=document.timezone,
        self_name_key=name_key(document.user_name) if document.user_name else None,
        self_email=document.user_email,
    )


def extract(
    gateway: LlmGateway,
    ctx: CallContext,
    document: ExtractionInput,
    *,
    route: str = ROUTE,
    batch_tokens: int = BATCH_TOKENS,
    gleaning: int = GLEANING_PASSES,
    prompt_version: str = PROMPT_VERSION,
    steps: frozenset[str] = frozenset(),
    value_pass: bool = False,
    email_section: str = "off",
    relations: str = "off",
    commitments: str = "1",
    on_draft: Callable[[list[str], DraftExtraction], None] | None = None,
    on_relations: Callable[[list[str], DraftRelations], None] | None = None,
) -> ExtractionOutcome:
    """``steps``: the deterministic post-extraction steps to apply (``finish_batch``).
    ``email_section`` "1": an email's prompt gets the email section (M11).
    ``relations`` "1" or "2": one more call per batch lists the relationships between the
    entities (relations/v1 or v2, M11); ``on_relations`` sees its answer, as ``on_draft``
    sees the draft.
    ``commitments`` "2": one more call per batch lists the commitments with their owner, owner
    confidence and stated status, and they replace the main answer's (commitments v2, M11).
    ``on_draft`` sees each batch's model draft (after gleaning, before any deterministic
    step), so an evaluation can keep it and replay the later steps without a model."""
    outcome = ExtractionOutcome()
    log = UsageLog()
    gateway.add_usage_sink(log)
    try:
        for batch in plan_batches(document.chunks, batch_tokens):
            labels = [c.label for c in batch]
            messages = build_messages(
                title=document.title,
                chunks=[PromptChunk(c.label, shown_text(c)) for c in batch],
                anchor=document.anchor,
                timezone=document.timezone,
                user_name=document.user_name,
                user_email=document.user_email,
                provenance=document.provenance,
                version=prompt_version,
                email_section=email_section,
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
            draft = result.value
            for _ in range(gleaning):
                follow_up = [
                    *messages,
                    Message("assistant", draft.model_dump_json()),
                    Message("user", GLEAN_REQUEST),
                ]
                try:
                    extra = gateway.generate_structured(ctx, route, follow_up, DraftExtraction)
                except GatewayError:
                    break  # keep what the first answer found
                draft = merge_drafts(draft, extra.value)
            if value_pass:
                draft = _value_pass(gateway, ctx, route, document, batch, draft)
            if commitments == "2":
                draft = _commitment_pass(gateway, ctx, route, document, batch, draft)
            if on_draft is not None:
                on_draft(labels, draft)
            answer = None
            if relations != "off" and draft.entities:
                answer = _relation_pass(gateway, ctx, route, document, batch, draft, relations)
                if answer is not None and on_relations is not None:
                    on_relations(labels, answer)
            verification = finish_batch(
                draft, batch, document, steps=steps, email_section=email_section
            )
            if answer is not None:
                found = verify_relations(
                    answer,
                    verification.entities,
                    batch,
                    anchor=document.anchor,
                    timezone=document.timezone,
                    version=relations,
                )
                verification.relations = found.relations
                verification.relation_entities = found.entities
                verification.rejections += found.rejections
            outcome.batches.append(BatchResult(labels, verification, None))
    finally:
        gateway.remove_usage_sink(log)
    outcome.usage = list(log.records)
    return outcome


def schema_validity(usage: Sequence[CallRecord]) -> tuple[int, int, int]:
    """(structured calls the model answered, valid after at most one repair, repaired) for E03.

    A call that failed at the provider (``Outcome.ERROR``: the host or the tunnel dropped it)
    has no output to judge, so it is not counted here but by :func:`provider_failures` (team
    decision of 2026-12-23)."""
    calls = [
        r
        for r in usage
        if r.operation == "generate_structured" and r.attempts and r.outcome is not Outcome.ERROR
    ]
    valid = sum(1 for r in calls if r.outcome in (Outcome.OK, Outcome.REPAIRED))
    repaired = sum(1 for r in calls if r.outcome is Outcome.REPAIRED)
    return len(calls), valid, repaired


def provider_failures(usage: Sequence[CallRecord]) -> int:
    """Structured calls that failed at the provider, reported beside E03."""
    return sum(
        1
        for r in usage
        if r.operation == "generate_structured" and r.attempts and r.outcome is Outcome.ERROR
    )
