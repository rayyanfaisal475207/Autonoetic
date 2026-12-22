"""The feedback rules, pure and deterministic (MVP2 10; main plan "Feedback-driven retrieval
reranking"; SDS C27).

**Query signatures.** A question is embedded and joins the nearest of the user's signature
centroids at cosine >= :data:`MATCH_COSINE` (0.85, provisional), under the same embedding model;
otherwise it founds a new signature. A centroid is the running mean of its questions' unit
embeddings. A signature's ID is derived from the user and its founding answer, so replaying the
feedback log gives the same IDs (:func:`signature_id`).

**Relevance weights.** For a signature and a canonical item, ``pos``/``neg`` count the cited items
whose latest rating is relevant/not relevant, and the weight is the Beta-smoothed
``s = (pos - neg) / (pos + neg + 2)`` in (-1, 1) (:func:`beta`). The same counts are kept for the
item's connected source (scope ``source``). The latest rating of a cited item wins: rating it
again the same way changes nothing (duplicate feedback is idempotent), changing the rating moves
its count.

**One-hop generalization.** A question uses the weights of every signature whose centroid is at
cosine >= :data:`HOP_COSINE` (0.70, provisional) to the question itself, never of signatures that
are only similar to those (one hop, no chains). For each item the most similar such signature that
has a weight for it decides, scaled by that similarity: the item's own weight, or else
:data:`SOURCE_SHARE` of its source's (the one hop from an item to its source)
(:func:`effective`).

**Application.** ``score' = score_rrf * (1 + ALPHA * s)`` with ``ALPHA = 0.3`` (provisional)
(:func:`multiplier`). The reranker only reorders what retrieval already found and revalidated:
feedback never adds, removes or re-admits an item, so it never affects eligibility and never
removes the only support for a required slot.

**Trust (measurement only).** A convincing rating (``convincing``, ``partial``,
``not_convincing``) of an explanation counts in ``trust[(explanation_type, week)]``, the latest
rating per explanation winning (in the week it was given), and
``trust = (yes + 0.5 * partial + 1) / (n + 2)`` per user and explanation type
(:func:`trust_score`). It never touches a signature or a weight: "not convincing" leaves
retrieval exactly as it was (main plan QA case 3).

**Acceptance statistics (measurement only).** A suggestion's outcome (``accept``, ``snooze``,
``dismiss``) counts in ``acceptance[(rule, week)]``, per suggestion rule (the need type) and the
week it was given, the latest outcome per suggestion winning, like trust; the acceptance rate is
``(accepted + 1) / (n + 2)`` (Beta-smoothed, prior 0.5: the main plan's "Expected usefulness")
(:func:`acceptance_rate`). Rebuilt and compared nightly with the weights and trust (REQ-4.17-06).
It never touches a signature, a weight or trust.

**Undo (within :data:`UNDO_WINDOW`).** A relevance or convincing rating can be undone for ten
minutes after it was given, by a compensating event (the rating itself is never changed). Only
the target's current rating can be undone; the target's rating is then what it was before
(the rating it superseded, or none), and the counts move back (:func:`set_relevance`,
:func:`set_trust`). Replaying the log without the undone ratings gives the same state. An undone
citation rating keeps its question's signature assignment: only counts move.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from autonoetic_contracts.ids import AUTONOETIC_NAMESPACE

ALPHA = 0.3  # provisional
MATCH_COSINE = 0.85  # provisional: a question joins a signature at this similarity
HOP_COSINE = 0.70  # provisional: a signature this similar to the question lends its weights
SOURCE_SHARE = 0.5  # an item without its own weight takes half its source's
RELEVANCE = {"relevant": 0, "not_relevant": 1}  # label -> index in (pos, neg)
TRUST = {"convincing": 0, "partial": 1, "not_convincing": 2}  # label -> index in (yes, partial, no)
ACCEPTANCE = {"accept": 0, "snooze": 1, "dismiss": 2}  # outcome -> index in (accepted, ...)
EXPLANATION_TYPES = {"message": "answer", "suggestion": "suggestion"}  # target type -> type
SIGNATURE_NAMESPACE = uuid5(AUTONOETIC_NAMESPACE, "query_signature")
TOLERANCE = 1e-9  # vectors that differ less than this are the same in a rebuild comparison
UNDO_WINDOW = timedelta(minutes=10)  # a rating can be undone this long after it was given

WeightKey = tuple[UUID, str, str]  # (signature, scope "item" | "source", key)
TrustKey = tuple[str, date]  # (explanation type, ISO week's Monday)
AcceptanceKey = tuple[str, date]  # (suggestion rule, ISO week's Monday)
Embed = Callable[[], tuple[Sequence[float], str]]  # the question's embedding and model version


@dataclass
class Signature:
    model_version: str
    centroid: list[float]
    examples: int


@dataclass(frozen=True)
class Example:
    """An answer whose question was assigned to a signature, with that question's embedding."""

    signature_id: UUID
    embedding: tuple[float, ...]


@dataclass(frozen=True)
class CitedItem:
    """What feedback on one cited item counts for: its canonical item and its source."""

    item_key: str
    source_key: str | None = None


def item_key(
    kind: str, ref: UUID, source_item_id: UUID | None, version_id: UUID | None = None
) -> str:
    """The canonical item a relevance rating applies to: one version of a source item (every
    chunk of that document version, or one fact version read from it), the source item when the
    evidence has no version (an email, an event), or the evidence itself when it has no source
    item.

    A rating stays with the version rated (G6): rating a document's earlier version not relevant
    must not demote its later version, which may hold the changed value the next question needs
    (E15 grades versions). A chunk and a fact read from the same document version share the
    key (:func:`autonoetic.feedback.store.document_versions` finds the version)."""
    if not source_item_id:
        return f"{kind}:{ref}"
    return f"item:{source_item_id}@{version_id}" if version_id else f"item:{source_item_id}"


def source_key(source_id: UUID | None, source_type: str | None = None) -> str | None:
    """The connected source an item came from (a calendar, a Gmail label, a picked Drive file).
    Uploads have none: the upload source holds every file the user added, so one file's
    feedback must not move all the others."""
    if not source_id or source_type == "upload":
        return None
    return f"source:{source_id}"


@dataclass
class FeedbackState:
    """One user's derived feedback state. ``relevance`` (the latest rating per cited item),
    ``ratings`` (the latest convincing rating per explanation, with its week) and ``outcomes``
    (the latest outcome per suggestion, with its week) are read from the feedback log, never
    stored: only the other maps are compared and saved."""

    signatures: dict[UUID, Signature] = field(default_factory=dict)
    examples: dict[UUID, Example] = field(default_factory=dict)
    weights: dict[WeightKey, tuple[int, int]] = field(default_factory=dict)
    trust: dict[TrustKey, tuple[int, int, int]] = field(default_factory=dict)
    acceptance: dict[AcceptanceKey, tuple[int, int, int]] = field(default_factory=dict)
    relevance: dict[tuple[UUID, UUID], str] = field(default_factory=dict)
    ratings: dict[tuple[str, UUID], tuple[str, date]] = field(default_factory=dict)
    outcomes: dict[UUID, tuple[str, date]] = field(default_factory=dict)

    def copy(self) -> "FeedbackState":
        return deepcopy(self)


def unit(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(math.fsum(v * v for v in vector))
    return [float(v) / norm for v in vector] if norm else [0.0 for _ in vector]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        return 0.0
    na = math.sqrt(math.fsum(v * v for v in a))
    nb = math.sqrt(math.fsum(v * v for v in b))
    if not na or not nb:
        return 0.0
    return math.fsum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def beta(pos: int, neg: int) -> float:
    """The Beta-smoothed weight ``(pos - neg) / (pos + neg + 2)``, in (-1, 1)."""
    return (pos - neg) / (pos + neg + 2)


def multiplier(s: float) -> float:
    return 1.0 + ALPHA * s


def signature_id(user_id: UUID, answer_id: UUID, model_version: str) -> UUID:
    return uuid5(SIGNATURE_NAMESPACE, f"{user_id}:{answer_id}:{model_version}")


def nearest(
    signatures: Mapping[UUID, Signature], embedding: Sequence[float], model_version: str
) -> list[tuple[float, UUID]]:
    """Signatures of the same model by similarity to the embedding, most similar first (ties
    by ID, so the order never depends on how the rows were read)."""
    scored = [
        (cosine(embedding, s.centroid), sid)
        for sid, s in signatures.items()
        if s.model_version == model_version
    ]
    scored.sort(key=lambda pair: (-pair[0], str(pair[1])))
    return scored


def assign_signature(state: FeedbackState, user_id: UUID, answer_id: UUID, embed: Embed) -> UUID:
    """The answer's signature: the one it was assigned before, else the nearest at
    :data:`MATCH_COSINE` (its centroid moves to include the question), else a new one."""
    known = state.examples.get(answer_id)
    if known is not None:
        return known.signature_id
    raw, model_version = embed()
    vector = unit(raw)
    ranked = nearest(state.signatures, vector, model_version)
    if ranked and ranked[0][0] >= MATCH_COSINE:
        sid = ranked[0][1]
        sig = state.signatures[sid]
        n = sig.examples
        sig.centroid = [(c * n + v) / (n + 1) for c, v in zip(sig.centroid, vector, strict=True)]
        sig.examples = n + 1
    else:
        sid = signature_id(user_id, answer_id, model_version)
        state.signatures[sid] = Signature(model_version, list(vector), 1)
    state.examples[answer_id] = Example(sid, tuple(vector))
    return sid


def _count(state: FeedbackState, sid: UUID, item: CitedItem, label: str, delta: int) -> None:
    index = RELEVANCE[label]
    scopes = [("item", item.item_key)]
    if item.source_key:
        scopes.append(("source", item.source_key))
    for scope, key in scopes:
        counts = list(state.weights.get((sid, scope, key), (0, 0)))
        counts[index] = max(0, counts[index] + delta)
        if counts == [0, 0]:
            state.weights.pop((sid, scope, key), None)
        else:
            state.weights[(sid, scope, key)] = (counts[0], counts[1])


def apply_relevance(
    state: FeedbackState, sid: UUID, answer_id: UUID, ref: UUID, label: str, item: CitedItem
) -> bool:
    """Count a relevance rating of one cited item; the latest rating per cited item wins.
    False when it changes nothing (the same rating again)."""
    if label not in RELEVANCE:
        raise ValueError(f"not a relevance rating: {label}")
    return set_relevance(state, sid, answer_id, ref, label, item)


def set_relevance(
    state: FeedbackState,
    sid: UUID,
    answer_id: UUID,
    ref: UUID,
    label: str | None,
    item: CitedItem,
) -> bool:
    """Make ``label`` the cited item's rating (``None``: not rated), moving the counts: a new
    rating, or an undo restoring the one before. False when it changes nothing."""
    previous = state.relevance.get((answer_id, ref))
    if previous == label:
        return False
    if previous is not None:
        _count(state, sid, item, previous, -1)
    if label is None:
        state.relevance.pop((answer_id, ref), None)
    else:
        _count(state, sid, item, label, +1)
        state.relevance[(answer_id, ref)] = label
    return True


@dataclass(frozen=True)
class Weight:
    """The weight one item gets for a question, and where it came from."""

    s: float  # in (-1, 1): similarity x the Beta-smoothed weight (x SOURCE_SHARE for a source)
    signature_id: UUID
    similarity: float
    scope: str  # item | source


def hops(ranked: Iterable[tuple[float, UUID]]) -> list[tuple[float, UUID]]:
    """The signatures one hop from a question: similar to it at :data:`HOP_COSINE` or more."""
    return [(sim, sid) for sim, sid in ranked if sim >= HOP_COSINE]


def effective(
    near: Sequence[tuple[float, UUID]],
    weights: Mapping[WeightKey, tuple[int, int]],
    items: Iterable[CitedItem],
) -> dict[str, Weight]:
    """Each item's weight from the most similar signature in ``near`` (see :func:`hops`) that
    has one for it, by its item key; items no signature has a weight for are left out."""
    out: dict[str, Weight] = {}
    for item in items:
        if item.item_key in out:
            continue
        for sim, sid in near:
            own = weights.get((sid, "item", item.item_key))
            if own is not None:
                out[item.item_key] = Weight(sim * beta(*own), sid, sim, "item")
                break
            shared = weights.get((sid, "source", item.source_key)) if item.source_key else None
            if shared is not None:
                s = sim * SOURCE_SHARE * beta(*shared)
                out[item.item_key] = Weight(s, sid, sim, "source")
                break
    return out


# --- explanation trust --------------------------------------------------------------------------


def week_of(moment: datetime) -> date:
    """The Monday of the ISO week a rating was given in (UTC)."""
    day = moment.astimezone(UTC).date() if moment.tzinfo else moment.date()
    return day - timedelta(days=day.weekday())


def _tally(state: FeedbackState, key: TrustKey, label: str, delta: int) -> None:
    counts = list(state.trust.get(key, (0, 0, 0)))
    counts[TRUST[label]] = max(0, counts[TRUST[label]] + delta)
    if counts == [0, 0, 0]:
        state.trust.pop(key, None)
    else:
        state.trust[key] = (counts[0], counts[1], counts[2])


def apply_trust(
    state: FeedbackState, target_type: str, target_id: UUID, label: str, week: date
) -> bool:
    """Count a convincing rating of an explanation (an answer or a suggestion); the latest
    rating per explanation wins. False when it changes nothing (the same rating again)."""
    if label not in TRUST:
        raise ValueError(f"not a convincing rating: {label}")
    previous = state.ratings.get((target_type, target_id))
    if previous is not None and previous[0] == label:
        return False
    return set_trust(state, target_type, target_id, (label, week))


def set_trust(
    state: FeedbackState, target_type: str, target_id: UUID, rating: tuple[str, date] | None
) -> bool:
    """Make ``rating`` (label, week) the explanation's rating (``None``: not rated), moving the
    counts: a new rating, or an undo restoring the one before. False when it changes nothing."""
    kind = EXPLANATION_TYPES[target_type]
    previous = state.ratings.get((target_type, target_id))
    if previous == rating:
        return False
    if previous is not None:
        _tally(state, (kind, previous[1]), previous[0], -1)
    if rating is None:
        state.ratings.pop((target_type, target_id), None)
    else:
        _tally(state, (kind, rating[1]), rating[0], +1)
        state.ratings[(target_type, target_id)] = rating
    return True


def standing(ratings: Iterable[tuple[str, date]]) -> tuple[str, date] | None:
    """What one target's ratings (label, week given, in the order given) count as: the latest
    label, in the week of the first of the latest ratings in a row with that label (a repeat
    changes nothing, so the count stays where it was). ``None`` without ratings."""
    out: tuple[str, date] | None = None
    for label, week in ratings:
        if out is None or out[0] != label:
            out = (label, week)
    return out


def trust_score(yes: int, partial: int, no: int) -> float:
    """``(yes + 0.5 * partial + 1) / (n + 2)``: 0.5 with no ratings."""
    return (yes + 0.5 * partial + 1) / (yes + partial + no + 2)


def trust_scores(trust: Mapping[TrustKey, tuple[int, int, int]]) -> dict[str, float]:
    """Trust per explanation type over every week."""
    totals: dict[str, list[int]] = {}
    for (kind, _), counts in trust.items():
        total = totals.setdefault(kind, [0, 0, 0])
        for i, n in enumerate(counts):
            total[i] += n
    return {kind: round(trust_score(*t), 6) for kind, t in sorted(totals.items())}


# --- suggestion acceptance statistics -----------------------------------------------------------


def _tally_outcome(state: FeedbackState, key: AcceptanceKey, outcome: str, delta: int) -> None:
    counts = list(state.acceptance.get(key, (0, 0, 0)))
    counts[ACCEPTANCE[outcome]] = max(0, counts[ACCEPTANCE[outcome]] + delta)
    if counts == [0, 0, 0]:
        state.acceptance.pop(key, None)
    else:
        state.acceptance[key] = (counts[0], counts[1], counts[2])


def apply_outcome(
    state: FeedbackState, suggestion_id: UUID, rule: str, outcome: str, week: date
) -> bool:
    """Count a suggestion's outcome under its rule; the latest outcome per suggestion wins, in
    the week it was given (a repeat changes nothing). False when it changes nothing."""
    if outcome not in ACCEPTANCE:
        raise ValueError(f"not a suggestion outcome: {outcome}")
    previous = state.outcomes.get(suggestion_id)
    if previous is not None and previous[0] == outcome:
        return False
    if previous is not None:
        _tally_outcome(state, (rule, previous[1]), previous[0], -1)
    _tally_outcome(state, (rule, week), outcome, +1)
    state.outcomes[suggestion_id] = (outcome, week)
    return True


def acceptance_rate(accepted: int, snoozed: int, dismissed: int) -> float:
    """``(accepted + 1) / (n + 2)``: 0.5 with no outcomes."""
    return (accepted + 1) / (accepted + snoozed + dismissed + 2)


def acceptance_rates(acceptance: Mapping[AcceptanceKey, tuple[int, int, int]]) -> dict[str, float]:
    """The acceptance rate per suggestion rule over every week."""
    totals: dict[str, list[int]] = {}
    for (rule, _), counts in acceptance.items():
        total = totals.setdefault(rule, [0, 0, 0])
        for i, n in enumerate(counts):
            total[i] += n
    return {rule: round(acceptance_rate(*t), 6) for rule, t in sorted(totals.items())}


# --- rebuild comparison -------------------------------------------------------------------------


def _close(a: Sequence[float], b: Sequence[float]) -> bool:
    return len(a) == len(b) and all(abs(x - y) <= TOLERANCE for x, y in zip(a, b, strict=True))


def same_row(a: object, b: object) -> bool:
    if isinstance(a, Signature) and isinstance(b, Signature):
        return (
            a.model_version == b.model_version
            and a.examples == b.examples
            and _close(a.centroid, b.centroid)
        )
    if isinstance(a, Example) and isinstance(b, Example):
        return a.signature_id == b.signature_id and _close(a.embedding, b.embedding)
    return a == b


@dataclass(frozen=True)
class Diff:
    """Live rows against rebuilt ones, per table: missing (rebuilt only), stale (different),
    orphaned (live only), and ``checked`` = the rebuilt rows."""

    checked: int = 0
    missing: int = 0
    stale: int = 0
    orphaned: int = 0
    tables: dict[str, int] = field(default_factory=dict)  # table -> mismatching rows

    @property
    def mismatches(self) -> int:
        return self.missing + self.stale + self.orphaned


def compared_maps(state: FeedbackState) -> dict[str, Mapping[Any, Any]]:
    """The stored maps, by table (``relevance``, ``ratings`` and ``outcomes`` are the log's,
    not stored)."""
    return {
        "query_signatures": state.signatures,
        "query_signature_examples": state.examples,
        "retrieval_feedback_weights": state.weights,
        "explanation_trust": state.trust,
        "suggestion_acceptance": state.acceptance,
    }


def compare(live: FeedbackState, rebuilt: FeedbackState) -> Diff:
    checked = missing = stale = orphaned = 0
    tables: dict[str, int] = {}
    old_maps = compared_maps(live)
    for table, new in compared_maps(rebuilt).items():
        old = old_maps[table]
        m = sum(1 for k in new if k not in old)
        s = sum(1 for k in new if k in old and not same_row(old[k], new[k]))
        o = sum(1 for k in old if k not in new)
        checked += len(new)
        missing, stale, orphaned = missing + m, stale + s, orphaned + o
        if m + s + o:
            tables[table] = m + s + o
    return Diff(checked, missing, stale, orphaned, tables)
