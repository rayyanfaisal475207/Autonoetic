"""E04 on the identity tables (MVP2 1, R3; R10's identity adapter), without a database: the
scripted extraction model and the E04 report's helpers. The replay itself runs in
``test_mvp2_identity_replay.py`` (integration)."""

import json
from pathlib import Path
from typing import Any

import pytest
from autonoetic.llm_gateway import Message

from autonoetic_eval.harness.runs import identity_policy_version
from autonoetic_eval.mvp2.e04 import REPO, asks, pair_outcomes, render, review_reach, targets_met
from autonoetic_eval.mvp2.identity_replay import person_spans, scripted_people
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import identity


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


def _prompt(*chunks: str) -> list[Message]:
    body = "\n\n".join(f"[C{i}]\n{text}" for i, text in enumerate(chunks, start=1))
    return [
        Message("system", "You read one document for a personal memory assistant."),
        Message("user", f'<document title="t">\n{body}\n</document>'),
    ]


def _entities(answer: str | None) -> list[dict[str, Any]]:
    assert answer is not None
    return list(json.loads(answer)["entities"])


def test_every_identity_mention_in_text_is_a_scripted_span(world: Mvp2World) -> None:
    spans = person_spans(world.path)
    names = {s.name for s in spans}
    for row in identity.gold(world):
        for side in ("a", "b"):
            mention = row[side]
            if "char_start" in mention["evidence"]:
                assert mention["evidence"]["quote"] in names, mention["mention_id"]
    assert all(s.context and s.name in s.context for s in spans)


def test_the_scripted_model_names_people_found_in_a_chunk(world: Mvp2World) -> None:
    respond = scripted_people(world.path)
    mention = next(
        row[side]
        for row in identity.gold(world)
        for side in ("a", "b")
        if row[side]["kind"] == "document"
    )
    text = (world.path / mention["evidence"]["text"]).read_text(encoding="utf-8")
    found = _entities(respond("stub", _prompt("Nothing about anyone here.", text), None))
    named = {e["name"]: e for e in found}
    assert mention["name"] in named
    entity = named[mention["name"]]
    assert entity["type"] == "person" and entity["chunk"] == "C2"
    assert entity["quote"] in text  # the verifier checks the quote against the chunk
    assert len({e["ref"] for e in found}) == len(found)


def test_the_scripted_model_names_nobody_in_unknown_text_and_ignores_other_prompts(
    world: Mvp2World,
) -> None:
    respond = scripted_people(world.path)
    assert _entities(respond("stub", _prompt("Ali Khan and Sara Ahmed met."), None)) == []
    assert respond("stub", [Message("user", "You answer a user's question")], None) is None


def test_targets_and_review_reach_follow_the_outputs(world: Mvp2World) -> None:
    rows = identity.gold(world)
    oracle = identity.oracle(rows)
    assert targets_met(identity.score(rows, oracle)) == {
        "false_merge_rate<=0.02": True,
        "pairwise_f1>=0.85": True,
    }
    assert pair_outcomes(rows, oracle) == []
    stub = identity.stub(rows)
    met = targets_met(identity.score(rows, stub))
    assert met == {"false_merge_rate<=0.02": True, "pairwise_f1>=0.85": False}
    same = [r for r in rows if r["same"]]
    assert len(pair_outcomes(rows, stub)) == len(same)
    # Nothing merged, every same-person pair asked: all of them reached the user.
    asked = {"clusters": {}, "bands": {r["pair_id"]: "ask_user" for r in same}}
    reach = review_reach(rows, asked)
    different = [r for r in rows if not r["same"]]
    assert reach == {
        "same_pairs": len(same),
        "merged": 0,
        "asked": len(same),
        "merged_or_asked_rate": 1.0,
        "different_pairs": len(different),
        "asked_different": 0,
    }
    # Asks about two different people are counted (M3-26): declined, never merged.
    everyone = {"clusters": {}, "bands": {r["pair_id"]: "ask_user" for r in rows}}
    assert review_reach(rows, everyone)["asked_different"] == len(different) > 0


def test_asks_are_reported_beside_e04() -> None:
    """The questions open for the user, the pairs behind them and questions per true pair."""
    world = {
        "review_reach": {"same_pairs": 40},
        "diagnostics": {
            "tables": {
                "review_items_by_status": {"unread": 10, "withdrawn": 3},
                "candidates_by_status": {"needs_review": 25, "separate": 90},
                "review_item_times": ["2026-03-01T09:00:00", "2026-03-01T10:00:00"],
            }
        },
    }
    got = asks(world)
    assert got.pop("budget")["created"] == 2
    assert got == {
        "questions": 10,
        "open_pairs": 25,
        "same_pairs": 40,
        "questions_per_same_pair": 0.25,
    }
    empty = asks({"review_reach": {"same_pairs": 0}, "diagnostics": {"tables": {}}})
    assert empty.pop("budget")["created"] == 0
    assert empty == {
        "questions": 0,
        "open_pairs": 0,
        "same_pairs": 0,
        "questions_per_same_pair": 0.0,
    }


def test_the_report_names_the_policy_version_the_run_used() -> None:
    version = identity_policy_version(REPO)
    assert version == "identity-policy-v1.2"
    results = {"dataset_version": "d", "git_sha": "s", "identity_policy_version": version}
    assert f"identity policy `{version}`" in render({**results, "worlds": [], "targets": {}})


def test_questions_are_measured_against_the_insight_budget() -> None:
    from autonoetic_eval.mvp2.e04 import budget_load

    hours = [f"2026-03-01T{h:02d}:00:00" for h in range(12)] + ["2026-03-02T11:30:00"]
    load = budget_load(hours)
    assert load["insights_per_day"] == 10 and load["created"] == 13
    assert load["days_with_questions"] == 2 and load["busiest_day"] == 12
    assert load["peak_per_24h"] == 12  # 00:00 drops out at 24:00, 11:30 the next day is in
    assert load["over_budget"] == 2
    assert budget_load([])["peak_per_24h"] == 0
