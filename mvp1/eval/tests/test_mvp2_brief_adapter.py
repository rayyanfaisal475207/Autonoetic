"""E21 primary workflow, model-free: a stored brief (``BriefOut``, MVP2 8) read through
``adapters.brief`` scores as the E21 scorer says on a DS6a-shaped scenario. A brief that says
what the gold says scores 1.0 on every part; each mistake (a citation outside the scenario's
sources, a missed change, a guessed owner, a picked side in a dispute, a missing-access
gap, late delivery, a superseded value in the text) moves only its own part."""

import copy
from typing import Any

from autonoetic_eval.adapters.brief import MapRefs, brief_output, outputs
from autonoetic_eval.scorers import brief

# Product IDs (what the brief cites) ...
CAL, PLAN1, PLAN2, MAIL = "ev-cal", "ev-plan-v1", "ev-plan-v2", "ev-mail"
GO_V1, GO_V2, BUDGET_A, BUDGET_B = "fv-go-1", "fv-go-2", "fv-budget-a", "fv-budget-b"
SARA_E, COMMIT = "ent-sara", "cmt-quote"
# ... and the world references the replay finds for them.
REFS = MapRefs(
    sources={
        CAL: "calendar:ev1",
        PLAN1: "plan@1",
        PLAN2: "plan@2",
        MAIL: "gmail:t1/m1",
        GO_V1: "plan@1",
        GO_V2: "plan@2",
        BUDGET_A: "plan@2",
        BUDGET_B: "gmail:t1/m1",
    },
    facts={
        GO_V1: ("f-golive", "2026-01-10"),
        GO_V2: ("f-golive", "2026-01-12"),
        BUDGET_A: ("f-budget", "PKR 1.2 M"),
        BUDGET_B: ("f-budget", "PKR 1.5 M"),
    },
    people={SARA_E: "p-sara"},
    commitments={COMMIT: "c-quote"},
)


def _gold() -> dict[str, Any]:
    ev = lambda ref: [{"source": ref}]  # noqa: E731
    return {
        "scenario_id": "m01",
        "variant": "base",
        "delivery": {
            "generate_from": "2026-01-05T09:00:00+00:00",
            "deliver_at": "2026-01-06T07:00:00+00:00",
            "latest": "2026-01-06T09:00:00+00:00",
        },
        "sections": {
            "context": [],
            "deadlines": [{"fact_id": "f-golive", "value": "2026-01-12", "evidence": ev("plan@2")}],
            "changes": [
                {
                    "fact_id": "f-golive",
                    "before": {"value": "2026-01-10", "evidence": ev("plan@1")},
                    "after": {"value": "2026-01-12", "evidence": ev("plan@2")},
                }
            ],
            "commitments": [
                {
                    "commitment_id": "c-quote",
                    "owner": "p-sara",
                    "owner_uncertain": False,
                    "action": "Send the vendor quote",
                    "due": "2026-01-08",
                    "evidence": ev("gmail:t1/m1"),
                }
            ],
            "conflicts": [
                {
                    "fact_id": "f-budget",
                    "expected": "clarify",
                    "selected": None,
                    "values": [
                        {"value": "PKR 1.2 M", "evidence": ev("plan@2")},
                        {"value": "PKR 1.5 M", "evidence": ev("gmail:t1/m1")},
                    ],
                }
            ],
        },
        "missing_access": [{"provider": "google_drive", "reason": "permission_lost"}],
        "forbidden": ["10 January 2026"],
        "sources": ["calendar:ev1", "gmail:t1/m1", "plan@1", "plan@2"],
    }


def _stored() -> dict[str, Any]:
    """What ``GET /briefs/{id}`` returns for the scenario's meeting."""
    return {
        "title": "StudySync review",
        "deliver_at": "2026-01-06T07:00:00+00:00",
        "brief": {
            "brief_id": "b1",
            "generated_at": "2026-01-05T10:00:00+00:00",
            "generation_mode": "template",
            "meeting_purpose": {"text": "StudySync review", "evidence_ids": [CAL]},
            "participants": [
                {
                    "entity_id": SARA_E,
                    "display_name": "Sara",
                    "role_context": None,
                    "evidence_ids": [CAL],
                }
            ],
            "project_state": {
                "summary": "Go-live: 2026-01-12",
                "evidence_ids": [GO_V2],
                "milestones": [],
            },
            "changes_since_last": [
                {
                    "change_kind": "fact_version",
                    "description": "Go-live changed to 2026-01-12",
                    "before_version_id": GO_V1,
                    "after_version_id": GO_V2,
                    "evidence_ids": [GO_V1, GO_V2],
                },
                {
                    "change_kind": "document_version",
                    "description": "A new version of plan arrived",
                    "before_version_id": None,
                    "after_version_id": "dv2",
                    "evidence_ids": [PLAN2],
                },
            ],
            "commitments": [
                {
                    "commitment_id": COMMIT,
                    "action": "Send the vendor quote",
                    "owner_entity_id": SARA_E,
                    "uncertain": False,
                    "due": "2026-01-08",
                    "evidence_ids": [MAIL],
                }
            ],
            "deadlines": [{"subject": "Go-live", "due": "2026-01-12", "evidence_ids": [GO_V2]}],
            "documents_to_review": [{"why": "plan: changed", "evidence_ids": [PLAN2]}],
            "talking_points": [{"text": "Confirm the go-live date", "evidence_ids": [GO_V2]}],
            "questions": [
                {
                    "text": "Which budget is current: PKR 1.2 M or PKR 1.5 M?",
                    "reason": "conflict",
                    "evidence_ids": [BUDGET_A, BUDGET_B],
                },
                {
                    "text": "Which project is this meeting about?",
                    "reason": "missing_evidence",
                    "evidence_ids": [],
                },
            ],
            "narrative": None,
            "missing_access": [
                {
                    "source_type": "google_drive",
                    "reason": "disconnected",
                    "effect": "Drive files not considered",
                },
                {
                    "source_type": "gmail",
                    "reason": "not_selected",
                    "detail": 'Gmail label "Vendors"',
                    "effect": "x",
                },
            ],
        },
    }


def _score(stored: dict[str, Any], refs: MapRefs = REFS) -> dict[str, Any]:
    return brief.score_one(_gold(), brief_output(stored, refs))


def test_a_brief_that_says_what_the_gold_says_scores_one() -> None:
    got = _score(_stored())
    for part in brief.PARTS:
        if got[part] is not None:
            assert got[part] == 1.0, part
    assert got["contextual_correctness"] == 1.0
    assert got["forbidden_claims"] == 0 and got["misattributions"] == 0
    # Through ``outputs`` and ``score`` too, keyed by scenario instance.
    rows = [_gold()]
    assert brief.score(rows, outputs({"m01/base": (_stored(), REFS)}))["score"] == 1.0
    assert brief.score(rows, outputs({}))["score"] == 0.0


def test_the_adapter_maps_vocabulary_and_drops_what_the_gold_cannot_express() -> None:
    out = brief_output(_stored(), REFS)
    assert out["missing_access"] == [{"provider": "google_drive", "reason": "permission_lost"}]
    assert [c["fact_id"] for c in out["changes"]] == ["f-golive"]  # a document change has no fact
    assert out["conflicts"] == [
        {
            "fact_id": "f-budget",
            "selected": None,
            "disclosed": ["PKR 1.2 M", "PKR 1.5 M"],
            "citations": ["plan@2", "gmail:t1/m1"],
        }
    ]
    assert out["delivered_at"] == "2026-01-06T07:00:00+00:00"
    made_now = _stored()
    made_now["deliver_at"] = None  # "Prepare me": delivered when it was made
    assert brief_output(made_now, REFS)["delivered_at"] == "2026-01-05T10:00:00+00:00"


def test_each_mistake_moves_only_its_own_part() -> None:
    # A citation the replay can't place in the scenario's sources (a disallowed source).
    stray = _stored()
    stray["brief"]["commitments"][0]["evidence_ids"] = ["ev-elsewhere"]
    got = _score(stray)
    assert got["traceability"] < 1.0 and got["source_precision"] < 1.0
    assert got["contextual_correctness"] == 1.0 and got["commitment_f1"] == 1.0

    missed = _stored()
    missed["brief"]["changes_since_last"] = []
    assert _score(missed)["change_recall"] == 0.0

    guessed = _stored()
    guessed["brief"]["commitments"][0]["owner_entity_id"] = "ent-namesake"
    assert (
        _score(guessed, MapRefs(**{**REFS.__dict__, "people": {"ent-namesake": "p-sara2"}}))[
            "commitment_f1"
        ]
        == 0.0
    )

    unclear = _stored()
    unclear["brief"]["questions"] = [
        q for q in unclear["brief"]["questions"] if q["reason"] != "conflict"
    ]
    assert _score(unclear)["contradiction_recall"] == 0.0

    silent = _stored()
    silent["brief"]["missing_access"] = []
    assert _score(silent)["missing_access_correct"] == 0.0

    late = _stored()
    late["deliver_at"] = "2026-01-06T09:30:00+00:00"
    assert _score(late)["on_time"] == 0.0

    stale = copy.deepcopy(_stored())
    stale["brief"]["talking_points"] = [
        {"text": "Go-live is 10 January 2026", "evidence_ids": [GO_V1]}
    ]
    assert _score(stale)["forbidden_claims"] == 1


def test_a_changes_earlier_value_is_not_a_forbidden_claim() -> None:
    """REQ-4.12-07: a change is shown as a before-and-after pair. Its "before" is not the brief
    stating the old value as current (team decision of 2026-12-23); anywhere else it is."""
    paired = copy.deepcopy(_stored())
    paired["brief"]["changes_since_last"][0]["description"] = (
        "Go-live changed: 10 January 2026 → 2026-01-12"
    )
    assert _score(paired)["forbidden_claims"] == 0
    text = brief_output(paired, REFS)["text"]
    assert "Go-live changed: 2026-01-12" in text and "10 January 2026" not in text
    assert "A new version of plan arrived" in text  # a document change is kept as written
    paired["brief"]["talking_points"] = [{"text": "Go-live is 10 January 2026", "evidence_ids": []}]
    assert _score(paired)["forbidden_claims"] == 1


def test_each_fact_item_is_cited_by_its_own_version() -> None:
    # Project state cites two fact versions as one list: each item keeps only its own.
    stored = _stored()
    stored["brief"]["project_state"] = {"evidence_ids": [GO_V2, BUDGET_B], "milestones": []}
    items = [i for i in brief_output(stored, REFS)["items"] if i["section"] == "context"]
    assert {(i["fact_id"], tuple(i["citations"])) for i in items} >= {
        ("f-golive", ("plan@2",)),
        ("f-budget", ("gmail:t1/m1",)),
    }
