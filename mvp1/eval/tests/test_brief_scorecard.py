"""M13 brief scorecard on DEV-01's meeting gold, model-free: evidence packs built from the gold
(stale values the app could read marked "not current"), drafts read back as E21's brief shape."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from autonoetic.briefs.prompt import AnswerText, BriefAnswer, to_draft
from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter

from autonoetic_eval.brief_scorecard import (
    Packer,
    Versions,
    _judge_summary,
    evaluate,
    pool,
    read_back,
    structured,
)
from autonoetic_eval.mvp2.world import Mvp2World, at
from autonoetic_eval.scorers import brief as e21


def test_every_scenario_packs_and_stale_values_are_only_what_the_app_could_read(
    dev01: Path,
) -> None:
    world = Mvp2World.load(dev01)
    packer = Packer(world)
    stale = 0
    for row in world.scenarios():
        pack = packer.build(row).pack
        forbidden = set(row["forbidden"])
        for fact in pack.facts:
            if fact.current:
                continue
            stale += 1
            assert fact.value in forbidden
            source = fact.evidence.source
            assert world.learned_at[source] <= at(row["as_of"])
            assert not (row["variant"] == "gmail_disconnected" and source.startswith("gmail:"))
        assert all(f.value not in forbidden for f in pack.facts if f.current)
        assert {e.ref for e in pack.evidence().values()} == set(pack.evidence())
    assert stale > 0  # the packs do tempt the model


def test_the_structured_reference_reads_back_with_no_stale_value(dev01: Path) -> None:
    world = Mvp2World.load(dev01)
    packer = Packer(world)
    rows = world.scenarios()
    briefs = {}
    for row in rows:
        built = packer.build(row)
        briefs[e21.instance(row)] = read_back(structured(built), built, row)
    scored = e21.score(rows, {"briefs": briefs})
    assert scored["commitment_f1"] == 1.0 and scored["change_recall"] == 1.0
    assert scored["forbidden_claims"] == 0 and scored["misattributions"] == 0
    assert scored["missing_access_correct"] == 1.0


def test_a_text_that_states_a_value_that_is_not_current_is_a_forbidden_claim(
    dev01: Path,
) -> None:
    world = Mvp2World.load(dev01)
    packer = Packer(world)
    row = next(
        r for r in world.scenarios() if any(not f.current for f in packer.build(r).pack.facts)
    )
    built = packer.build(row)
    old = next(f for f in built.pack.facts if not f.current)
    answer = BriefAnswer(
        talking_points=[AnswerText(text=f"{old.label}: {old.value}", refs=[old.ref])]
    )
    brief = read_back(to_draft(answer, built.pack, "1").draft, built, row)  # v2 would remove it
    assert e21.score_one(row, brief)["forbidden_claims"] >= 1


def test_the_scorecard_runs_through_the_gateway_with_the_stub(dev01: Path) -> None:
    gateway = LlmGateway(
        adapters={"stub": StubAdapter()},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    rep = evaluate(dev01, gateway, with_structured=True)
    summary = rep["summary"]
    assert summary["instances"] == len(Mvp2World.load(dev01).scenarios())
    assert summary["failed"] == [] and summary["briefs"] == summary["instances"]
    assert summary["latency_s"]["generation_p95"] is not None
    assert rep["structured"]["commitment_f1"] == 1.0


def test_pooling_keeps_each_world_s_briefs_apart(dev01: Path) -> None:
    """Worlds share scenario IDs: pooled, a world with every brief right and one with none
    score half, not the last world's score."""
    gateway = LlmGateway(
        adapters={"stub": StubAdapter()},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    rep = evaluate(dev01, gateway, judge=False)
    rows = Mvp2World.load(dev01).scenarios()
    perfect = e21.oracle(rows)["briefs"]
    right = {
        "world_id": "w-right",
        "results": [dict(r, brief=perfect[r["instance"]]) for r in rep["results"]],
    }
    empty = {"world_id": "w-empty", "results": [dict(r, brief=None) for r in rep["results"]]}
    pooled = pool([right, empty], {"w-right": rows, "w-empty": rows})
    assert pooled["instances"] == 2 * len(rows)
    assert pooled["briefs"] == len(rows)
    assert pooled["e21"]["contextual_correctness"] == 0.5


def test_the_judge_rate_is_reported_over_every_item_and_over_assertions() -> None:
    def item(where: str, verdict: str) -> dict[str, str]:
        return {"where": where, "verdict": verdict}

    v1 = [  # judge_brief v1 judges everything
        item("talking_point 0", "supported"),
        item("narrative", "unsupported"),
        item("question 0", "unsupported"),
        item("participant 1", "supported"),
    ]
    one = _judge_summary(v1, [])
    assert (one["supported_rate"], one["supported_rate_all_items"]) == (0.5, 0.5)
    assert one["supported_rate_assertions"] == 0.5 and one["not_judged"] == 0
    v2 = [  # judge_brief v2 leaves questions and participant roles out
        item("talking_point 0", "supported"),
        item("narrative", "unsupported"),
        item("question 0", "not_judged"),
        item("participant 1", "not_judged"),
    ]
    two = _judge_summary(v2, [])
    assert two["items"] == 2 and two["not_judged"] == 2
    assert (two["supported_rate"], two["supported_rate_assertions"]) == (0.5, 0.5)
    assert two["supported_rate_all_items"] == 0.25


def test_the_scorecard_runs_with_v2_prompts(dev01: Path) -> None:
    gateway = LlmGateway(
        adapters={"stub": StubAdapter()},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    rep = evaluate(dev01, gateway, only={"m01/base"}, versions=Versions("2", "2"))
    assert rep["summary"]["instances"] == 1 and rep["summary"]["failed"] == []


def test_the_scorecard_refuses_r8s_own_prompt(
    dev01: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """R8's ``meeting-brief-v1`` answers from R8's slots, not the scorecard's pack: the
    scorecard measures brief v1 and v2 only."""
    from autonoetic.config import get_settings

    from autonoetic_eval.brief_scorecard import main

    monkeypatch.setenv("AUTONOETIC_BRIEF_PROMPT_VERSION", "meeting-brief-v1")
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit) as stopped:
            main([str(dev01), "--no-judge"])
    finally:
        get_settings.cache_clear()
    assert stopped.value.code == 2
    assert "R8's own prompt" in capsys.readouterr().err
