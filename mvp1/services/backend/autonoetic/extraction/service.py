"""Extraction consumer of ``document_version.parsed`` (MVP1 4).

1. Read the version's chunks and the user's identity (one transaction), and open a run.
2. Call the model through the gateway, outside any transaction (``engine.extract``).
3. In one transaction: store evidence, entity mentions, proposals (accepted, pending or
   rejected, with reasons), facts through the world-state service, commitments, run statistics
   and an ``extraction.proposed`` event. A document deleted meanwhile gets nothing.

Idempotent: a version already extracted by the same model and prompt version is skipped.
Low-confidence claims, every commitment and every goal wait for the user's confirmation.
"""

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import CommitmentStatus, DataClass
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.extraction import (
    AVOID_QUALIFIER,
    ClaimProposal,
    CommitmentProposal,
    EntityMentionProposal,
    EntityType,
    EvidenceSpan,
    ExtractionTask,
    Extractor,
    GoalProposal,
    Predicate,
    preference_of,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic.commitments.owner import (
    OWN_LIST_CONFIDENCE,
    OWNER_CONFIDENCE_MIN,
    begins_with,
    own_list_item,
    speaker_promise,
)
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    AgentRun,
    ChunkRow,
    DocumentVersion,
    Evidence,
    ExtractionProposalRow,
    ExtractionRun,
    Source,
    SourceItem,
    User,
)
from autonoetic.db.outbox import add_event
from autonoetic.email.origin import OriginRange, canonical_from_chunks, origin_at, origin_ranges
from autonoetic.extraction.anchor import EVENT_PREDICATES, anchored, event_key, when_predicate
from autonoetic.extraction.commitments import COMMITMENTS_PROMPT_ID
from autonoetic.extraction.draft import DocumentKind
from autonoetic.extraction.engine import (
    BATCH_TOKENS,
    GLEANING_PASSES,
    ROUTE,
    ExtractionInput,
    ExtractionOutcome,
    extract,
)
from autonoetic.extraction.preferences import PREFERENCE_PREDICATE_SET, avoids
from autonoetic.extraction.prompt import (
    EMAIL_SECTION_ID,
    PROMPT_ID,
    PROMPT_VERSION,
    VALUE_PROMPT_ID,
    VALUE_PROMPT_VERSION,
)
from autonoetic.extraction.relations import RELATIONS_PROMPT_ID
from autonoetic.extraction.verify import BatchVerification, ChunkText, Span
from autonoetic.identity.mentions import Origin, SourceType, make_mention
from autonoetic.identity.normalize import name_block_key, normalize_email
from autonoetic.identity.resolver import resolve_mention
from autonoetic.llm_gateway import CallContext, LlmGateway, Outcome
from autonoetic.memory.commitments import upsert_commitment
from autonoetic.memory.entities import project_by_code, resolve_entity, self_entity
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunSpec, RunUsage, Steps, finish_run, start_run
from autonoetic.safety.injection import injected_spans
from autonoetic.world_state import (
    ClaimInput,
    ClaimSuppressedError,
    apply_claim,
    supersede_missing,
)
from autonoetic.world_state.authority import (
    AUTHORITATIVE,
    Grant,
    authority_map,
    authority_tag_of,
    resolve_authority,
)

# The extraction rules below; part of the configuration version. 4.2: URL, course-code and
# duration complements (REQ-4.7-01) and preference polarity (REQ-4.7-02).
RULES_VERSION = "mvp1-4.2"
CONFIRM_BELOW = 0.6  # claims under this confidence wait for the user
AUTHORITY_BY_KIND: dict[DocumentKind, tuple[str, float]] = {
    DocumentKind.OFFICIAL: ("authoritative_issuer", 0.95),
    DocumentKind.RECORD: ("system_of_record", 0.95),
    DocumentKind.PARTICIPANT: ("direct_participant", 0.8),
    DocumentKind.PERSONAL: ("user_explicit", 0.9),
    DocumentKind.HEARSAY: ("informal_third_party", 0.5),
}
HEARSAY = ("informal_third_party", 0.5)
# MVP2 2: statements take their authority from the authority map (world_state/authority.py),
# whose v1 gives every document kind the values above, so MVP 1's configuration version and
# numbers stay as recorded; a later map version is added to the configuration version.
MVP1_AUTHORITY = "authority-map-v1"
LIMITS = {"batch_tokens": BATCH_TOKENS, "gleaning_passes": GLEANING_PASSES}


def extraction_config(
    model_key: str,
    prompt_version: str = PROMPT_VERSION,
    steps: frozenset[str] = frozenset(),
    value_pass: bool = False,
    email_section: str = "off",
    relations: str = "off",
    commitments: str = "1",
) -> tuple[str, dict[str, Any]]:
    """The configuration version of an extraction run (QUAL-06). The deterministic steps
    (AUTONOETIC_EXTRACTION_STEPS) are recorded when any is on; with none the version is the
    one MVP 1 recorded. The email section is recorded only when an email's run used it, and
    the relation prompt and commitments v2 (with its owner threshold) only when they are on."""
    config: dict[str, Any] = {
        "rules_version": RULES_VERSION,
        "prompts": {PROMPT_ID: prompt_version},
        "models": {ROUTE: model_key},
        "thresholds": {
            "confirm_below": CONFIRM_BELOW,
            "authority": {k.value: list(v) for k, v in AUTHORITY_BY_KIND.items()},
            "hearsay": list(HEARSAY),
        },
        "limits": LIMITS,
    }
    if (amap := authority_map()).version != MVP1_AUTHORITY:
        config["thresholds"]["authority_map"] = amap.version
    if steps:
        config["steps"] = sorted(steps)
    if value_pass:
        config["prompts"][VALUE_PROMPT_ID] = VALUE_PROMPT_VERSION
    if email_section != "off":
        config["prompts"][EMAIL_SECTION_ID] = email_section
    if relations != "off":
        config["prompts"][RELATIONS_PROMPT_ID] = relations
    if commitments != "1":
        config["prompts"][COMMITMENTS_PROMPT_ID] = commitments
        config["thresholds"]["owner_confidence_min"] = OWNER_CONFIDENCE_MIN
    return config_version("memory_extraction", config)


class ExtractionRetryError(Exception):
    """Every batch failed at the provider: raised so the delivery is retried."""


@dataclass(frozen=True)
class ExtractOutcome:
    status: str  # succeeded | partial | failed | skipped
    run_id: UUID | None = None
    accepted: int = 0
    pending: int = 0
    rejected: int = 0
    error_code: str | None = None


@dataclass(frozen=True)
class _Context:
    user_id: UUID
    item_id: UUID
    version_id: UUID
    version_no: int
    anchor: datetime
    timezone: str
    origin_fingerprint: str
    sensitivity: str
    data_class: str
    default_authority: str
    default_reliability: float
    authority_tag: str | None = None  # the user's tag on the upload or the Drive file
    # Email: the origin of each part of the text (own text, forwarded blocks), MVP2 2.
    origins: tuple[OriginRange, ...] = ()


def _authority(
    ctx: _Context, document_kind: Any, predicate: Predicate | None, hearsay: bool
) -> tuple[str, float]:
    decided = resolve_authority(
        authority_map(),
        predicate=predicate,
        document_kind=document_kind.value if document_kind is not None else None,
        authority_tag=ctx.authority_tag,
        hearsay=hearsay,
        default=Grant(ctx.default_authority, ctx.default_reliability),
    )
    return decided.authority, decided.reliability


def _model_key(gateway: LlmGateway) -> str:
    route = gateway.routes[ROUTE]
    return f"{route.adapter}/{route.model}"


def _excerpt_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _evidence(
    session: Session, ctx: _Context, span: Span, authority: str, reliability: float, now: datetime
) -> UUID:
    found = session.scalar(
        select(Evidence.id).where(
            Evidence.chunk_id == span.chunk_id,
            Evidence.span_start == span.start,
            Evidence.span_end == span.end,
        )
    )
    if found is not None:
        return found
    evidence = Evidence(
        id=uuid7(now),
        user_id=ctx.user_id,
        source_item_id=ctx.item_id,
        document_version_id=ctx.version_id,
        chunk_id=span.chunk_id,
        span_start=span.start,
        span_end=span.end,
        doc_start=span.doc_start,
        doc_end=span.doc_end,
        excerpt_hash=_excerpt_hash(span.text),
        evidence_time=ctx.anchor,
        observed_at=now,
        source_authority=authority,
        source_reliability=reliability,
        origin_fingerprint=origin_at(ctx.origins, span.doc_start, ctx.origin_fingerprint),
        sensitivity=ctx.sensitivity,
        data_class=ctx.data_class,
    )
    session.add(evidence)
    session.flush()
    return evidence.id


def _contract_span(span: Span) -> EvidenceSpan:
    return EvidenceSpan(
        chunk_id=span.chunk_id, char_start=span.start, char_end=span.end, quote=span.text
    )


def _span_json(span: Span) -> dict[str, Any]:
    return {
        "chunk_id": str(span.chunk_id),
        "start": span.start,
        "end": span.end,
        "doc_start": span.doc_start,
        "doc_end": span.doc_end,
    }


def _proposal(
    session: Session,
    ctx: _Context,
    run_id: UUID,
    kind: str,
    payload: dict[str, Any],
    now: datetime,
    *,
    status: str,
    evidence_id: UUID | None = None,
    confidence: float | None = None,
    needs_confirmation: bool = False,
    decided_by: str | None = None,
    reject_reason: str | None = None,
    entity_id: UUID | None = None,
    fact_version_id: UUID | None = None,
    commitment_id: UUID | None = None,
) -> None:
    session.add(
        ExtractionProposalRow(
            id=uuid7(now),
            user_id=ctx.user_id,
            extraction_run_id=run_id,
            kind=kind,
            payload=payload,
            evidence_id=evidence_id,
            confidence=confidence,
            status=status,
            needs_confirmation=needs_confirmation,
            decided_by=decided_by,
            reject_reason=reject_reason,
            entity_id=entity_id,
            fact_version_id=fact_version_id,
            commitment_id=commitment_id,
            created_at=now,
            decided_at=now if status in ("accepted", "rejected") else None,
        )
    )


def _identifiers(name: str, email: str | None) -> frozenset[str]:
    found = {f"name:{key}"} if (key := name_block_key(name)) else set()
    address = normalize_email(email)
    if address:
        found.add(f"email:{address}")
    return frozenset(found)


def _own_text_sender(session: Session, ctx: _Context, offset: int) -> UUID | None:
    """The person who sent this email, when ``offset`` is in the message's own text (not a
    forwarded block) and the message has exactly one sender that is a person's own mailbox."""
    if not ctx.origins or any(o.forwarded and o.start <= offset < o.end for o in ctx.origins):
        return None
    senders = session.scalars(
        text(
            "SELECT DISTINCT entity_canonical_id(a.entity_id) FROM entity_aliases a"
            " WHERE a.source_item_id = :item AND a.origin = 'observation'"
            " AND a.role = 'sender' AND NOT a.is_role_account"
        ),
        {"item": ctx.item_id},
    ).all()
    return senders[0] if len(senders) == 1 else None


def _persist_batch(
    session: Session,
    ctx: _Context,
    run: ExtractionRun,
    batch: BatchVerification,
    now: datetime,
    named: set[UUID] | None = None,
) -> tuple[int, int, int]:
    """``named``: the projects the document's earlier batches named; this batch's are added, so
    "the document names one project" holds for the whole document, not one 2,500-token batch."""
    accepted = pending = rejected = 0
    authority, reliability = _authority(ctx, batch.document_kind, None, False)
    entities: dict[str, UUID] = {}
    people = {
        m.ref: _identifiers(m.name, m.email)
        for m in batch.entities
        if m.entity_type.value == "person" and not m.is_self
    }
    for mention in batch.entities:
        evidence_id = _evidence(session, ctx, mention.span, authority, reliability, now)
        if mention.entity_type.value == "person":
            # People go through identity resolution (MVP2 1): an extracted name never merges
            # with anyone on its own; the same name again in this item is the same mention.
            resolution = resolve_mention(
                session,
                ctx.user_id,
                make_mention(
                    source_type=SourceType.EXTRACTION,
                    origin=Origin.EXTRACTION,
                    name=mention.name,
                    email=mention.email,
                    observed_at=ctx.anchor,
                    source_item_id=ctx.item_id,
                    evidence_id=evidence_id,
                    role="mentioned",
                    is_self=mention.is_self,
                ),
                now,
                co_mentions=frozenset().union(
                    *(ids for ref, ids in people.items() if ref != mention.ref)
                ),
            )
            if resolution is None:  # a person the user deleted is not learned again
                _proposal(
                    session,
                    ctx,
                    run.id,
                    "entity_mention",
                    {"span": _span_json(mention.span)},
                    now,
                    status="rejected",
                    evidence_id=evidence_id,
                    confidence=mention.confidence,
                    decided_by="rule",
                    reject_reason="deleted_person",
                )
                rejected += 1
                continue
            entity_id = resolution.entity_id
        else:
            entity_id = resolve_entity(
                session,
                ctx.user_id,
                name=mention.name,
                entity_type=mention.entity_type.value,
                email=mention.email,
                is_self=mention.is_self,
                now=now,
            ).id
        entities[mention.ref] = entity_id
        mention_contract = EntityMentionProposal(
            mention_ref=mention.ref,
            text=mention.name,
            entity_type=mention.entity_type,
            email=mention.email,
            is_self=mention.is_self,
            confidence=mention.confidence,
            evidence=[_contract_span(mention.span)],
        )
        _proposal(
            session,
            ctx,
            run.id,
            "entity_mention",
            {
                "proposal": mention_contract.model_dump(mode="json"),
                "span": _span_json(mention.span),
            },
            now,
            status="accepted",
            evidence_id=evidence_id,
            confidence=mention.confidence,
            decided_by="rule",
            entity_id=entity_id,
        )
        accepted += 1

    mentions = {m.ref: m for m in batch.entities}
    projects = {
        entities[m.ref]
        for m in batch.entities
        if m.entity_type == EntityType.PROJECT and m.ref in entities
    }
    if named is not None:
        named |= projects
        projects = set(named)
    for claim in batch.claims:
        refs = [claim.subject_ref] + ([claim.object_ref] if claim.object_ref else [])
        if any(ref not in entities for ref in refs):
            _proposal(
                session,
                ctx,
                run.id,
                "claim",
                {"subject_ref": claim.subject_ref, "predicate": claim.predicate.value},
                now,
                status="rejected",
                confidence=claim.confidence,
                decided_by="rule",
                reject_reason="deleted_person",
            )
            rejected += 1
            continue
        if claim.object_ref and entities[claim.object_ref] == entities[claim.subject_ref]:
            # "Grace Liu supervised_by Grace Liu": two mentions of one entity, or the model
            # naming the subject as its own object. A relation needs two entities (G2, E05).
            _proposal(
                session,
                ctx,
                run.id,
                "claim",
                {"subject_ref": claim.subject_ref, "predicate": claim.predicate.value},
                now,
                status="rejected",
                confidence=claim.confidence,
                decided_by="rule",
                reject_reason="self_relation",
            )
            rejected += 1
            continue
        claim_authority, claim_reliability = _authority(
            ctx, batch.document_kind, claim.predicate, claim.hearsay
        )
        evidence_id = _evidence(
            session, ctx, claim.evidence, claim_authority, claim_reliability, now
        )
        subject_id, qualifier = entities[claim.subject_ref], claim.qualifier_key
        about = mentions.get(claim.subject_ref)
        if about is not None:
            coded = (
                project_by_code(session, ctx.user_id, about.name)
                if len(projects) != 1 and claim.predicate in EVENT_PREDICATES
                else None
            )
            anchor = anchored(
                claim.predicate, about.entity_type, about.name, qualifier, projects, coded
            )
            if anchor is not None:
                subject_id, qualifier = anchor
        predicate = claim.predicate
        if predicate in EVENT_PREDICATES or predicate in (
            Predicate.PROJECT_STATUS,
            Predicate.MILESTONE_STATUS,
        ):
            qualifier = event_key(qualifier)
        predicate = when_predicate(
            session,
            ctx.user_id,
            subject_id,
            predicate,
            qualifier,
            claim.value.get("type") == "temporal",
        )
        value = dict(claim.value)
        if value.get("type") == "entity" and claim.object_ref:
            value["entity_id"] = str(entities[claim.object_ref])
            value.pop("ref", None)
        if claim.predicate in PREFERENCE_PREDICATE_SET:
            # A stated preference (REQ-4.7-02): prefers or avoids, from how the quote says it.
            qualifier = (
                AVOID_QUALIFIER if avoids(claim.evidence.text, claim.value_display) else None
            )
        claim_contract = ClaimProposal(
            subject_ref=claim.subject_ref,
            predicate=claim.predicate,
            object_ref=claim.object_ref,
            value_text=claim.value_display
            if claim.temporal is None and claim.object_ref is None
            else None,
            temporal=claim.temporal,
            qualifier=qualifier
            if claim.predicate in PREFERENCE_PREDICATE_SET
            else claim.qualifier_key,
            confidence=claim.confidence,
            evidence=[_contract_span(claim.evidence)],
            extractor=Extractor(claim.origin),
        )
        preference = preference_of(claim_contract)  # validates a preference's typed shape
        claim_input = ClaimInput(
            user_id=ctx.user_id,
            subject_entity_id=subject_id,
            predicate=predicate,
            qualifier_key=qualifier,
            value=value,
            value_display=claim.value_display,
            info_type="asserted_fact",
            evidence_ids=[evidence_id],
            evidence_time=ctx.anchor,
            source_item_id=ctx.item_id,
            version_no=ctx.version_no,
            source_authority=claim_authority,
            source_reliability=claim_reliability,
            confidence=claim.confidence,
            confidence_components=claim.components,
            sensitivity=ctx.sensitivity,
            timezone=ctx.timezone,
            extraction_run_id=run.id,
            authoritative_tag=ctx.authority_tag == AUTHORITATIVE,
        )
        payload = {
            "proposal": claim_contract.model_dump(mode="json"),
            **({"preference": preference.model_dump(mode="json")} if preference else {}),
            "claim_input": _claim_input_json(claim_input),
            "value_span": _span_json(claim.value_span),
        }
        if claim.confidence < CONFIRM_BELOW:
            _proposal(
                session,
                ctx,
                run.id,
                "claim",
                payload,
                now,
                status="pending",
                evidence_id=evidence_id,
                confidence=claim.confidence,
                needs_confirmation=True,
            )
            pending += 1
            continue
        try:
            applied = apply_claim(session, claim_input, now)
        except ClaimSuppressedError:
            _proposal(
                session,
                ctx,
                run.id,
                "claim",
                payload,
                now,
                status="rejected",
                evidence_id=evidence_id,
                confidence=claim.confidence,
                decided_by="rule",
                reject_reason="previously_deleted",
            )
            rejected += 1
            continue
        if applied.reason == "CORRECTION_CHALLENGED_BY_AUTHORITY":
            # Later authoritative evidence against the user's correction: ask the user.
            _proposal(
                session,
                ctx,
                run.id,
                "claim",
                {**payload, "reason": applied.reason, "clarification": True},
                now,
                status="pending",
                evidence_id=evidence_id,
                confidence=claim.confidence,
                needs_confirmation=True,
                fact_version_id=applied.version.id,
            )
            pending += 1
            continue
        _proposal(
            session,
            ctx,
            run.id,
            "claim",
            {**payload, "reason": applied.reason},
            now,
            status="accepted",
            evidence_id=evidence_id,
            confidence=claim.confidence,
            decided_by="world_state",
            fact_version_id=applied.version.id,
        )
        accepted += 1

    for commitment in batch.commitments:
        evidence_id = _evidence(session, ctx, commitment.evidence, authority, reliability, now)
        owner_id = entities.get(commitment.owner_ref) if commitment.owner_ref else None
        owner_confidence = commitment.owner_confidence
        counterparty_id = (
            entities.get(commitment.counterparty_ref) if commitment.counterparty_ref else None
        )
        owner_named = mentions.get(commitment.owner_ref) if commitment.owner_ref else None
        own_list = batch.document_kind == DocumentKind.PERSONAL and own_list_item(
            commitment.evidence.text
        )
        if own_list and owner_id is None:
            owner_id = self_entity(session, ctx.user_id, now).id
            owner_confidence = OWN_LIST_CONFIDENCE
        elif (
            own_list
            and owner_named is not None
            and not owner_named.is_self
            and not begins_with(commitment.evidence.text, owner_named.name)
        ):
            # "Send the charter to Dr. Ayesha Malik" on the user's list: the user acts, and the
            # person the model named is the one it is for (G4, DEV-01 and DEV-02 todo-list).
            counterparty_id = counterparty_id or owner_id
            owner_id = self_entity(session, ctx.user_id, now).id
            owner_confidence = OWN_LIST_CONFIDENCE
        elif owner_id is not None and speaker_promise(commitment.evidence.text):
            sender = _own_text_sender(session, ctx, commitment.evidence.doc_start)
            if sender is not None:
                owner_id = sender
        row = upsert_commitment(
            session,
            user_id=ctx.user_id,
            description=commitment.description,
            owner_entity_id=owner_id,
            counterparty_entity_id=counterparty_id,
            due=commitment.due,
            confidence=commitment.confidence,
            owner_confidence=owner_confidence,
            evidence_id=evidence_id,
            extraction_run_id=run.id,
            now=now,
            status=commitment.status,
        )
        contract_c = CommitmentProposal(
            description=commitment.description,
            owner_ref=commitment.owner_ref,
            counterparty_ref=commitment.counterparty_ref,
            due=commitment.due,
            owner_confidence=commitment.owner_confidence,
            confidence=commitment.confidence,
            evidence=[_contract_span(commitment.evidence)],
            status=CommitmentStatus(commitment.status),
        )
        confirmed = row.confirmation != "proposed"
        _proposal(
            session,
            ctx,
            run.id,
            "commitment",
            {
                "proposal": contract_c.model_dump(mode="json"),
                "span": _span_json(commitment.evidence),
            },
            now,
            status="accepted" if confirmed else "pending",
            evidence_id=evidence_id,
            confidence=commitment.confidence,
            needs_confirmation=not confirmed,
            decided_by="rule" if confirmed else None,
            commitment_id=row.id,
        )
        accepted += int(confirmed)
        pending += int(not confirmed)

    for goal in batch.goals:
        evidence_id = _evidence(session, ctx, goal.evidence, authority, reliability, now)
        contract_g = GoalProposal(
            description=goal.description,
            owner_ref=goal.owner_ref,
            target=goal.target,
            confidence=goal.confidence,
            evidence=[_contract_span(goal.evidence)],
        )
        goal_payload: dict[str, Any] = {
            "proposal": contract_g.model_dump(mode="json"),
            "span": _span_json(goal.evidence),
        }
        if goal.owner_ref:
            goal_payload["owner_entity_id"] = str(entities[goal.owner_ref])
        _proposal(
            session,
            ctx,
            run.id,
            "goal",
            goal_payload,
            now,
            status="pending",
            evidence_id=evidence_id,
            confidence=goal.confidence,
            needs_confirmation=True,
        )
        pending += 1

    for rejection in batch.rejections:
        _proposal(
            session,
            ctx,
            run.id,
            rejection.kind,
            {"draft": rejection.payload},
            now,
            status="rejected",
            decided_by="rule",
            reject_reason=rejection.reason,
        )
        rejected += 1
    return accepted, pending, rejected


def _claim_input_json(claim: ClaimInput) -> dict[str, Any]:
    return {
        "subject_entity_id": str(claim.subject_entity_id),
        "predicate": claim.predicate.value,
        "qualifier_key": claim.qualifier_key,
        "value": claim.value,
        "value_display": claim.value_display,
        "info_type": claim.info_type,
        "evidence_time": claim.evidence_time.isoformat(),
        "source_item_id": str(claim.source_item_id),
        "version_no": claim.version_no,
        "source_authority": claim.source_authority,
        "source_reliability": claim.source_reliability,
        "confidence": claim.confidence,
        "confidence_components": claim.confidence_components,
        "sensitivity": claim.sensitivity,
        "timezone": claim.timezone,
        "extraction_run_id": str(claim.extraction_run_id) if claim.extraction_run_id else None,
    }


def _record_usage(run: ExtractionRun, outcome: ExtractionOutcome) -> None:
    run.batches = len(outcome.batches)
    run.batches_failed = outcome.failed
    run.tokens_in = sum(r.input_tokens for r in outcome.usage)
    run.tokens_out = sum(r.output_tokens for r in outcome.usage)
    run.latency_ms = round(sum(r.latency_ms for r in outcome.usage), 3)
    run.cost_usd = sum(r.cost_usd for r in outcome.usage)
    run.repaired_calls = sum(1 for r in outcome.usage if r.outcome is Outcome.REPAIRED)
    run.invalid_calls = sum(1 for r in outcome.usage if r.outcome is Outcome.INVALID)
    run.model_revision = outcome.model_revision


def extract_document_version(
    engine: Engine,
    gateway: LlmGateway,
    *,
    user_id: UUID,
    document_version_id: UUID,
    now: datetime,
    injection_scan: str = "email",
    prompt_version: str = PROMPT_VERSION,
    extraction_steps: frozenset[str] = frozenset(),
    value_pass: bool = False,
    email_section: str = "off",
    relations: str = "off",
    commitments: str = "1",
) -> ExtractOutcome:
    """``injection_scan``: ``all`` checks every chunk for injected text, ``email`` only email
    chunks (the behaviour before the setting, AUTONOETIC_INJECTION_SCAN). ``email_section``:
    AUTONOETIC_EXTRACTION_EMAIL_SECTION, used for an email only. ``relations``:
    AUTONOETIC_EXTRACTION_RELATIONS; the relations are counted in the run's trace, not stored
    (MVP2 2 adds their tables). ``commitments``: AUTONOETIC_EXTRACTION_COMMITMENTS; with "2" a
    separate call gives each commitment's owner, ``owner_confidence`` and stated status, which
    R7's owner policy stores (``commitments.owner``: ``uncertain`` below its threshold)."""
    model_key = _model_key(gateway)
    route = gateway.routes[ROUTE]
    with tenant_transaction(engine, user_id) as session:
        version = session.get(DocumentVersion, document_version_id)
        # Extraction reads the parsed chunks; it does not wait for their embeddings, so it
        # does not depend on ``searchable`` (set by the projector, REQ-4.3-12).
        if version is None or version.parse_status not in ("parsed", "partial"):
            return ExtractOutcome("skipped")
        item = session.get(SourceItem, version.source_item_id)
        if item is None or item.status != "active":
            return ExtractOutcome("skipped")
        done = session.scalar(
            select(ExtractionRun.id).where(
                ExtractionRun.document_version_id == version.id,
                ExtractionRun.task == ExtractionTask.COMBINED.value,
                ExtractionRun.prompt_version == prompt_version,
                ExtractionRun.model_key == model_key,
                ExtractionRun.status.in_(("succeeded", "partial")),
            )
        )
        if done is not None:
            return ExtractOutcome("skipped", done)
        user = session.get(User, user_id)
        source = session.get(Source, item.source_id)
        if user is None or source is None:
            return ExtractOutcome("skipped")
        chunks = session.scalars(
            select(ChunkRow)
            .where(ChunkRow.document_version_id == version.id)
            .order_by(ChunkRow.ordinal)
        ).all()
        if not chunks:
            return ExtractOutcome("skipped")  # no text to read
        document = ExtractionInput(
            title=item.title,
            chunks=[
                ChunkText(
                    c.id,
                    f"C{c.ordinal + 1}",
                    c.text,
                    c.char_start,
                    c.token_count,
                    flagged=c.injection_rule is not None,
                    injected=tuple(injected_spans(c.text)) if injection_scan == "all" else (),
                )
                for c in chunks
            ],
            provenance="email" if any(c.provenance == "email" for c in chunks) else "document",
            anchor=version.created_at,
            timezone=user.timezone,
            user_name=user.display_name,
            user_email=str(user.email),
        )
        ctx = _Context(
            user_id=user_id,
            item_id=item.id,
            version_id=version.id,
            version_no=version.version_no,
            anchor=version.created_at,
            timezone=user.timezone,
            origin_fingerprint=item.origin_fingerprint,
            sensitivity=item.sensitivity,
            data_class=item.data_class,
            default_authority=source.default_authority,
            default_reliability=source.default_reliability,
            authority_tag=authority_tag_of(session, item),
            origins=origin_ranges(canonical_from_chunks([(c.char_start, c.text) for c in chunks]))
            if document.provenance == "email"
            else (),
        )
        usage = RunUsage()
        call = CallContext(
            data_class=DataClass(user.data_class),
            purpose="extraction",
            prompt_id=PROMPT_ID,
            prompt_version=prompt_version,
            user_id=user_id,
            usage=usage,
        )
        run_id = uuid7(now)
        used_section = email_section if document.provenance == "email" else "off"
        version_id, config = extraction_config(
            model_key,
            prompt_version,
            extraction_steps,
            value_pass,
            used_section,
            relations,
            commitments,
        )
        start_run(
            session,
            RunSpec(
                run_id=run_id,
                user_id=user_id,
                workflow="memory_extraction",
                trigger="system",
                config_version=version_id,
                config=config,
                limits=LIMITS,
            ),
            now,
        )
        session.add(
            ExtractionRun(
                id=run_id,
                user_id=user_id,
                document_version_id=version.id,
                task=ExtractionTask.COMBINED.value,
                route=ROUTE,
                adapter=route.adapter,
                model_key=model_key,
                prompt_id=PROMPT_ID,
                prompt_version=prompt_version,
                config_version=version_id,
                status="running",
                started_at=now,
            )
        )

    steps = Steps()
    started = time.perf_counter()
    with steps.step("extract"):
        outcome = extract(
            gateway,
            call,
            document,
            prompt_version=prompt_version,
            steps=extraction_steps,
            value_pass=value_pass,
            email_section=used_section,
            relations=relations,
            commitments=commitments,
        )

    with tenant_transaction(engine, user_id) as session:
        run = session.get(ExtractionRun, run_id)
        item = session.get(SourceItem, ctx.item_id)
        agent_run = session.get(AgentRun, run_id)
        if run is None or agent_run is None:
            return ExtractOutcome("skipped")
        _record_usage(run, outcome)
        run.finished_at = now
        tracked: AgentRun = agent_run

        def finish(status: str, error_code: str | None, proposals: dict[str, int]) -> None:
            finish_run(
                session,
                tracked,
                status=status,
                termination_reason=error_code,
                steps=steps.items,
                usage=usage,
                latency_ms=round((time.perf_counter() - started) * 1000, 3),
                trace={
                    "document_version_id": str(ctx.version_id),
                    "batches": len(outcome.batches),
                    "batches_failed": outcome.failed,
                    "proposals": proposals,
                    "relations": sum(
                        len(b.verification.relations)
                        for b in outcome.batches
                        if b.verification is not None
                    ),
                    "error_code": error_code,
                },
                now=now,
            )

        if item is None or item.status != "active":
            run.status, run.error_code = "failed", "item_deleted"
            finish("failed", "item_deleted", {})
            return ExtractOutcome("failed", run_id, error_code="item_deleted")
        accepted = pending = rejected = 0
        named: set[UUID] = set()
        for batch in outcome.batches:
            if batch.verification is not None:
                a, p, r = _persist_batch(session, ctx, run, batch.verification, now, named)
                accepted, pending, rejected = accepted + a, pending + p, rejected + r
        run.status = outcome.status
        run.error_code = outcome.error_code
        if outcome.status == "succeeded" and ctx.version_no > 1:
            # Only a complete extraction may retire what the new version no longer states.
            supersede_missing(session, item_id=ctx.item_id, version_no=ctx.version_no, now=now)
        run.proposals_accepted, run.proposals_pending, run.proposals_rejected = (
            accepted,
            pending,
            rejected,
        )
        run.proposals_total = accepted + pending + rejected
        with steps.step("persist"):
            session.flush()
        finish(
            run.status,
            run.error_code,
            {"accepted": accepted, "pending": pending, "rejected": rejected},
        )
        add_event(
            session,
            EventEnvelope.create(
                event_id=uuid7(now),
                event_type=EventType.EXTRACTION_PROPOSED,
                user_id=user_id,
                aggregate_type="extraction_run",
                aggregate_id=run_id,
                aggregate_version=1,
                occurred_at=now,
                payload={
                    "document_version_id": str(ctx.version_id),
                    "status": run.status,
                    "accepted": accepted,
                    "pending": pending,
                    "rejected": rejected,
                },
            ),
            created_at=now,
        )
    if outcome.status == "failed" and outcome.error_code == "provider_error":
        raise ExtractionRetryError("every extraction batch failed at the provider")
    return ExtractOutcome(run.status, run_id, accepted, pending, rejected, outcome.error_code)
