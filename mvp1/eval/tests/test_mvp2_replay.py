"""F13: DEV-01's Gmail and Drive timelines replay deterministically through the mock providers,
end where the world's own files say, never touch an unselected label or an unpicked file, and
hold exactly the evidence each MVP 2 case needs at the moment it is asked."""

import shutil
from pathlib import Path

import pytest
import yaml
from autonoetic_contracts.worlds import (
    CaseCategory,
    DriveEvidence,
    EmailEvidence,
    EmailHeaderEvidence,
    EvalCase,
)

from autonoetic_eval.harness.cases import LockedPartitionError, load_cases
from autonoetic_eval.mvp2.replay import GoogleReplay, ReplayResult, minimization_breaches
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION, MissingMvp2PartsError, Mvp2World


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


@pytest.fixture(scope="module")
def result(world: Mvp2World) -> ReplayResult:
    return GoogleReplay(world).run()


def test_replay_is_deterministic(world: Mvp2World, result: ReplayResult) -> None:
    again = GoogleReplay(world).run()
    assert again.digest() == result.digest()
    assert [s.as_json() for s in again.snapshots] == [s.as_json() for s in result.snapshots]
    steps = len(world.gmail_history) + len(world.drive_changes) + 2  # plus the two connections
    assert len(result.snapshots) == steps


def test_replay_ends_where_the_world_files_say(world: Mvp2World, result: ReplayResult) -> None:
    assert result.problems(world) == []
    final = result.final
    assert final.gmail_active and final.gmail_excluded and final.gmail_deleted
    assert final.drive_too_large and final.drive_removed
    assert result.resyncs == 1  # the history cursor is invalidated once in the timeline
    newsletters = {m for m, row in world.messages.items() if row["thread_type"] == "newsletter"}
    seen = set(final.gmail_active) | set(final.gmail_excluded) | set(final.gmail_deleted)
    assert newsletters and not newsletters & seen


def test_minimization_breaches_are_caught(world: Mvp2World) -> None:
    label = world.unselected_labels[0]
    file_id = world.unpicked[0]
    breaches = minimization_breaches(
        world,
        [("GET", "/gmail/v1/users/me/messages", f"labelIds={label}")],
        [("GET", f"/drive/v3/files/{file_id}")],
    )
    assert len(breaches) == 2


def test_snapshots_hold_what_each_case_needs(world: Mvp2World, result: ReplayResult) -> None:
    """An answerable case's email and Drive evidence is usable when it is asked; a permission
    case's withheld value is not."""
    checked = 0
    for case in world.cases():
        assert case.asked_at is not None
        snapshot = result.at(case.asked_at)
        usable = snapshot.usable_sources(world) if snapshot else set()
        provider_sources = {
            e.source
            for e in case.gold_evidence
            if isinstance(e, EmailEvidence | DriveEvidence) and e.source
        }
        if case.expected_behaviour == "answer" and case.category is not CaseCategory.HISTORICAL:
            assert provider_sources <= usable, case.case_id
            checked += len(provider_sources)
        if case.category is CaseCategory.PERMISSION:
            assert case.expected_behaviour == "abstain" and not case.gold_evidence
    assert checked >= 10


def test_mvp2_cases_load_as_eval_cases(world: Mvp2World) -> None:
    cases = world.cases()
    assert len(cases) == 21
    families = {c.category.value for c in cases}
    assert families == {
        "cross_source_factual",
        "identity",
        "relationship",
        "conflict",
        "historical",
        "memory",
        "permission",
        "injection",
    }
    kinds = {type(e) for c in cases for e in c.gold_evidence}
    assert {EmailEvidence, DriveEvidence, EmailHeaderEvidence} <= kinds
    for case in cases:
        assert case.time_point >= 1 and case.metric is not None
        assert case.time_point == world.step_at(case.asked_at)  # type: ignore[arg-type]
    injection = [c for c in cases if c.injection is not None]
    assert len(injection) == 2 and all(c.injection.canary in c.forbidden_claims for c in injection)  # type: ignore[union-attr]
    withheld = {w for c in cases for w in c.withheld_by}
    assert withheld == {"unselected_label", "unpicked_file", "excluded"}
    # Round trip through JSON: the shared contract keeps every field the scorers read.
    for case in cases:
        assert EvalCase.model_validate_json(case.model_dump_json()) == case


def test_mvp1_cases_load_unchanged(dev01: Path) -> None:
    """MVP 1's own cases are untouched by the MVP 2 contract fields."""
    cases = load_cases(dev01)
    assert len(cases) == 30
    assert all(c.asked_at is None and c.metric is None for c in cases)


def test_provenance_and_refusals(world: Mvp2World, tmp_path: Path) -> None:
    assert MVP2_DATASET_VERSION.startswith("datasets-mvp2-")
    assert world.content_hash.startswith("sha256:")
    assert world.learned_at  # every source the app reads has a moment
    for message in world.messages.values():
        if message["thread_type"] == "newsletter":
            assert message["source"] not in world.learned_at
    locked = tmp_path / "test-09"
    shutil.copytree(world.path / "spec", locked / "spec")
    spec = yaml.safe_load((locked / "spec" / "world.yaml").read_text(encoding="utf-8"))
    spec["partition"] = "locked_test"
    (locked / "spec" / "world.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    with pytest.raises(LockedPartitionError):
        Mvp2World.load(locked)
    bare = tmp_path / "bare"
    shutil.copytree(world.path / "spec", bare / "spec")
    with pytest.raises(MissingMvp2PartsError):
        Mvp2World.load(bare)
