"""Need confidence and the independence of its evidence (REQ-4.15-03, REQ-4.15-04). Pure.

``need_confidence = rule_strength × evidence_confidence × entity_confidence``

* **rule strength**: the rule's base value, scaled by its margin where it has one.
* **evidence confidence**: source reliability × freshness × independence. Signals are grouped by
  origin (``origin_fingerprint``): a forwarded copy, a second upload or two summaries of one
  source share it, so they are one signal however many there are.

  - One **authoritative, actionable** signal is enough: the best such signal's reliability ×
    freshness, with independence 1.
  - Otherwise ``min_independent`` signals of different origins are needed: the mean of each
    origin's best signal, with independence ``origins / min_independent`` (at most 1).
* **entity confidence**: how surely the event, person, project or goal was resolved.

Without either kind of support there is no need, whatever the product is.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from autonoetic_contracts.proactive import NeedStatus

from autonoetic.suggestions.needs.config import NeedsConfig, NeedSpec

# ``app_session`` and ``app_record`` are the app's own records (a sign-in session; a goal's
# history record or an accepted plan session, M3-09): not sources, so never permission-checked.
EvidenceKind = Literal["chunk", "fact_version", "calendar_event", "app_session", "app_record"]
DECIMALS = 6  # components are stored rounded; the product is taken from the rounded values


@dataclass(frozen=True)
class Signal:
    """One piece of evidence for a need: a reference, never text."""

    kind: EvidenceKind
    ref: UUID
    origins: frozenset[str]  # the origin fingerprints behind it
    authority: str
    reliability: float
    actionable: bool = True  # states something to act on (not only related material)
    stale: bool = False  # past its stale_after
    source_item_id: UUID | None = None
    history: bool = False  # cited as an earlier or disputed value, so not a current one


@dataclass(frozen=True)
class Support:
    """What the signals amount to."""

    sufficient: bool
    authoritative: bool
    origins: int  # independent origins
    confidence: float


@dataclass(frozen=True)
class Scored:
    status: NeedStatus  # detected | uncertain | no_need
    need_confidence: float
    rule_strength: float
    evidence_confidence: float
    entity_confidence: float


def rule_strength(spec: NeedSpec, margin: float | None) -> float:
    """``base × min(1, |margin| / margin_ref)``; the base for a rule without a margin."""
    if spec.margin_ref is None or margin is None:
        return spec.base
    return spec.base * min(1.0, abs(margin) / spec.margin_ref)


def by_origin(signals: Iterable[Signal]) -> dict[str, list[Signal]]:
    """The signals behind each independent origin. One signal can carry several (a fact two
    unrelated sources state). Signals with no recorded origin cannot be shown to be independent
    of each other, so together they are one."""
    found: dict[str, list[Signal]] = {}
    for signal in signals:
        for origin in signal.origins or {""}:
            found.setdefault(origin, []).append(signal)
    return found


def support(signals: Sequence[Signal], config: NeedsConfig) -> Support:
    def quality(s: Signal) -> float:
        return s.reliability * (config.stale_freshness if s.stale else 1.0)

    if not signals:
        return Support(False, False, 0, 0.0)
    origins = by_origin(signals)
    authoritative = [s for s in signals if s.actionable and s.authority in config.authorities]
    if authoritative:
        return Support(True, True, len(origins), max(quality(s) for s in authoritative))
    best = [max(quality(s) for s in group) for group in origins.values()]
    independence = min(1.0, len(origins) / config.min_independent)
    actionable = any(s.actionable for s in signals)
    return Support(
        sufficient=actionable and len(origins) >= config.min_independent,
        authoritative=False,
        origins=len(origins),
        confidence=sum(best) / len(best) * independence,
    )


def classify(confidence: float, config: NeedsConfig) -> NeedStatus:
    value = round(confidence, DECIMALS)
    if value >= config.detected:
        return NeedStatus.DETECTED
    if value >= config.uncertain:
        return NeedStatus.UNCERTAIN
    return NeedStatus.NO_NEED


def score(strength: float, evidence: Support, entity: float, config: NeedsConfig) -> Scored:
    parts = [round(v, DECIMALS) for v in (strength, evidence.confidence, entity)]
    confidence = parts[0] * parts[1] * parts[2]
    status = classify(confidence, config) if evidence.sufficient else NeedStatus.NO_NEED
    return Scored(status, confidence, *parts)


def unique(signals: Iterable[Signal]) -> list[Signal]:
    """The signals in order, each reference once."""
    first: dict[tuple[str, UUID], Signal] = {}
    for signal in signals:
        first.setdefault((signal.kind, signal.ref), signal)
    return list(first.values())
