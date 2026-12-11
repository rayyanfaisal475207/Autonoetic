"""The answer pipeline (Orchestrator → Memory Agent → Evidence Service, A4) as typed steps.

    plan_query → retrieve (by condition) → revalidate → fuse → package → sufficiency
      → generate → grounding check → regenerate once → keep supported claims or abstain

Conditions (implementation plan, "Experimental design"); every one uses the same model route,
prompt and output schema, and every retrieved item is revalidated:

| Condition | Retrieval |
|---|---|
| A, stateless | none; the answer is not grounding-checked (it is the baseline) |
| B, conventional RAG | semantic chunks only, every version (no time or currency filter) |
| B′, recency | chunks of the most recently added documents |
| C, Autonoetic reactive | keyword + semantic chunks, facts and calendar events, current (or as of
  the past for history questions), fused, with sufficiency and grounding |

Nothing is answered without evidence in B, B′ and C: an insufficient package abstains.
"""

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from sqlalchemy import Engine

from autonoetic.answers import evidence as sufficiency_judge
from autonoetic.answers import grounding as grounding_judge
from autonoetic.answers.evidence import EvidencePackage, build_package, judge_sufficiency
from autonoetic.answers.generate import PROMPT_ID, PROMPT_VERSION, AnswerClaim, generate
from autonoetic.answers.grounding import ClaimCheck, check_claims
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import CallContext, GatewayError, LlmGateway
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore
from autonoetic.retrieval.query import QueryPlan, plan_query
from autonoetic.retrieval.retrievers import (
    Candidate,
    fact_sources,
    fuse,
    hydrate_chunks,
    keyword_chunks,
    recency_chunks,
    revalidate,
    semantic_chunks,
    structured_events,
    structured_facts,
)
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunUsage, Steps

PACKAGE_LIMIT = 10
GROUNDING_RETRIES = 1  # one regeneration with feedback when a claim is unsupported
LIMITS = {"package_limit": PACKAGE_LIMIT, "grounding_retries": GROUNDING_RETRIES}
ROUTES = ("answer", "judge")


def answer_config(
    gateway: LlmGateway, options: "AnswerOptions | None" = None
) -> tuple[str, dict[str, Any]]:
    """The configuration version of an answer run (QUAL-06): models and their settings,
    prompts, limits and the pipeline options. The condition is recorded on the run itself."""
    options = options or AnswerOptions()
    routes = {name: gateway.routes[name] for name in ROUTES}
    return config_version(
        "cross_source_qa",
        {
            "prompts": prompt_versions(options),
            "models": {name: f"{r.adapter}/{r.model}" for name, r in routes.items()},
            "params": {name: r.params.as_dict() for name, r in routes.items()},
            "limits": LIMITS,
            "options": options.as_dict(),
        },
    )


def prompt_versions(options: "AnswerOptions") -> dict[str, str]:
    return {
        PROMPT_ID: options.prompt_version,
        sufficiency_judge.JUDGE_PROMPT_ID: sufficiency_judge.JUDGE_PROMPT_VERSION,
        grounding_judge.JUDGE_PROMPT_ID: options.judge_prompt_version,
    }


class Condition(StrEnum):
    A = "A"
    B = "B"
    B_PRIME = "B_prime"
    C = "C"


@dataclass(frozen=True)
class Citation:
    claim_index: int
    kind: str
    ref: UUID
    source_item_id: UUID | None


@dataclass
class AnswerResult:
    status: str  # answered | abstained | error
    text: str
    claims: list[AnswerClaim]
    citations: list[Citation]
    grounding: str  # pass | partial | not_checked
    reason_code: str | None
    package: EvidencePackage
    stages: list[str] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    steps: Steps = field(default_factory=Steps)  # timed steps of the run
    usage: RunUsage = field(default_factory=RunUsage)  # the run's model calls

    @property
    def retrieval_ms(self) -> float | None:
        """PERF-02: planning, retrieval and the evidence package (the ``retrieve`` step)."""
        return next((s["ms"] for s in self.steps.items if s["name"] == "retrieve"), None)


@dataclass(frozen=True)
class AnswerOptions:
    """Versioned behaviour of the answer pipeline (``Settings``: AUTONOETIC_ANSWER_PROMPT_VERSION,
    AUTONOETIC_GROUNDING_JUDGE_PROMPT_VERSION, AUTONOETIC_INJECTION_SCAN,
    AUTONOETIC_ANSWER_UNSUPPORTED_CLAIMS, AUTONOETIC_ANSWER_PAST_FILTER). Recorded in every run's
    configuration, so a result names the behaviour that produced it."""

    prompt_version: str = PROMPT_VERSION
    judge_prompt_version: str = grounding_judge.JUDGE_PROMPT_VERSION
    injection_scan: str = "all"  # "email": the detector checks email chunks only
    unsupported_claims: str = "drop"  # "regenerate": any unsupported claim regenerates
    past_filter: str = "2"

    @classmethod
    def from_settings(cls, settings: Any) -> "AnswerOptions":
        return cls(
            prompt_version=settings.answer_prompt_version,
            judge_prompt_version=settings.grounding_judge_prompt_version,
            injection_scan=settings.injection_scan,
            unsupported_claims=settings.answer_unsupported_claims,
            past_filter=settings.answer_past_filter,
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "injection_scan": self.injection_scan,
            "unsupported_claims": self.unsupported_claims,
            "past_filter": self.past_filter,
        }


@dataclass(frozen=True)
class AnswerDeps:
    engine: Engine
    gateway: LlmGateway
    vectors: VectorStore
    embedder: Embedder
    options: AnswerOptions = field(default_factory=AnswerOptions)


def retrieve(
    deps: AnswerDeps, user_id: UUID, plan: QueryPlan, condition: Condition
) -> list[Candidate]:
    if condition is Condition.A:
        return []
    with tenant_transaction(deps.engine, user_id) as session:
        if condition is Condition.B:
            lists = [semantic_chunks(deps.vectors, deps.embedder, user_id, plan, session=session)]
            history = True  # conventional RAG has no currency filter (permissions still apply)
        elif condition is Condition.B_PRIME:
            lists = [recency_chunks(session)]
            history = True
        else:
            lists = [
                structured_facts(session, plan),
                structured_events(session, plan),
                keyword_chunks(session, plan),
                semantic_chunks(deps.vectors, deps.embedder, user_id, plan, session=session),
            ]
            history = plan.include_history
        lists = [revalidate(session, ranked, plan, include_history=history) for ranked in lists]
        fused = fuse(lists, limit=PACKAGE_LIMIT)
        fused = hydrate_chunks(session, fused)
        return fact_sources(session, fused)


# A sentence about an earlier value. A question about the present does not ask for it, and a
# small model adds it even when told not to ("Previously, it was due on Tuesday 10 March").
_PAST = re.compile(
    r"\b(previously|originally|formerly|no longer|superseded|used to be|"
    r"was (?:first|originally|earlier) (?:due|scheduled|set|planned|held|listed)|"
    r"(?:was|has been|had been) (?:moved|rescheduled|changed|postponed) from|"
    r"the (?:earlier|previous|original|old) (?:date|time|value|plan|room|limit))\b",
    re.I,
)
# Past filter "2": a value someone corrected, updated, revised or replaced is an earlier value
# too ("its start date was corrected from Monday 20 April to ...").
_PAST_V2 = re.compile(
    _PAST.pattern
    + r"|\b(?:was|were|has been|have been|had been|is|got) (?:corrected|updated|revised"
    r"|amended|changed|replaced|moved|rescheduled|postponed|brought forward|pushed back)"
    r"(?: [^.]{0,40}?)? from\b"
    r"|\b(?:instead of|rather than|replac(?:es|ing)|correct(?:s|ing)) (?:the )?(?:earlier|previous"
    r"|original|old|initial)\b",
    re.I,
)
PAST_FILTERS = {"1": _PAST, "2": _PAST_V2}


def present_only(
    claims: list[AnswerClaim], *, include_history: bool, past_filter: str = "2"
) -> list[AnswerClaim]:
    """For a question about the present, leave out sentences about earlier values, unless
    that would leave nothing (then the claims stand as checked)."""
    if include_history:
        return claims
    past = PAST_FILTERS[past_filter]
    kept = [c for c in claims if not past.search(c.text)]
    return kept or claims


def _citations(claims: list[AnswerClaim], package: EvidencePackage) -> list[Citation]:
    items = package.by_label()
    out = []
    for index, claim in enumerate(claims):
        for label in claim.evidence:
            item = items.get(label)
            if item is not None:
                c = item.candidate
                out.append(Citation(index, c.kind, c.id, c.source_item_id))
    return out


def _feedback(checks: list[ClaimCheck]) -> str:
    failing = [f'- "{c.claim.text}" ({c.reason})' for c in checks if not c.supported]
    return (
        "These claims are not supported by the evidence they cite:\n"
        + "\n".join(failing)
        + "\nAnswer again: keep only what the evidence states, or abstain."
    )


def answer_question(
    deps: AnswerDeps,
    *,
    user_id: UUID,
    data_class: DataClass,
    timezone: str,
    question: str,
    condition: Condition,
    now: datetime,
) -> AnswerResult:
    started = time.perf_counter()
    options = deps.options
    past_filter = options.past_filter
    stages = ["retrieving"]
    steps, usage = Steps(), RunUsage()
    with steps.step("retrieve"):
        plan = plan_query(question, now=now, timezone=timezone)
        candidates = retrieve(deps, user_id, plan, condition)
        package = build_package(candidates, plan, redact_injections=options.injection_scan == "all")
    ctx = CallContext(
        data_class=data_class,
        purpose=f"answer:{condition.value}",
        prompt_id=PROMPT_ID,
        prompt_version=options.prompt_version,
        user_id=user_id,
        usage=usage,
    )
    # IDs and reason codes only (REQ-4.9-14): the question's words are counted, not kept.
    trace: dict[str, Any] = {
        "condition": condition.value,
        "plan": {
            "term_count": len(plan.terms),
            "include_history": plan.include_history,
            "dates": [d.isoformat() for d in plan.dates],
            "time_point": now.isoformat(),
        },
        "retrieved": [
            {
                "label": f"E{i + 1}",
                "kind": c.kind,
                "id": str(c.id),
                "retriever": c.retriever,
                "score": c.score,
            }
            for i, c in enumerate(candidates)
        ],
        "prompt": {"id": PROMPT_ID, "version": options.prompt_version},
    }

    def done(
        status: str, claims: list[AnswerClaim], grounding: str, reason: str | None
    ) -> AnswerResult:
        trace["status"], trace["reason_code"] = status, reason
        if status == "answered":
            claims = present_only(
                claims, include_history=plan.include_history, past_filter=past_filter
            )
        text = " ".join(c.text for c in claims)
        return AnswerResult(
            status,
            text,
            claims,
            _citations(claims, package),
            grounding,
            reason,
            package,
            stages,
            trace,
            round((time.perf_counter() - started) * 1000, 3),
            steps,
            usage,
        )

    if condition is not Condition.A:
        stages.append("checking_evidence")
        with steps.step("check_evidence"):
            package = judge_sufficiency(deps.gateway, ctx, package, question)
        trace["sufficiency"] = {
            "status": package.status,
            "reason": package.reason,
            "judged": package.judged,
        }
        if package.status != "sufficient":
            return done("abstained", [], "not_checked", package.reason)

    stages.append("generating")
    time_point = now.isoformat()
    try:
        with steps.step("generate"):
            draft = generate(
                deps.gateway,
                ctx,
                question,
                package,
                time_point=time_point,
                version=options.prompt_version,
            )
    except GatewayError as exc:
        return done("error", [], "not_checked", type(exc).__name__)
    if draft.abstain or not draft.claims:
        return done("abstained", [], "not_checked", draft.abstain_reason or "not_stated")
    # Off-question sentences about earlier values leave the draft before it is verified, so
    # grounding checks what will be shown.
    draft = draft.model_copy(
        update={
            "claims": present_only(
                draft.claims, include_history=plan.include_history, past_filter=past_filter
            )
        }
    )
    if condition is Condition.A:
        return done("answered", draft.claims, "not_checked", None)

    stages.append("verifying")
    with steps.step("verify"):
        checks = check_claims(
            deps.gateway,
            ctx,
            draft.claims,
            package,
            include_history=plan.include_history,
            question=question,
            version=options.judge_prompt_version,
        )
    trace["grounding_first"] = [c.reason or "supported" for c in checks]
    kept = [c.claim for c in checks if c.supported]
    if kept and len(kept) < len(checks) and options.unsupported_claims == "drop":
        # Unsupported claims are dropped, not rewritten: a regenerated draft tends to soften a
        # rejected claim ("the document says ...") rather than leave it out.
        return done("answered", kept, "partial", None)
    if not all(c.supported for c in checks):
        try:
            with steps.step("regenerate"):
                retry = generate(
                    deps.gateway,
                    ctx,
                    question,
                    package,
                    time_point=time_point,
                    feedback=_feedback(checks),
                    version=options.prompt_version,
                )
        except GatewayError:
            retry = None
        if retry is not None and not retry.abstain and retry.claims:
            retry_claims = present_only(
                retry.claims, include_history=plan.include_history, past_filter=past_filter
            )
            with steps.step("verify_again"):
                checks = check_claims(
                    deps.gateway,
                    ctx,
                    retry_claims,
                    package,
                    include_history=plan.include_history,
                    question=question,
                    version=options.judge_prompt_version,
                )
            trace["grounding_retry"] = [c.reason or "supported" for c in checks]
        supported = [c.claim for c in checks if c.supported]
        if not supported:
            return done("abstained", [], "not_checked", "unsupported")
        grounding = "pass" if len(supported) == len(checks) else "partial"
        return done("answered", supported, grounding, None)
    return done("answered", draft.claims, "pass", None)
