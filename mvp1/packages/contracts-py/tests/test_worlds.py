from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from autonoetic_contracts.worlds import (
    DocumentEvidence,
    EvalCase,
    ExtractionGoldSpan,
    Persona,
    SplitManifest,
    WorldSpec,
)


def _people(**overrides: object) -> list[dict[str, object]]:
    people: list[dict[str, object]] = [
        {"person_id": "me", "name": "Hira Siddiqui", "role": "student", "is_self": True},
        {"person_id": "office", "name": "SE Office", "role": "office", "role_mailbox": True},
        {"person_id": "ali-a", "name": "Ali Khan", "role": "groupmate", "collision_group": "ali"},
        {"person_id": "ali-b", "name": "Ali Khan", "role": "TA", "collision_group": "ali"},
    ]
    people += [{"person_id": f"p{i}", "name": f"Person {i}", "role": "peer"} for i in range(6)]
    return people


def _persona(people: list[dict[str, object]]) -> Persona:
    return Persona.model_validate(
        {
            "self_id": "me",
            "working_pattern": "mornings",
            "goals": [
                {"goal_id": "g1", "description": "Pass FYP"},
                {"goal_id": "g2", "description": "Intern"},
            ],
            "projects": [
                {"project_id": f"c{i}", "kind": "course", "title": f"Course {i}"} for i in range(3)
            ],
            "people": people,
        }
    )


def test_persona_needs_collision_and_role_mailbox() -> None:
    assert _persona(_people()).self_id == "me"
    no_mailbox = [p for p in _people() if not p.get("role_mailbox")] + [
        {"person_id": "extra", "name": "Extra", "role": "peer"}
    ]
    with pytest.raises(ValidationError, match="role mailbox"):
        _persona(no_mailbox)
    split_names = [dict(p, name="Ali K") if p["person_id"] == "ali-b" else p for p in _people()]
    with pytest.raises(ValidationError, match="sharing one name"):
        _persona(split_names)


def test_world_window_and_locked_test_refusal() -> None:
    base = {
        "world_id": "dev-01",
        "partition": "development",
        "title": "t",
        "persona_archetype": "student",
        "timezone": "Asia/Karachi",
        "window_start": date(2026, 1, 5),
        "window_end": date(2026, 6, 30),
        "seed": 101,
        "persona_seed": {"source": "hand_written", "licence": "CC0 (authored for this project)"},
    }
    assert WorldSpec.model_validate(base).seed == 101
    with pytest.raises(ValidationError):
        WorldSpec.model_validate({**base, "world_id": "test-01", "partition": "locked_test"})


def test_cases_need_evidence_unless_abstaining() -> None:
    span = DocumentEvidence(doc_id="syllabus", version=2, char_start=10, char_end=15, quote="March")
    case = {
        "case_id": "dev-01-c001",
        "world_id": "dev-01",
        "partition": "development",
        "time_point": 3,
        "category": "single_document",
        "difficulty": "easy",
        "severity": "high",
        "question": "When is the midterm?",
        "expected_behaviour": "answer",
        "gold_answer": "14 March",
    }
    assert EvalCase.model_validate({**case, "gold_evidence": [span]}).gold_evidence
    with pytest.raises(ValidationError, match="gold_answer and gold_evidence"):
        EvalCase.model_validate(case)
    abstain = {**case, "expected_behaviour": "abstain", "gold_answer": None}
    assert EvalCase.model_validate(abstain).expected_behaviour == "abstain"
    with pytest.raises(ValidationError, match="world_id"):
        EvalCase.model_validate({**abstain, "case_id": "dev-02-c001"})
    with pytest.raises(ValidationError, match="quote length"):
        DocumentEvidence(doc_id="s", version=1, char_start=0, char_end=3, quote="ab")


def test_gold_spans_and_split_manifest() -> None:
    ExtractionGoldSpan(
        span_id="s1",
        world_id="dev-01",
        doc_id="d",
        version=1,
        kind="claim",
        char_start=0,
        char_end=5,
        quote="March",
        predicate="has_deadline",
        value="2026-03-14",
    )
    with pytest.raises(ValidationError, match="predicate"):
        ExtractionGoldSpan(
            span_id="s2",
            world_id="dev-01",
            doc_id="d",
            version=1,
            kind="date",
            char_start=0,
            char_end=5,
            quote="March",
        )
    manifest = {
        "manifest_version": "1.0.0",
        "assigned_on": date(2026, 11, 25),
        "worlds": [
            {
                "world_id": "dev-01",
                "partition": "development",
                "persona_archetype": "s",
                "built_for": "MVP 1",
                "status": "planned",
            },
            {
                "world_id": "test-01",
                "partition": "locked_test",
                "persona_archetype": "custodian",
                "built_for": "freeze",
                "status": "custodian_only",
            },
        ],
    }
    assert len(SplitManifest.model_validate(manifest).worlds) == 2
    bad = {**manifest, "worlds": [{**manifest["worlds"][1], "status": "generated"}]}  # type: ignore[index]
    with pytest.raises(ValidationError, match="custodian_only"):
        SplitManifest.model_validate(bad)
    assert datetime(2026, 1, 1, tzinfo=UTC)


def test_mvp2_cases_hold_email_drive_and_header_evidence() -> None:
    """MVP 2 case families (F13): email, Drive and header evidence, asked at a moment."""
    from autonoetic_contracts.worlds import DriveEvidence, EmailEvidence, EmailHeaderEvidence

    case = EvalCase.model_validate(
        {
            "case_id": "dev-01-c101",
            "world_id": "dev-01",
            "partition": "development",
            "time_point": 40,
            "asked_at": "2026-03-20T10:00:00+05:00",
            "category": "cross_source_factual",
            "difficulty": "medium",
            "severity": "medium",
            "question": "When is CS-401 assignment 2 due?",
            "expected_behaviour": "answer",
            "gold_answer": "Friday 27 March 2026, 23:59",
            "metric": "E06",
            "facts": ["cs401-a2-due"],
            "source_kinds": ["drive", "email"],
            "gold_evidence": [
                {
                    "kind": "drive",
                    "file_id": "1FKf3zITI0DOjgR2Fgv-ouwXDTD7Ilchr",
                    "version": 1,
                    "char_start": 31,
                    "char_end": 58,
                    "quote": "Friday 27 March 2026, 23:59",
                    "source": "drive:cs401-a2-brief@1",
                },
                {
                    "kind": "email",
                    "message_id": "19cf4960b80dda8a",
                    "char_start": 40,
                    "char_end": 67,
                    "quote": "Friday 27 March 2026, 23:59",
                },
                {
                    "kind": "email_header",
                    "message_id": "19cf4960b80dda8a",
                    "header": "From",
                    "email": "lms@example.edu",
                },
            ],
        }
    )
    kinds = [type(e) for e in case.gold_evidence]
    assert kinds == [DriveEvidence, EmailEvidence, EmailHeaderEvidence]
    with pytest.raises(ValidationError, match="quote length"):
        EmailEvidence(message_id="abc", char_start=0, char_end=3, quote="four")
    with pytest.raises(ValidationError):
        EvalCase.model_validate({**case.model_dump(mode="json"), "withheld_by": ["guessed"]})


def test_mvp1_cases_still_validate_without_mvp2_fields() -> None:
    span = DocumentEvidence(doc_id="syllabus", version=2, char_start=10, char_end=15, quote="March")
    case = EvalCase(
        case_id="dev-01-c001",
        world_id="dev-01",
        partition="development",  # type: ignore[arg-type]
        time_point=3,
        category="single_document",  # type: ignore[arg-type]
        difficulty="easy",
        severity="low",
        question="When?",
        expected_behaviour="answer",
        gold_answer="March",
        gold_evidence=[span],
    )
    assert case.asked_at is None and case.facts == [] and case.injection is None
    assert span.source is None
