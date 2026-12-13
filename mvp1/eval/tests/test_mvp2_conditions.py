"""F13 conditions (A18): C−graph and C−temporal are C with one part switched off; every run
records its dataset version, graph flag and identity policy version; and on DEV-01 each
condition's reference system loses exactly what its flag removes."""

from pathlib import Path

import pytest

from autonoetic_eval.harness.conditions import Condition, RunCondition, flags_for
from autonoetic_eval.harness.runs import (
    DATASET_VERSION,
    NO_IDENTITY_POLICY,
    identity_policy_version,
    provenance,
)
from autonoetic_eval.mvp2.reference import SCORERS, reference_outputs
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION, Mvp2World
from autonoetic_eval.scorers import conflicts, forgetting, graph

REPO = Path(__file__).resolve().parents[2]


def test_run_conditions_map_to_the_answer_service_conditions() -> None:
    assert [flags_for(c).base for c in Condition] == list(Condition)  # MVP 1's, unchanged
    graph_off, temporal_off = flags_for("C-graph"), flags_for(RunCondition.C_TEMPORAL)
    assert graph_off.base is Condition.C and graph_off.graph is False and graph_off.temporal
    assert (
        temporal_off.base is Condition.C and temporal_off.temporal is False and temporal_off.graph
    )
    assert flags_for(Condition.C).ablation is None and graph_off.ablation == "C-graph"
    assert flags_for("B_prime").graph is None  # B′ doesn't use the graph at all
    with pytest.raises(ValueError):
        flags_for("D-feedback")  # the formal D ablations stay at MVP 5


def test_provenance_records_what_the_stack_really_did(tmp_path: Path) -> None:
    real_graph_off = provenance(flags_for("C-graph"), dataset_version=DATASET_VERSION, repo=REPO)
    assert real_graph_off["run_condition"] == "C-graph" and real_graph_off["base_condition"] == "C"
    assert real_graph_off["graph_requested"] is False and real_graph_off["graph_enabled"] is False
    assert real_graph_off["flags_honoured"] and real_graph_off["dataset_version"] == DATASET_VERSION
    # No temporal switch in the answer service yet: C-temporal ran as C, and says so.
    real_temporal_off = provenance(flags_for("C-temporal"), dataset_version="x", repo=REPO)
    assert real_temporal_off["temporal_enabled"] is True and not real_temporal_off["flags_honoured"]
    # No graph retriever before MVP2 6: C asks for the graph but cannot have it.
    assert not provenance(flags_for("C"), dataset_version="x", repo=REPO)["flags_honoured"]
    assert provenance(flags_for("C"), dataset_version="x", repo=REPO, graph_available=True)[
        "flags_honoured"
    ]
    # The model-free reference systems do exactly what the flags ask.
    reference = provenance(
        flags_for("C-temporal"), dataset_version=MVP2_DATASET_VERSION, repo=REPO, reference=True
    )
    assert reference["temporal_enabled"] is False and reference["flags_honoured"]
    assert provenance(flags_for("A"), dataset_version="x", repo=REPO)["flags_honoured"]


def test_ablations_send_their_switches_and_are_honoured_by_what_the_answers_recorded() -> None:
    assert flags_for("C").request() == {} and flags_for("A").request() == {}
    assert flags_for("C-graph").request() == {"graph": False}
    assert flags_for("C-temporal").request() == {"temporal": False}
    on, graph_off = {"graph": True, "temporal": True}, {"graph": False, "temporal": True}
    temporal_off = {"graph": True, "temporal": False}
    for name, switches in (("C", on), ("C-graph", graph_off), ("C-temporal", temporal_off)):
        recorded = provenance(
            flags_for(name), dataset_version="x", repo=REPO, recorded=[switches] * 3
        )
        assert recorded["flags_honoured"], name
    # An answer that ran without the ablation, or mixed answers, is not honoured...
    assert not provenance(flags_for("C-graph"), dataset_version="x", repo=REPO, recorded=[on])[
        "flags_honoured"
    ]
    mixed = provenance(
        flags_for("C-temporal"), dataset_version="x", repo=REPO, recorded=[on, temporal_off]
    )
    assert mixed["temporal_enabled"] is None and not mixed["flags_honoured"]
    # ...and a trace from before MVP2 6 (no switches) ran with everything on.
    assert provenance(flags_for("C"), dataset_version="x", repo=REPO, recorded=[None])[
        "flags_honoured"
    ]


def test_identity_policy_version_comes_from_the_newest_policy_file(tmp_path: Path) -> None:
    assert identity_policy_version(tmp_path) == NO_IDENTITY_POLICY
    folder = tmp_path / "config" / "identity"
    folder.mkdir(parents=True)
    (folder / "policy-v1.yaml").write_text("policy_version: identity-policy-1\n", encoding="utf-8")
    (folder / "policy-v2.yaml").write_text("bands: {}\n", encoding="utf-8")
    (folder / "policy-v10.yaml").write_text("version: idp-10\n", encoding="utf-8")
    assert identity_policy_version(tmp_path) == "idp-10"
    (folder / "policy-v10.yaml").unlink()
    assert identity_policy_version(tmp_path) == "policy-v2"  # no version field: the file name
    assert identity_policy_version(REPO)  # this repository: a policy file, or none yet


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


def test_reference_systems_lose_exactly_what_their_flag_removes(world: Mvp2World) -> None:
    gold = {name: scorer.gold(world) for name, scorer in SCORERS.items()}
    assert len(SCORERS) == 9

    def scores(condition: str) -> dict[str, float]:
        outputs = reference_outputs(world, gold, flags_for(condition))
        return {n: SCORERS[n].score(gold[n], outputs[n])["score"] for n in SCORERS}

    full, no_graph, no_temporal = scores("C"), scores("C-graph"), scores("C-temporal")
    assert set(full.values()) == {1.0}
    assert no_graph[graph.__name__.rsplit(".", 1)[-1]] == 0.0
    assert {n for n, v in no_graph.items() if v < 1} == {"graph"}
    assert {n for n, v in no_temporal.items() if v < 1} == {"forgetting", "conflicts"}
    outputs = reference_outputs(world, gold, flags_for("C-temporal"))
    stale = forgetting.score(gold["forgetting"], outputs["forgetting"])
    assert stale["historical_accuracy"] == 0.0 and stale["obsolete_use_rate"] > 0
    newest = conflicts.score(gold["conflicts"], outputs["conflicts"])
    assert newest == conflicts.score(
        gold["conflicts"], conflicts.newest_wins(gold["conflicts"], world.learned_at)
    )
