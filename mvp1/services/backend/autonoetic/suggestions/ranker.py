"""Suggestion ranker v1 (C25; MVP3 M3-11; REQ-4.15-05, -06, -08; REQ-4.10-04, -05).

Pure: it reads only its arguments. For one need's drafts (``generator.py``) it

* computes each candidate's **intervention score**
  ``P = 0.25E + 0.15C + 0.20R + 0.15U + 0.10A + 0.075T + 0.075I`` (P, ``gates.WEIGHTS``) and
  keeps every component: E, C, R, T and I are the need's; U and A are the need's times the
  template's fit, so the template MVP 1 had keeps MVP 1's score;
* stores beside P the need confidence, the duplicate risk (how close the candidate is to what
  was shown before) and the action-safety confidence of its affordance (REQ-4.15-06); the
  timing confidence is the timing stage's and is added when the candidate is recorded;
* orders the candidates by P (ties: the safer action, then the template's order) and keeps each
  runner-up with its **losing factors**: the weighted component differences by which it lost
  (Why-not, REQ-4.10-05, never free text);
* maps P to its **delivery band** (REQ-4.15-08): below 0.50 silent, 0.50 to 0.64 an in-app
  insight, 0.65 to 0.79 a normal notification, 0.80 and above high priority; critical also
  needs urgency ≥ 0.85, impact ≥ 0.75, every gate passed and the user's opt-in. A package that
  is not sufficient is at most an insight (REQ-4.15-10). The thresholds are the Timing Engine's
  (``timing-v1.yaml``), so both stages read one set of bands;
* links each component to the evidence behind it, so the Why shows the top evidence per
  component (REQ-4.10-04).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.notifications import DeliveryLevel
from autonoetic_contracts.proactive import (
    CandidateSet,
    EvidencePackageStatus,
    InterventionComponents,
    SubjectRef,
    SuggestionCandidate,
)

from autonoetic.suggestions.gates import WEIGHTS
from autonoetic.suggestions.generator import (
    COMPONENT_NAMES,
    Draft,
    EvidencePackage,
    GeneratorConfig,
)
from autonoetic.timing.config import TimingConfig

DECIMALS = 4
TEMPLATE_ORDER = "template_order"  # the losing factor when the scores tie
SAME_TOPIC_WINDOW = timedelta(days=7)
# Which slots stand behind each component, most telling first (the Why's top evidence).
COMPONENT_SLOTS: dict[str, tuple[str, ...]] = {
    "evidence": ("value", "values", "subject", "brief", "documents"),
    "context": ("subject", "owner", "other"),
    "relevance": ("subject", "other"),
    "usefulness": ("brief", "documents", "value", "values", "subject"),
    "actionability": ("subject", "brief", "documents"),
    "urgency": ("when", "until", "value"),
    "impact": ("value", "values", "subject"),
}


@dataclass(frozen=True)
class NeedScore:
    """What the ranker reads of the need: its score inputs and its confidence."""

    components: Mapping[str, float]  # E, C, R, U, A, T, I in [0, 1]
    need_confidence: float
    urgency: float = 0.0
    impact: float = 0.0


@dataclass(frozen=True)
class Bands:
    """The delivery bands of REQ-4.15-08 (P)."""

    insight: float = 0.50
    normal: float = 0.65
    high: float = 0.80
    critical_urgency: float = 0.85
    critical_impact: float = 0.75

    @classmethod
    def of(cls, config: TimingConfig) -> "Bands":
        return cls(
            insight=config.band_insight,
            normal=config.band_normal,
            high=config.band_high,
            critical_urgency=config.critical_urgency,
            critical_impact=config.critical_impact,
        )


@dataclass(frozen=True)
class Ranked:
    draft: Draft
    rank: int
    p_score: float
    components: dict[str, float]
    need_confidence: float
    duplicate_risk: float
    action_safety: float
    losing_factors: dict[str, float]
    component_evidence: dict[str, list[UUID]]

    @property
    def sufficient(self) -> bool:
        return self.draft.package_status is EvidencePackageStatus.SUFFICIENT


def p_score(components: Mapping[str, float]) -> float:
    return round(sum(WEIGHTS[k] * float(components.get(k, 0.0)) for k in WEIGHTS), DECIMALS)


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), DECIMALS)


def candidate_components(draft: Draft, need: NeedScore) -> dict[str, float]:
    out = {k: _clamp(float(need.components.get(k, 0.0))) for k in COMPONENT_NAMES}
    out["usefulness"] = _clamp(out["usefulness"] * draft.template.usefulness_fit)
    out["actionability"] = _clamp(out["actionability"] * draft.template.actionability_fit)
    return out


def component_evidence(draft: Draft, package: EvidencePackage) -> dict[str, list[UUID]]:
    """Each component's evidence, from the slots the draft states (at most five each)."""
    used = set(draft.template.requires)
    out: dict[str, list[UUID]] = {}
    for component, slots in COMPONENT_SLOTS.items():
        found: list[UUID] = []
        for name in slots:
            if name in used and name in package.slots:
                found += [e for e in package.slots[name].evidence_ids if e not in found]
        out[component] = found[:5] or draft.evidence_of("title")[:5]
    return out


def duplicate_risk(
    shown: Iterable[tuple[str, str, str, datetime]],
    *,
    topic_key: str,
    state_hash: str,
    need_type: str,
    now: datetime,
    config: GeneratorConfig,
) -> float:
    """How close a candidate is to what was shown: the same state, the same topic in the last
    week, or the same need type today. ``shown``: (topic, state hash, need type, shown at)."""
    risk = 0.0
    for topic, state, kind, at in shown:
        if topic == topic_key and state == state_hash:
            risk = max(risk, config.duplicate_same_state)
        elif topic == topic_key and now - at < SAME_TOPIC_WINDOW:
            risk = max(risk, config.duplicate_same_topic)
        elif kind == need_type and now - at < timedelta(days=1):
            risk = max(risk, config.duplicate_same_type_today)
    return round(risk, DECIMALS)


def rank(
    drafts: Sequence[Draft],
    package: EvidencePackage,
    need: NeedScore,
    *,
    duplicate: float,
    config: GeneratorConfig,
) -> list[Ranked]:
    """The drafts scored and ordered; rank 1 wins and the others keep their losing factors."""
    scored = []
    for d in drafts:
        components = candidate_components(d, need)
        scored.append((d, components, p_score(components), config.action_safety[d.action]))
    scored.sort(key=lambda s: (-s[2], -s[3], s[0].template.order))
    out: list[Ranked] = []
    for i, (d, components, value, safety) in enumerate(scored):
        losing: dict[str, float] = {}
        if i > 0:
            winner = scored[0][1]
            for k in COMPONENT_NAMES:
                gap = round(WEIGHTS[k] * (winner[k] - components[k]), DECIMALS)
                if gap > 0:
                    losing[k] = gap
            if scored[0][3] > safety:
                losing["action_safety"] = round(scored[0][3] - safety, DECIMALS)
            if not losing:
                losing[TEMPLATE_ORDER] = float(d.template.order - scored[0][0].template.order)
        out.append(
            Ranked(
                draft=d,
                rank=i + 1,
                p_score=value,
                components=components,
                need_confidence=_clamp(need.need_confidence),
                duplicate_risk=_clamp(duplicate),
                action_safety=_clamp(safety),
                losing_factors=losing,
                component_evidence=component_evidence(d, package),
            )
        )
    return out


def band(
    p: float,
    *,
    urgency: float = 0.0,
    impact: float = 0.0,
    opt_in: bool = False,
    gates_passed: bool = True,
    sufficient: bool = True,
    bands: Bands | None = None,
) -> DeliveryLevel:
    """The delivery band of a score (REQ-4.15-08); at most an insight when the package is not
    sufficient (REQ-4.15-10); silent when a gate failed (no score overrides a gate)."""
    b = bands or Bands()
    value = round(p, DECIMALS)
    if not gates_passed or value < b.insight:
        return DeliveryLevel.SILENT
    if value < b.normal or not sufficient:
        return DeliveryLevel.INSIGHT
    if value < b.high:
        return DeliveryLevel.NORMAL
    if urgency >= b.critical_urgency and impact >= b.critical_impact and opt_in:
        return DeliveryLevel.CRITICAL
    return DeliveryLevel.HIGH


def candidate_set(
    ranked: Sequence[Ranked],
    *,
    need_id: UUID,
    candidate_ids: Sequence[UUID],
    created_at: datetime,
    config_version: str,
    target: SubjectRef | None = None,
    package_id: UUID | None = None,
) -> CandidateSet:
    """The ranked candidates as ``SuggestionCandidate`` v1 contracts (validated)."""
    winner_id = candidate_ids[0]
    out = []
    for r, cid in zip(ranked, candidate_ids, strict=True):
        affordance = r.draft.action
        out.append(
            SuggestionCandidate(
                candidate_id=cid,
                need_id=need_id,
                candidate_type=r.draft.candidate_type,
                fields=list(r.draft.fields),
                action_affordance=affordance,
                action_target=target if affordance.value != "none" else None,
                rank=r.rank,
                p_score=r.p_score,
                p_components=InterventionComponents(**r.components),
                need_confidence=r.need_confidence,
                duplicate_risk=r.duplicate_risk,
                action_safety_confidence=r.action_safety,
                package_status=r.draft.package_status,
                package_id=package_id,
                runner_up_of=None if r.rank == 1 else winner_id,
                losing_factors=dict(r.losing_factors),
                created_at=created_at,
                config_version=config_version,
            )
        )
    return CandidateSet(need_id=need_id, candidates=out)
