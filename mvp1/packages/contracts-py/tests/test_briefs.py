"""MeetingBrief v1 (contracts 1.5.0, MVP2 8; SRS REQ-4.12-01 to -17)."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.briefs import (
    MEETING_BRIEF_SCHEMA_VERSION,
    BriefStatus,
    MeetingBrief,
    MeetingBriefDraft,
)


def _id(n: int) -> str:
    return str(UUID(f"0190f5c9-0000-7000-8000-{n:012x}"))


E1, E2, E3 = _id(0xE1), _id(0xE2), _id(0xE3)
V_BEFORE, V_AFTER = _id(0xA1), _id(0xA2)

DRAFT: dict[str, Any] = {
    "meeting_purpose": {"text": "Project review", "evidence_ids": [E1], "confidence": 0.8},
    "participants": [
        {
            "entity_id": _id(0x01),
            "display_name": "Ali Khan",
            "role_context": "Vendor lead on the pilot (current)",
            "identity_confidence": 0.95,
            "evidence_ids": [E1],
        }
    ],
    "project_state": {
        "summary": "Pilot in testing",
        "milestones": [{"title": "Go-live", "due": "2026-12-12", "evidence_ids": [E2]}],
        "evidence_ids": [E2],
    },
    "changes_since_last": [
        {
            "change_kind": "fact_version",
            "description": "Milestone moved 10 Dec -> 12 Dec",
            "before_version_id": V_BEFORE,
            "after_version_id": V_AFTER,
            "changed_at": "2026-12-08T10:00:00+05:00",
            "evidence_ids": [E2, E3],
        }
    ],
    "commitments": [
        {
            "owner_entity_id": _id(0x02),
            "action": "send the vendor quote",
            "due": "2026-12-17",
            "due_precision": "date",
            "uncertain": False,
            "evidence_ids": [E3],
        }
    ],
    "deadlines": [
        {"subject": "Go-live", "due": "2026-12-12", "precision": "date", "evidence_ids": [E2]}
    ],
    "talking_points": [{"text": "Confirm the budget figure", "evidence_ids": [E1]}],
    "questions": [
        {"text": "Which budget figure is current?", "reason": "conflict", "evidence_ids": [E1]},
        {"text": "Which project is this meeting about?", "reason": "missing_evidence"},
    ],
}

RECORD: dict[str, Any] = {
    "brief_id": _id(0xB1),
    "calendar_event_id": _id(0xC1),
    "generation_mode": "model",
    "generated_at": "2026-12-15T08:00:00+05:00",
    "config_version": "cfg_2026-12-13",
    "slot_status": {"meeting": "filled", "commitments": "filled", "documents": "empty"},
    "missing_access": [
        {
            "source_type": "gmail",
            "reason": "not_selected",
            "detail": "label Vendors",
            "effect": "email commitments in Vendors not considered",
        }
    ],
    "confidence": {"evidence": 0.82, "entity": 0.9, "freshness": 0.95},
}


def _brief(**changes: Any) -> MeetingBrief:
    return MeetingBrief.model_validate({**DRAFT, **RECORD, **changes})


def test_valid_brief_and_draft() -> None:
    brief = _brief()
    assert brief.schema_version == MEETING_BRIEF_SCHEMA_VERSION == "1.0"
    assert brief.status is BriefStatus.GENERATED
    draft = MeetingBriefDraft.model_validate(DRAFT)
    assert draft.evidence_ids() == {UUID(E1), UUID(E2), UUID(E3)}


def test_draft_has_no_run_record() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        MeetingBriefDraft.model_validate({**DRAFT, "brief_id": _id(0xB1)})


def test_calendar_and_uploads_only_brief() -> None:
    """REQ-4.12-15: a complete brief with only Calendar and uploads, disclosing the rest."""
    missing = [
        {"source_type": "gmail", "reason": "not_connected", "effect": "no email evidence"},
        {"source_type": "google_drive", "reason": "not_connected", "effect": "no Drive files"},
    ]
    assert len(_brief(missing_access=missing).missing_access) == 2


def _with(section: str, index: int, **changes: Any) -> dict[str, Any]:
    items = [dict(item) for item in DRAFT[section]]
    items[index].update(changes)
    return {section: items}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        # REQ-4.12-11: every item cited, except a missing-evidence question
        (_with("talking_points", 0, evidence_ids=[]), "at least 1"),
        (_with("participants", 0, evidence_ids=[]), "at least 1"),
        (_with("questions", 0, evidence_ids=[]), "needs at least one evidence ID"),
        # REQ-4.12-08: an ownerless commitment is never assigned silently
        (_with("commitments", 0, owner_entity_id=None), "must be marked uncertain"),
        (_with("commitments", 0, status="uncertain"), "needs uncertain = true"),
        (_with("commitments", 0, due_precision="datetime"), "does not match precision"),
        # REQ-4.12-07: a fact change cites both versions
        (_with("changes_since_last", 0, before_version_id=None), "before_version_id"),
        (_with("changes_since_last", 0, before_version_id=V_AFTER), "must differ"),
        # REQ-4.12-14: no free-form person summary
        (_with("participants", 0, role_context="x" * 201), "at most 200"),
        (_with("deadlines", 0, precision="none"), "precision 'date' or 'datetime'"),
    ],
)
def test_section_rules(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        MeetingBriefDraft.model_validate({**DRAFT, **changes})


def test_new_document_version_needs_no_before_version() -> None:
    change = {
        "change_kind": "document_version",
        "description": "Project plan v2 uploaded",
        "after_version_id": V_AFTER,
        "changed_at": "2026-12-08T10:00:00+05:00",
        "evidence_ids": [E2],
    }
    draft = MeetingBriefDraft.model_validate({**DRAFT, "changes_since_last": [change]})
    assert draft.changes_since_last[0].before_version_id is None


def test_ownerless_commitment_marked_uncertain_is_valid() -> None:
    draft = MeetingBriefDraft.model_validate(
        {**DRAFT, **_with("commitments", 0, owner_entity_id=None, uncertain=True)}
    )
    assert draft.commitments[0].uncertain


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"calendar_event_id": None}, "event, a project or both"),
        ({"status": "outdated"}, "outdated_at is set exactly"),
        ({"outdated_at": "2026-12-15T09:00:00+05:00"}, "outdated_at is set exactly"),
        (
            {"status": "outdated", "outdated_at": "2026-12-15T07:00:00+05:00"},
            "before generated_at",
        ),
        (
            {"generation_mode": "template", "narrative": {"text": "x", "evidence_ids": [E1]}},
            "only a model-generated brief",
        ),
        ({"schema_version": "2.0"}, "schema_version"),
        ({"slot_status": {"weather": "filled"}}, "slot_status"),
    ],
)
def test_record_rules(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        _brief(**changes)


def test_project_brief_without_event_and_outdated_brief() -> None:
    brief = _brief(
        calendar_event_id=None,
        project_entity_id=_id(0xD1),
        status="outdated",
        outdated_at="2026-12-15T09:00:00+05:00",
    )
    assert brief.status is BriefStatus.OUTDATED


def test_brief_round_trips_through_json() -> None:
    brief = _brief()
    assert MeetingBrief.model_validate_json(brief.model_dump_json()) == brief
