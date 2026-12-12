"""Relation proposals and commitment fields v2 (contracts 1.5.0, MVP2 2 and MVP2 7)."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.enums import CommitmentStatus, RelationStatus
from autonoetic_contracts.extraction import (
    RELATION_PREDICATES,
    CommitmentProposal,
    ExtractionResult,
    ExtractionTask,
    Predicate,
    RelationProposal,
)

CHUNK = UUID("0190f5c9-0000-7000-8000-0000000000c1")
DOC_VERSION = UUID("0190f5c9-0000-7000-8000-0000000000d1")
QUOTE = "Ali's supervisor is Dr Noor"
SPAN = {"chunk_id": str(CHUNK), "char_start": 0, "char_end": len(QUOTE), "quote": QUOTE}


def _mention(ref: str, text: str, *, is_self: bool = False) -> dict[str, Any]:
    return {
        "kind": "entity_mention",
        "mention_ref": ref,
        "text": text,
        "entity_type": "person",
        "is_self": is_self,
        "confidence": 0.9,
        "evidence": [SPAN],
    }


ALI = _mention("m1", "Ali")
NOOR = _mention("m2", "Dr Noor")
ME = _mention("me", "I", is_self=True)
RELATION = {
    "kind": "relation",
    "subject_ref": "m1",
    "predicate": "supervised_by",
    "object_ref": "m2",
    "owner_ref": "m1",
    "confidence": 0.8,
    "evidence": [SPAN],
}
COMMITMENT = {
    "kind": "commitment",
    "description": "send the vendor quote",
    "owner_ref": "m1",
    "due": {"original_text": "by Thursday", "precision": "date", "value": "2026-12-17"},
    "owner_confidence": 0.9,
    "confidence": 0.8,
    "evidence": [SPAN],
}


def _result(proposals: list[dict[str, Any]], task: str = "relations") -> ExtractionResult:
    return ExtractionResult.model_validate(
        {"document_version_id": str(DOC_VERSION), "task": task, "proposals": proposals}
    )


# --- relations ------------------------------------------------------------------------------


def test_relation_with_owner_is_valid() -> None:
    result = _result([ALI, NOOR, RELATION])
    relation = result.proposals[2]
    assert isinstance(relation, RelationProposal)
    assert relation.owner_ref == "m1"
    assert relation.status is RelationStatus.CURRENT
    assert result.task is ExtractionTask.RELATIONS


def test_my_supervisor_belongs_to_the_user() -> None:
    mine = dict(RELATION, subject_ref="me", owner_ref="me")
    relation = _result([ME, NOOR, mine]).proposals[2]
    assert isinstance(relation, RelationProposal)
    assert relation.owner_ref == "me"


def test_former_and_possible_relations_with_validity() -> None:
    former = dict(
        RELATION,
        predicate="works_on",
        status="former",
        valid_until={"original_text": "until June", "precision": "date", "value": "2026-06-30"},
    )
    possible = dict(RELATION, predicate="member_of", status="possible")
    result = _result([ALI, NOOR, former, possible])
    statuses = [p.status for p in result.proposals if isinstance(p, RelationProposal)]
    assert statuses == [RelationStatus.FORMER, RelationStatus.POSSIBLE]


def test_relation_predicates_are_the_entity_to_entity_ones() -> None:
    assert {
        Predicate.SUPERVISED_BY,
        Predicate.MEMBER_OF,
        Predicate.WORKS_ON,
    } == RELATION_PREDICATES


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"predicate": "has_deadline"}, "not a relation"),
        ({"object_ref": "m1"}, "two different entities"),
        ({"owner_ref": "me"}, "relation's subject"),
        ({"owner_ref": "m2"}, "relation's subject"),  # the supervisor never owns it
        ({"evidence": []}, "at least 1"),
        ({"status": "ended"}, "status"),
    ],
)
def test_invalid_relations_are_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        RelationProposal.model_validate(dict(RELATION, **change))


def test_relation_references_must_resolve() -> None:
    with pytest.raises(ValidationError, match="does not match any entity mention"):
        _result([ALI, RELATION])  # m2 is not mentioned


# --- commitments v2 -------------------------------------------------------------------------


def test_mvp1_commitment_validates_unchanged() -> None:
    commitment = CommitmentProposal.model_validate(COMMITMENT)
    assert commitment.status is CommitmentStatus.OPEN


def test_commitment_status_from_text() -> None:
    done = CommitmentProposal.model_validate(dict(COMMITMENT, status="done"))
    assert done.status is CommitmentStatus.DONE


def test_ownerless_commitment_is_a_valid_proposal() -> None:
    commitment = CommitmentProposal.model_validate(
        dict(COMMITMENT, owner_ref=None, owner_confidence=0.2)
    )
    assert commitment.owner_ref is None


def test_uncertain_is_never_proposed() -> None:
    with pytest.raises(ValidationError, match="world-state service"):
        CommitmentProposal.model_validate(dict(COMMITMENT, status="uncertain"))


def test_commitments_and_relations_share_one_result() -> None:
    result = _result([ALI, NOOR, RELATION, COMMITMENT], task="combined")
    kinds = [p.kind for p in result.proposals]
    assert kinds == ["entity_mention", "entity_mention", "relation", "commitment"]
