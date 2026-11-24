from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.enums import ClaimStability, InfoType, SourceAuthority
from autonoetic_contracts.extraction import (
    PREDICATE_STABILITY,
    ClaimProposal,
    EvidenceSpan,
    ExtractionResult,
    Predicate,
    TemporalPrecision,
    TemporalValue,
)
from autonoetic_contracts.facts import FactProposal, claim_key

CHUNK = UUID("0190f5c9-0000-7000-8000-0000000000c1")
DOC_VERSION = UUID("0190f5c9-0000-7000-8000-0000000000d1")
ENTITY = UUID("0190f5c9-0000-7000-8000-0000000000e1")
EVIDENCE = UUID("0190f5c9-0000-7000-8000-0000000000f1")
AT = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)

QUOTE = "Final exam: 12 May 2026"
SPAN = {"chunk_id": str(CHUNK), "char_start": 40, "char_end": 40 + len(QUOTE), "quote": QUOTE}


def _result(proposals: list[dict[str, Any]]) -> ExtractionResult:
    return ExtractionResult.model_validate(
        {"document_version_id": str(DOC_VERSION), "task": "claims", "proposals": proposals}
    )


MENTION = {
    "kind": "entity_mention",
    "mention_ref": "m1",
    "text": "CS-401 Machine Learning",
    "entity_type": "project",
    "confidence": 0.9,
    "evidence": [SPAN],
}
CLAIM = {
    "kind": "claim",
    "subject_ref": "m1",
    "predicate": "has_deadline",
    "qualifier": "final_exam",
    "temporal": {"original_text": "12 May 2026", "precision": "date", "value": "2026-05-12"},
    "confidence": 0.85,
    "evidence": [SPAN],
}


# --- extraction -----------------------------------------------------------------------------


def test_valid_extraction_result() -> None:
    result = _result([MENTION, CLAIM])
    claim = result.proposals[1]
    assert isinstance(claim, ClaimProposal)
    assert claim.temporal is not None
    assert claim.temporal.value == date(2026, 5, 12)
    assert claim.info_type is InfoType.ASSERTED_FACT


def test_unresolved_reference_is_rejected() -> None:
    with pytest.raises(ValidationError, match="does not match any entity mention"):
        _result([CLAIM])


def test_duplicate_mention_refs_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unique"):
        _result([MENTION, MENTION])


def test_proposals_need_evidence() -> None:
    with pytest.raises(ValidationError):
        _result([{**MENTION, "evidence": []}])


def test_span_length_must_match_quote() -> None:
    with pytest.raises(ValidationError, match="quote length"):
        EvidenceSpan(chunk_id=CHUNK, char_start=0, char_end=5, quote=QUOTE)
    with pytest.raises(ValidationError):
        EvidenceSpan(chunk_id=CHUNK, char_start=10, char_end=10, quote="x")


def test_claim_needs_an_object() -> None:
    with pytest.raises(ValidationError, match="needs object_ref"):
        _result([MENTION, {**CLAIM, "temporal": None}])


def test_temporal_precision_rules() -> None:
    assert TemporalValue(original_text="tbd", precision=TemporalPrecision.NONE).value is None
    TemporalValue(original_text="9am", precision=TemporalPrecision.DATETIME, value=AT)
    with pytest.raises(ValidationError):
        TemporalValue(original_text="12 May", precision=TemporalPrecision.DATE, value=AT)
    with pytest.raises(ValidationError):
        TemporalValue(
            original_text="9am", precision=TemporalPrecision.DATETIME, value=date(2026, 5, 12)
        )
    with pytest.raises(ValidationError):
        TemporalValue(
            original_text="tbd", precision=TemporalPrecision.NONE, value=date(2026, 5, 12)
        )


def test_every_predicate_has_a_stability() -> None:
    assert set(PREDICATE_STABILITY) == set(Predicate)
    assert ClaimStability.BEHAVIOURAL not in PREDICATE_STABILITY.values()


# --- facts ----------------------------------------------------------------------------------


def _fact(**overrides: object) -> FactProposal:
    fields: dict[str, object] = {
        "subject_entity_id": ENTITY,
        "predicate": Predicate.HAS_DEADLINE,
        "qualifier_key": "final_exam",
        "value": {"date": "2026-05-12"},
        "value_display": "12 May 2026",
        "info_type": InfoType.ASSERTED_FACT,
        "evidence_time": AT,
        "source_authority": SourceAuthority.AUTHORITATIVE_ISSUER,
        "source_reliability": 0.95,
        "confidence": 0.9,
        "evidence_ids": [EVIDENCE],
    }
    fields.update(overrides)
    return FactProposal(**fields)  # type: ignore[arg-type]


def test_fact_stability_defaults_from_predicate() -> None:
    assert _fact().claim_stability is ClaimStability.TIME_SENSITIVE
    assert _fact(predicate=Predicate.COURSE_CODE).claim_stability is ClaimStability.STABLE


def test_behavioural_facts_are_rejected() -> None:
    with pytest.raises(ValidationError, match="behavioural"):
        _fact(claim_stability=ClaimStability.BEHAVIOURAL)


def test_fact_validity_interval() -> None:
    with pytest.raises(ValidationError, match="valid_until"):
        _fact(valid_from=AT, valid_until=AT)


def test_fact_needs_unique_evidence() -> None:
    with pytest.raises(ValidationError):
        _fact(evidence_ids=[])
    with pytest.raises(ValidationError, match="unique"):
        _fact(evidence_ids=[EVIDENCE, EVIDENCE])


def test_claim_key_groups_versions_of_one_claim() -> None:
    assert _fact().claim_key == _fact(value={"date": "2026-05-19"}).claim_key
    assert _fact().claim_key != _fact(qualifier_key="midterm").claim_key
    assert claim_key(ENTITY, Predicate.HAS_DEADLINE) != claim_key(ENTITY, Predicate.DUE_DATE)
