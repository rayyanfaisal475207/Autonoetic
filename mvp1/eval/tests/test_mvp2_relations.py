"""M11 relation and commitment-owner scoring against DS5b's relation gold (no model)."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from autonoetic.clock import SimulatedClock
from autonoetic.extraction.verify import Span, VerifiedEntity
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic_contracts.extraction import EntityType

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp2_extraction import Options, evaluate
from autonoetic_eval.mvp2_relations import (
    Proposed,
    Registry,
    call_relations,
    object_text,
    relations_version,
    score,
    score_relations,
)


def _row(rid: str, subject: str | None, predicate: str, obj: str, **kw: Any) -> dict[str, Any]:
    evidence = kw.pop("evidence", [{"kind": "document", "source": "d@1"}])
    return {
        "relation_id": rid,
        "subject": subject,
        "predicate": predicate,
        "object": obj,
        "object_name": kw.pop("object_name", obj),
        "owner": subject,
        "status": kw.pop("status", "current"),
        "evidence": evidence,
        **kw,
    }


def _p(subject: set[str], predicate: str, obj: set[str], name: str = "x") -> Proposed:
    return Proposed(frozenset(subject), "s", predicate, frozenset(obj), name, "current", "d@1")


GOLD = [
    _row("r1", "fyp", "supervised_by", "dr-ayesha"),
    _row("r2", "zara", "works_on", "the web client"),
    _row("r3", "hira", "member_of", "fyp"),
    _row("r4", "fyp", "supervised_by", "dr-kamran", evidence=[{"kind": "drive", "source": "x"}]),
    _row("c1", "hira", "commitment", "send the charter"),
]


def test_a_relation_matches_on_subject_predicate_and_object() -> None:
    proposed = [
        _p({"fyp"}, "supervised_by", {"dr-ayesha"}),
        _p({"zara"}, "works_on", set(), "The Web-Client"),  # a part, given as text
        _p({"fyp"}, "supervised_by", {"dr-ayesha"}),  # the same relation again: counted once
        _p({"hira"}, "works_on", {"cs401"}),  # not in the gold: a false positive
    ]
    scored = score_relations(GOLD, proposed)
    assert (scored["tp"], scored["fp"], scored["fn"]) == (2, 1, 1)
    assert scored["in_reach"] == 3 and scored["out_of_reach"] == 1  # r4: Drive only
    assert scored["missed"] == ["hira member_of fyp"]
    assert scored["by_predicate"]["supervised_by"] == {"gold": 1, "found": 1}


def test_a_relation_given_to_another_subject_is_a_wrong_owner() -> None:
    # "Supervisor: Dr. Ayesha Malik" in the FYP proposal is the FYP's, not the user's.
    scored = score_relations(GOLD, [_p({"hira"}, "supervised_by", {"dr-ayesha"})])
    assert scored["tp"] == 0 and scored["wrong_owner"] == 1


def test_object_text_drops_case_punctuation_and_a_leading_article() -> None:
    assert object_text("The Web-Client") == object_text("web client") == "web client"


def _entity(name: str, kind: EntityType, email: str | None = None) -> VerifiedEntity:
    span = Span(UUID(int=1), 0, 1, 0, 1, name[:1])
    return VerifiedEntity("e1", name, kind, email, False, span, 0.9)


def test_entities_map_to_the_personas_people_and_projects(dev01: Path) -> None:
    registry = Registry.of(Mvp2World.load(dev01))
    person, project = EntityType.PERSON, EntityType.PROJECT
    assert registry.ids(_entity("Dr. Ayesha Malik", person)) == {"dr-ayesha"}
    assert registry.ids(_entity("Ayesha", person)) == {"dr-ayesha"}
    assert registry.ids(_entity("F. Noor", person)) == {"fatima"}  # an initial and a surname
    assert registry.ids(_entity("Ali Khan", person)) == {"ali-groupmate", "ali-ta"}
    assert registry.ids(_entity("A. Khan", person, "ali.khan.ta@example.edu")) == {"ali-ta"}
    assert registry.ids(_entity("CS-401 Machine Learning", project)) == {"cs401"}
    assert registry.ids(_entity("FYP", project)) == {"fyp"}
    assert registry.ids(_entity("StudySync", project)) == {"fyp"}
    assert registry.ids(_entity("Coding Society", EntityType.ORGANIZATION)) == {"society"}
    assert registry.ids(_entity("Someone Else", person)) == set()


def _syllabus_adapter() -> StubAdapter:
    """Answers the syllabus's extraction with two entities and its relation call with the
    instructor relation; every other call with nothing."""
    line = "Instructor: Dr. Imran Qureshi (imran.qureshi@example.edu)."
    main = {
        "document_kind": "official",
        "entities": [
            {
                "ref": "e1",
                "name": "CS-401 Machine Learning",
                "type": "project",
                "chunk": "C1",
                "quote": "CS-401 Machine Learning: Course Syllabus",
            },
            {
                "ref": "e2",
                "name": "Dr. Imran Qureshi",
                "type": "person",
                "chunk": "C1",
                "quote": line,
            },
        ],
    }
    relations = {
        "relations": [
            {
                "subject": "e1",
                "predicate": "supervised_by",
                "object": "e2",
                "chunk": "C1",
                "quote": line,
                "confidence": 0.9,
            }
        ]
    }

    def respond(model: str, messages: Sequence[Message], schema: Any) -> str:
        text = "\n".join(m.content for m in messages)
        if "CS-401 Machine Learning: Course Syllabus" not in text:
            return json.dumps({"document_kind": "official"})
        if "list only the\nrelationships" in text or "list every\nrelationship" in text:
            return json.dumps(relations)
        if "Read the document again" in messages[-1].content:
            return json.dumps({"document_kind": "official"})
        return json.dumps(main)

    return StubAdapter(responder=respond)


def test_the_relation_call_on_saved_drafts_is_scored_against_the_relation_gold(
    dev01: Path,
) -> None:
    gateway = LlmGateway(
        adapters={"stub": _syllabus_adapter()},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    options = Options("2", frozenset(), False, "all", "off")
    report = evaluate(dev01, gateway, options, sources=("documents",), only={"cs401-syllabus@1"})
    assert not any(r.get("relation_drafts") for r in report["results"])
    called = call_relations(dev01, report, gateway)
    (result,) = called["results"]
    assert len(result["relation_drafts"]) == 1
    scored = score(dev01, called)
    v1 = scored["relations_v1"]
    assert v1["tp"] == 1 and v1["fp"] == 0  # cs401 supervised_by dr-imran
    assert scored["baseline_relations"]["tp"] == 0  # the main answer made no such claim


def test_a_commitment_owner_is_established_by_r7s_owner_policy() -> None:
    from types import SimpleNamespace

    from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN, owner_uncertain

    from autonoetic_eval.mvp2_relations import owner_established

    implied = SimpleNamespace(owner_ref="e1", owner_confidence=OWNER_CONFIDENCE_MIN - 0.01)
    named = SimpleNamespace(owner_ref="e1", owner_confidence=OWNER_CONFIDENCE_MIN)
    nobody = SimpleNamespace(owner_ref=None, owner_confidence=1.0)
    assert not owner_established(implied) and owner_established(named)
    assert not owner_established(nobody)
    owner = UUID(int=1)
    for c in (implied, named):  # the same answer as the product's rule
        assert owner_established(c) == (not owner_uncertain(owner, c.owner_confidence))


def test_misses_are_broken_down_by_predicate_and_cause() -> None:
    gold = [
        _row("r1", "zara", "works_on", "fyp"),  # proposed as member_of: another predicate
        _row("r2", "ali", "works_on", "fyp"),  # proposed the other way round
        _row("r3", "fyp", "supervised_by", "dr-noor"),  # proposed for another subject
        _row("r4", "cs401", "supervised_by", "dr-imran"),  # not proposed
        _row("r5", "hira", "member_of", "fyp"),  # found
    ]
    out = score_relations(
        gold,
        [
            _p({"zara"}, "member_of", {"fyp"}),
            _p({"fyp"}, "works_on", {"ali"}),
            _p({"society"}, "supervised_by", {"dr-noor"}),
            _p({"hira"}, "member_of", {"fyp"}),
        ],
    )
    assert out["tp"] == 1 and out["fn"] == 4
    assert out["errors"]["missed"] == {
        "supervised_by": {"not_proposed": 1, "wrong_owner": 1},
        "works_on": {"other_predicate": 1, "reversed": 1},
    }
    assert out["errors"]["false_positives"] == {
        "member_of": 1,
        "supervised_by": 1,
        "works_on": 1,
    }


def test_a_report_names_the_relation_prompt_its_drafts_came_from() -> None:
    assert relations_version({"options": {"relations": "off"}}) == "1"
    assert relations_version({"options": {"relations": "2"}}) == "2"
    called = {"relations": {"version": "2"}, "options": {"relations": "off"}}
    assert relations_version(called) == "2"


def test_the_relation_call_reads_commitments_v2_drafts(dev01: Path) -> None:
    gateway = LlmGateway(
        adapters={"stub": _syllabus_adapter()},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    options = Options("2", frozenset(), False, "all", "off", commitments="2")
    report = evaluate(dev01, gateway, options, sources=("documents",), only={"cs401-syllabus@1"})
    for result in report["results"]:  # a v2 commitment as the saved draft holds it
        for saved in result["drafts"]:
            saved["draft"]["commitments"] = [
                {
                    "owner": None,
                    "description": "mark the scripts",
                    "chunk": "C1",
                    "quote": "x",
                    "confidence": 0.5,
                    "owner_confidence": 0.0,
                    "status": "open",
                }
            ]
    called = call_relations(dev01, report, gateway, version="2")
    assert called["relations"] == {"id": "memory-relations", "version": "2"}
    assert len(called["results"][0]["relation_drafts"]) == 1
