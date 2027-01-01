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
  the past for history questions), and the graph retriever from the entities the question
  names (MVP2 6), fused with RRF (k = 60), reordered by the user's relevance feedback for
  similar questions (MVP2 10) and grouped by origin, with sufficiency and grounding |

Nothing is answered without evidence in B, B′ and C: an insufficient package abstains.

Two parts of C can be switched off per request (:class:`Switches`, evaluation only): the graph
retriever (F13's C−graph) and temporal memory (C−temporal: no earlier values for history
questions and no staleness). Users always get both.
"""

import re
import time
from collections.abc import Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from autonoetic.answers import evidence as sufficiency_judge
from autonoetic.answers import grounding as grounding_judge
from autonoetic.answers.evidence import (
    SECOND_LOOK,
    EvidencePackage,
    build_package,
    earlier_value_found,
    judge_sufficiency,
)
from autonoetic.answers.generate import PROMPT_ID, PROMPT_VERSION, AnswerClaim, generate
from autonoetic.answers.grounding import ClaimCheck, check_claim, check_claims, judge_claims
from autonoetic.db.engine import tenant_transaction
from autonoetic.evidence.package import blocked_counts, disclosures, package_v2
from autonoetic.feedback.rerank import RerankInfo, rerank
from autonoetic.feedback.store import normalize_question
from autonoetic.llm_gateway import CallContext, GatewayError, LlmGateway
from autonoetic.llm_gateway.errors import ModelUnavailableError
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.vector_store import VectorStore
from autonoetic.retrieval.graph_retriever import GraphRetrieval, graph_retrieve
from autonoetic.retrieval.hints import entity_hints
from autonoetic.retrieval.independence import annotate
from autonoetic.retrieval.query import QueryPlan, plan_query, terms_of
from autonoetic.retrieval.retrievers import (
    Candidate,
    fact_sources,
    fuse,
    hydrate_chunks,
    keep_corrections,
    keyword_chunks,
    recency_chunks,
    revalidate,
    semantic_chunks,
    structured_commitments,
    structured_events,
    structured_facts,
    structured_goals,
)
from autonoetic.retrieval.slots import SLOT_HINTS, filled_by, missing
from autonoetic.retrieval.tiers import TierInfo, apply_tier_weight
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunUsage, Steps

PACKAGE_LIMIT = 10
GROUNDING_RETRIES = 1  # one regeneration with feedback when a claim is unsupported
LIMITS = {
    "package_limit": PACKAGE_LIMIT,
    "grounding_retries": GROUNDING_RETRIES,
    "judge_second_look": SECOND_LOOK,
}
ROUTES = ("answer", "judge")


def answer_config(
    gateway: LlmGateway,
    options: "AnswerOptions | None" = None,
    switches: "Switches | None" = None,
) -> tuple[str, dict[str, Any]]:
    """The configuration version of an answer run (QUAL-06): models and their settings,
    prompts, limits and the pipeline options. The condition is recorded on the run itself;
    an ablation (a part of C switched off, MVP2 6) is part of the configuration."""
    options = options or AnswerOptions()
    routes = {name: gateway.routes[name] for name in ROUTES}
    config: dict[str, Any] = {
        "prompts": prompt_versions(options),
        "models": {name: f"{r.adapter}/{r.model}" for name, r in routes.items()},
        "params": {name: r.params.as_dict() for name, r in routes.items()},
        "limits": LIMITS,
        "options": options.as_dict(),
    }
    if switches is not None and switches.ablation:
        config["switches"] = switches.as_dict()
    return config_version("cross_source_qa", config)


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
    # What the answer must disclose (MVP2 6): missing_access, stale, conflicting.
    disclosures: list[str] = field(default_factory=list)

    @property
    def retrieval_ms(self) -> float | None:
        """PERF-02: planning, retrieval and the evidence package (the ``retrieve`` step)."""
        return next((s["ms"] for s in self.steps.items if s["name"] == "retrieve"), None)


@dataclass(frozen=True)
class AnswerOptions:
    """Versioned behaviour of the answer pipeline (``Settings``: AUTONOETIC_ANSWER_PROMPT_VERSION,
    AUTONOETIC_GROUNDING_JUDGE_PROMPT_VERSION, AUTONOETIC_INJECTION_SCAN,
    AUTONOETIC_ANSWER_UNSUPPORTED_CLAIMS, AUTONOETIC_ANSWER_PAST_FILTER,
    AUTONOETIC_ANSWER_RELEASE, AUTONOETIC_ANSWER_SUFFICIENCY_JUDGE,
    AUTONOETIC_ANSWER_EVENT_BINDING, AUTONOETIC_ANSWER_ABSTAIN_RETRY,
    AUTONOETIC_RETRIEVAL_KEYWORD_RANK). Recorded in every run's configuration, so a result
    names the behaviour that produced it."""

    prompt_version: str = PROMPT_VERSION
    judge_prompt_version: str = grounding_judge.JUDGE_PROMPT_VERSION
    injection_scan: str = "all"  # every chunk is checked; "email": email chunks only
    unsupported_claims: str = "drop"  # "regenerate": any unsupported claim regenerates
    past_filter: str = "3"
    release: str = "batch"  # "first_claim": send the first grounded claim before the rest
    sufficiency_judge: str = "on"  # "off": the rules alone decide whether to generate
    event_binding: str = "dates"  # a "when" answer's date must be stated for its event; "off"
    abstain_retry: str = "judged"  # an abstention the judge contradicts is asked again; "off"
    keyword_rank: str = "cover"  # keyword chunks by ts_rank_cd; "idf": rarer terms weigh more

    @classmethod
    def from_settings(cls, settings: Any) -> "AnswerOptions":
        return cls(
            prompt_version=settings.answer_prompt_version,
            judge_prompt_version=settings.grounding_judge_prompt_version,
            injection_scan=settings.injection_scan,
            unsupported_claims=settings.answer_unsupported_claims,
            past_filter=settings.answer_past_filter,
            release=settings.answer_release,
            sufficiency_judge=settings.answer_sufficiency_judge,
            event_binding=settings.answer_event_binding,
            abstain_retry=settings.answer_abstain_retry,
            keyword_rank=settings.retrieval_keyword_rank,
        )

    def as_dict(self) -> dict[str, str]:
        out = {
            "injection_scan": self.injection_scan,
            "unsupported_claims": self.unsupported_claims,
            "past_filter": self.past_filter,
            "release": self.release,
            "sufficiency_judge": self.sufficiency_judge,
        }
        if self.event_binding != "off":
            # Recorded only when on, so the configuration version of every earlier run, made
            # before the option existed, stays the same.
            out["event_binding"] = self.event_binding
        if self.abstain_retry != "off":
            out["abstain_retry"] = self.abstain_retry
        if self.keyword_rank != "cover":
            out["keyword_rank"] = self.keyword_rank
        return out


@dataclass(frozen=True)
class AnswerDeps:
    engine: Engine
    gateway: LlmGateway
    vectors: VectorStore
    embedder: Embedder
    options: AnswerOptions = field(default_factory=AnswerOptions)
    graph: GraphRepository | None = None  # None or disabled: the PostgreSQL fallback walks


@dataclass(frozen=True)
class Switches:
    """Request-level parts of condition C (MVP2 6). Users always get both; the evaluation
    switches one off to run F13's ablations: C−graph (no graph retriever) and C−temporal
    (temporal memory off: a history question gets current values only, nothing is marked
    stale). Recorded in the trace, and in the run's configuration when one is off."""

    graph: bool = True
    temporal: bool = True

    @property
    def ablation(self) -> bool:
        return not (self.graph and self.temporal)

    def as_dict(self) -> dict[str, bool]:
        return {"graph": self.graph, "temporal": self.temporal}


@dataclass
class Retrieval:
    candidates: list[Candidate]
    retrievers: list[str]  # the retrievers that ran, in fusion order
    graph: GraphRetrieval | None = None  # None: the graph retriever did not run
    blocked: list[dict[str, Any]] = field(default_factory=list)  # refused, by access reason
    rerank: RerankInfo | None = None  # None: no feedback reranking (conditions A, B, B′)
    tiers: TierInfo | None = None  # None: no tier weight (conditions A, B, B′)
    # The targeted re-query for the question's missing slots (REQ-4.9-06): the slots it looked
    # for and how many items it added. None: it did not run (no slot was missing).
    requery: dict[str, Any] | None = None

    @property
    def flags(self) -> tuple[str, ...]:
        return self.graph.flags if self.graph is not None else ()


class TimedEmbedder:
    """Wraps the embedder to time the question's embedding (PERF-02 profiling)."""

    def __init__(self, inner: Embedder) -> None:
        self.inner = inner
        self.model_version = inner.model_version
        self.dimension = inner.dimension
        self.ms = 0.0

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        started = time.perf_counter()
        try:
            return self.inner.embed(texts)
        finally:
            self.ms += (time.perf_counter() - started) * 1000


class _EarlyEmbedding:
    """The question's embedding, started before the database retrievers run, so its round
    trip to the embedding server overlaps them (PERF-02). Other texts embed as usual."""

    def __init__(self, inner: Embedder, question: str, pool: ThreadPoolExecutor) -> None:
        self.inner = inner
        self.model_version = inner.model_version
        self.dimension = inner.dimension
        self.question = question
        self.future = pool.submit(inner.embed, [question])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if list(texts) == [self.question]:
            return self.future.result()
        return self.inner.embed(texts)


def retrieve(
    deps: AnswerDeps,
    user_id: UUID,
    plan: QueryPlan,
    condition: Condition,
    switches: Switches | None = None,
) -> Retrieval:
    switches = switches or Switches()
    if condition in (Condition.B, Condition.C):
        with ThreadPoolExecutor(max_workers=1) as pool:
            early = _EarlyEmbedding(deps.embedder, plan.question, pool)
            return _retrieve(replace(deps, embedder=early), user_id, plan, condition, switches)
    return _retrieve(deps, user_id, plan, condition, switches)


def _retrieve(
    deps: AnswerDeps, user_id: UUID, plan: QueryPlan, condition: Condition, switches: Switches
) -> Retrieval:
    if condition is Condition.A:
        return Retrieval([], [])
    graph: GraphRetrieval | None = None
    with tenant_transaction(deps.engine, user_id) as session:
        if condition is Condition.B:
            names = ["semantic"]
            lists = [semantic_chunks(deps.vectors, deps.embedder, user_id, plan, session=session)]
            history = True  # conventional RAG has no currency filter (permissions still apply)
        elif condition is Condition.B_PRIME:
            names = ["recency"]
            lists = [recency_chunks(session)]
            history = True
        else:
            history = plan.include_history
            names = ["structured"] * 4 + ["keyword", "semantic"]
            lists = [
                structured_facts(session, plan),
                structured_events(session, plan),
                structured_commitments(session, plan),  # REQ-4.9-03
                structured_goals(session, plan),
                keyword_chunks(session, plan, rank=deps.options.keyword_rank),
                semantic_chunks(deps.vectors, deps.embedder, user_id, plan, session=session),
            ]
            if switches.graph:
                graph = graph_retrieve(
                    session,
                    deps.graph,
                    user_id,
                    plan,
                    entity_hints(session, plan),
                    include_history=history,
                )
                if graph.ran:
                    names.append("graph")
                    lists.append(graph.candidates)
        dropped: set[tuple[str, UUID]] = set()
        lists = [
            revalidate(session, ranked, plan, include_history=history, dropped=dropped)
            for ranked in lists
        ]
        blocked = blocked_counts(session, dropped, include_history=history, now=plan.time_point)
        everything = fuse(lists, limit=sum(len(ranked) for ranked in lists))
        fused = keep_corrections(everything, plan, PACKAGE_LIMIT)
        fused = fact_sources(session, hydrate_chunks(session, fused))
        reranked: RerankInfo | None = None
        tiers: TierInfo | None = None
        if condition is Condition.C:
            # Feedback reorders the revalidated package, never changes what is in it (MVP2 10).
            # The question's embedding is the one semantic retrieval made (no second call).
            embedding = deps.embedder.embed([normalize_question(plan.question)])[0]
            fused, reranked = rerank(
                session, user_id, fused, embedding, deps.embedder.model_version
            )
            # Then the tier weight (MVP2 6): reorders the same package, never changes it.
            fused, tiers = apply_tier_weight(session, fused)
        requery: dict[str, Any] | None = None
        if condition is Condition.C and plan.slots:
            fused, requery = slot_requery(
                session,
                plan,
                fused,
                everything,
                include_history=history,
                rank=deps.options.keyword_rank,
            )
        fused = annotate(session, fused)
        if not switches.temporal:
            fused = [replace(c, meta={**c.meta, "stale": False}) for c in fused]
        return Retrieval(
            fused, list(dict.fromkeys(names)), graph, blocked, reranked, tiers, requery
        )


REQUERY_LIMIT = 3  # items one re-query may add after the package's own


def _relevant(candidate: Candidate, terms: set[str]) -> bool:
    """A structured item the question's words found, or a chunk sharing one of them."""
    return candidate.kind != "chunk" or bool(terms & set(terms_of(candidate.text)))


def filled_slots(candidates: Sequence[Candidate], plan: QueryPlan) -> set[str]:
    terms = set(plan.terms)
    out: set[str] = set()
    for c in candidates:
        if _relevant(c, terms):
            out |= filled_by(c.kind, c.text, c.meta)
    return out


def slot_requery(
    session: Session,
    plan: QueryPlan,
    package: list[Candidate],
    pool: Sequence[Candidate],
    *,
    include_history: bool,
    rank: str = "cover",
) -> tuple[list[Candidate], dict[str, Any] | None]:
    """One targeted re-query for the required slots no relevant item fills (REQ-4.9-06).

    It searches the question's words with the missing slots' own words added ("room", "venue"
    for a place) and, beside that, the candidates the package's limit left out. An item joins
    when it shares one of the question's own words and fills a missing slot, at most
    ``REQUERY_LIMIT`` of them, after the package's items: the package's order never changes,
    so nothing it held is ranked lower. Everything it adds is revalidated like the rest."""
    gaps = missing(plan.slots, filled_slots(package, plan))
    if not gaps:
        return package, None
    terms = set(plan.terms)
    hints = [w for slot in gaps for w in SLOT_HINTS[slot] if w not in terms]
    wider = replace(plan, terms=[*plan.terms, *hints])
    found = revalidate(
        session, keyword_chunks(session, wider, rank=rank), plan, include_history=include_history
    )
    have = {(c.kind, c.id) for c in package}
    fresh: list[Candidate] = []
    for candidate in [*pool, *found]:
        if (candidate.kind, candidate.id) not in have:
            have.add((candidate.kind, candidate.id))
            fresh.append(candidate)
    added: list[Candidate] = []
    for candidate in fact_sources(session, hydrate_chunks(session, fresh)):
        if len(added) >= REQUERY_LIMIT:
            break
        if not _relevant(candidate, terms):
            continue
        if set(gaps) & filled_by(candidate.kind, candidate.text, candidate.meta):
            added.append(candidate)
    start = len(package)
    out = [*package, *(replace(c, rank=start + i + 1) for i, c in enumerate(added))]
    return out, {"slots": list(gaps), "added": len(added)}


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
# Past filter "3": "2", and a sentence stating in the past what another states in the present
# (_earlier_beside_current). Opt-in (MVP 1's record configuration is "2").
PAST_FILTERS = {"1": _PAST, "2": _PAST_V2, "3": _PAST_V2}

# "BLP status is green ... BLP status was amber ...": the same subject and attribute, stated
# in the present by one sentence and in the past by another, is a value and its history.
_IS = re.compile(r"^\W*(?P<about>[^.]{3,60}?)\s+(?:is|are)\b", re.I)
_WAS = re.compile(r"^\W*(?P<about>[^.]{3,60}?)\s+(?:was|were)\b", re.I)


def _earlier_beside_current(claims: list[AnswerClaim]) -> set[int]:
    """Indexes of claims stating, in the past, what another claim states in the present."""
    present = {m["about"].casefold() for c in claims if (m := _IS.match(c.text))}
    return {
        i
        for i, c in enumerate(claims)
        if (m := _WAS.match(c.text)) and m["about"].casefold() in present
    }


def present_only(
    claims: list[AnswerClaim], *, include_history: bool, past_filter: str = "3"
) -> list[AnswerClaim]:
    """For a question about the present, leave out sentences about earlier values, unless
    that would leave nothing (then the claims stand as checked)."""
    if include_history:
        return claims
    past = PAST_FILTERS[past_filter]
    earlier = _earlier_beside_current(claims) if past_filter == "3" else set()
    kept = [c for i, c in enumerate(claims) if i not in earlier and not past.search(c.text)]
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


def _abstain_feedback(answering: list[str]) -> str:
    """Asked when the answer model abstained but the sufficiency judge named ``answering``."""
    labels = ", ".join(answering)
    return (
        f"You abstained, but a check of the evidence found that {labels} state the answer to "
        "this question. Read them again and answer from them, citing their labels. If they "
        "disagree, say so and name both values. If the question assumes something they "
        "contradict, correct it. Abstain only if none of them states what was asked."
    )


def _feedback(checks: list[ClaimCheck]) -> str:
    failing = [f'- "{c.claim.text}" ({c.reason})' for c in checks if not c.supported]
    return (
        "These claims are not supported by the evidence they cite:\n"
        + "\n".join(failing)
        + "\nAnswer again: keep only what the evidence states, or abstain."
    )


@dataclass(frozen=True)
class Released:
    """A claim sent before the run ends: it passed grounding, and with ``drop`` nothing
    decided later removes it, so it is claim ``index`` of the final answer."""

    index: int
    claim: AnswerClaim
    citations: list[Citation]
    stages: tuple[str, ...]  # the stages reached when it was sent


def answer_question(
    deps: AnswerDeps,
    *,
    user_id: UUID,
    data_class: DataClass,
    timezone: str,
    question: str,
    condition: Condition,
    now: datetime,
    switches: Switches | None = None,
    sources: Sequence[UUID] = (),
) -> AnswerResult:
    run = answer_run(
        deps,
        user_id=user_id,
        data_class=data_class,
        timezone=timezone,
        question=question,
        condition=condition,
        now=now,
        switches=switches,
        sources=sources,
    )
    while True:
        try:
            next(run)
        except StopIteration as stop:
            result: AnswerResult = stop.value
            return result


def answer_run(
    deps: AnswerDeps,
    *,
    user_id: UUID,
    data_class: DataClass,
    timezone: str,
    question: str,
    condition: Condition,
    now: datetime,
    switches: Switches | None = None,
    sources: Sequence[UUID] = (),
) -> Generator[Released, None, AnswerResult]:
    """The answer pipeline. It yields each claim it can send early (``release``
    "first_claim") and returns the result."""
    started = time.perf_counter()
    options = deps.options
    switches = switches or Switches()
    past_filter = options.past_filter
    stages = ["retrieving"]
    steps, usage = Steps(), RunUsage()
    embedder = TimedEmbedder(deps.embedder)
    with steps.step("retrieve"):
        plan = plan_query(question, now=now, timezone=timezone, sources=tuple(sources))
        if not switches.temporal:
            plan = replace(plan, include_history=False)  # C−temporal: current values only
        retrieval = retrieve(replace(deps, embedder=embedder), user_id, plan, condition, switches)
        candidates = retrieval.candidates
        package = build_package(candidates, plan, redact_injections=options.injection_scan == "all")
    if embedder.ms:
        steps.items[-1]["embed_ms"] = round(embedder.ms, 3)
    if retrieval.rerank is not None:
        steps.items[-1]["rerank_ms"] = retrieval.rerank.ms  # PERF-11: added by the reranker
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
            "purpose": plan.purpose,
            "slots": list(plan.slots),
            "sources": [str(s) for s in plan.sources],  # the user's source filter (IDs only)
        },
        "retrieved": [
            {
                "label": f"E{i + 1}",
                "kind": c.kind,
                "id": str(c.id),
                "retriever": c.retriever,
                "retrievers": list(c.meta.get("retrievers", [c.retriever])),
                "ranks": dict(c.meta.get("ranks", {})),
                "score": c.score,
                **(
                    {"tier": c.meta["tier"]["tier"], "tier_weight": c.meta["tier"]["weight"]}
                    if "tier" in c.meta
                    else {}
                ),
                "independence_group": c.meta.get("independence_group"),
            }
            for i, c in enumerate(candidates)
        ],
        "retrievers": retrieval.retrievers,
        "switches": switches.as_dict(),
        "prompt": {"id": PROMPT_ID, "version": options.prompt_version},
    }
    if retrieval.rerank is not None and retrieval.rerank.adjusted:
        trace["rerank"] = retrieval.rerank.trace()
    if retrieval.tiers is not None:
        trace["tier_weight"] = retrieval.tiers.trace()
    if retrieval.graph is not None and retrieval.graph.ran:
        trace["graph"] = {
            "source": retrieval.graph.source,
            "status": retrieval.graph.graph_status,
            "flags": list(retrieval.graph.flags),
            "hints": len(retrieval.graph.hints),
            "dropped": retrieval.graph.dropped,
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
        cited = [label for c in claims for label in c.evidence]
        disclosed = disclosures(package, cited, retrieval.blocked)
        trace["disclosures"] = disclosed
        trace["package"] = package_v2(
            package,
            package_id=uuid7(now),
            time_point=plan.time_point,
            retrievers=retrieval.retrievers,
            blocked=retrieval.blocked,
            flags=retrieval.flags,
            graph=trace.get("graph"),
        )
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
            disclosed,
        )

    if condition is not Condition.A:
        stages.append("checking_evidence")
        with steps.step("check_evidence", usage):
            by_rule = earlier_value_found(package, plan)
            if options.sufficiency_judge == "on" and not by_rule:
                package = judge_sufficiency(deps.gateway, ctx, package, question)
        trace["sufficiency"] = {
            "status": package.status,
            "reason": package.reason,
            "judged": package.judged,
            "earlier_value_found": by_rule,
            # Labels only, and how many things the judge said are missing: its words are about
            # the question, and a trace holds no question text (REQ-4.9-14).
            "judge_answering": package.judge_answering,
            "judge_missing": len(package.judge_missing),
            "judge_second_look": package.judge_second_look,
            # What the question asks for, filled or missing (REQ-4.9-06), and the re-query.
            "slots": {
                slot: ("filled" if label else "missing") for slot, label in package.slots.items()
            },
            "requery": retrieval.requery,
        }
        if not package.answerable:
            return done("abstained", [], "not_checked", package.reason)

    stages.append("generating")
    time_point = now.isoformat()
    try:
        with steps.step("generate", usage):
            draft = generate(
                deps.gateway,
                ctx,
                question,
                package,
                time_point=time_point,
                version=options.prompt_version,
            )
    except ModelUnavailableError:
        # Every step of the model chain failed (REQ-4.22-06): the answer abstains.
        return done("abstained", [], "not_checked", "model_unavailable")
    except GatewayError as exc:
        return done("error", [], "not_checked", type(exc).__name__)
    if (draft.abstain or not draft.claims) and (
        options.abstain_retry == "judged" and package.judge_answering
    ):
        # The judge found items that answer: a model that abstains by itself is asked once
        # more, told which. Grounding checks the new claims like any others.
        trace["abstain_retry"] = draft.abstain_reason or "not_stated"
        try:
            with steps.step("generate_again", usage):
                draft = generate(
                    deps.gateway,
                    ctx,
                    question,
                    package,
                    time_point=time_point,
                    feedback=_abstain_feedback(package.judge_answering),
                    version=options.prompt_version,
                )
        except ModelUnavailableError:
            return done("abstained", [], "not_checked", "model_unavailable")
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
    if options.release == "first_claim" and options.unsupported_claims == "drop":
        # The first claim that passes the rules is judged alone and sent once grounded; the
        # others are judged together after it. Under "drop" a grounded claim always stays.
        checks = [
            check_claim(
                c,
                package,
                include_history=plan.include_history,
                question=question,
                event_binding=options.event_binding,
            )
            for c in draft.claims
        ]
        passing = [i for i, c in enumerate(checks) if c.supported]
        sent = 0
        for name, part in (("verify_first", passing[:1]), ("verify_rest", passing[1:])):
            if not part:
                continue
            with steps.step(name, usage):
                judge_claims(
                    deps.gateway,
                    ctx,
                    checks,
                    part,
                    package,
                    question=question,
                    version=options.judge_prompt_version,
                )
            for i in part:
                if checks[i].supported:
                    claim = checks[i].claim
                    cited = [replace(c, claim_index=sent) for c in _citations([claim], package)]
                    yield Released(sent, claim, cited, tuple(stages))
                    sent += 1
    else:
        with steps.step("verify", usage):
            checks = check_claims(
                deps.gateway,
                ctx,
                draft.claims,
                package,
                include_history=plan.include_history,
                question=question,
                version=options.judge_prompt_version,
                event_binding=options.event_binding,
            )
    trace["grounding_first"] = [c.reason or "supported" for c in checks]
    kept = [c.claim for c in checks if c.supported]
    if kept and len(kept) < len(checks) and options.unsupported_claims == "drop":
        # Unsupported claims are dropped, not rewritten: a regenerated draft tends to soften a
        # rejected claim ("the document says ...") rather than leave it out.
        return done("answered", kept, "partial", None)
    if not all(c.supported for c in checks):
        try:
            with steps.step("regenerate", usage):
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
            with steps.step("verify_again", usage):
                checks = check_claims(
                    deps.gateway,
                    ctx,
                    retry_claims,
                    package,
                    include_history=plan.include_history,
                    question=question,
                    version=options.judge_prompt_version,
                    event_binding=options.event_binding,
                )
            trace["grounding_retry"] = [c.reason or "supported" for c in checks]
        supported = [c.claim for c in checks if c.supported]
        if not supported:
            return done("abstained", [], "not_checked", "unsupported")
        grounding = "pass" if len(supported) == len(checks) else "partial"
        return done("answered", supported, grounding, None)
    return done("answered", draft.claims, "pass", None)
