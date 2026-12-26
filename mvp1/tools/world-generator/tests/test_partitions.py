"""TC-OTH-04: no person, text or world is in two partitions (partitions.py)."""

import shutil
from pathlib import Path

import pytest
import yaml

from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.partitions import check_partitions, main
from autonoetic_worldgen.spec import load_spec

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
MANIFEST = DATASETS / "split-manifest.yaml"
WORLDS = ("dev-01", "dev-02", "dev-03", "val-01", "val-02", "val-03", "val-04")
TEXT = (
    "The storage room behind the gym is locked at six. Bring the wheeled boxes back before then, "
    "check the list on the door, sign it, and leave the spare key with the caretaker, who goes "
    "home at half past six and won't wait for anyone."
)


@pytest.fixture
def worlds(tmp_path: Path) -> list[Path]:
    """Two worlds as far as the check needs them: a specification and one text each."""
    paths = []
    for world_id, name in (("dev-02", "handover"), ("val-04", "notice")):
        path = tmp_path / world_id
        shutil.copytree(DATASETS / "worlds" / world_id / "spec", path / "spec")
        (path / "transcripts" / name).mkdir(parents=True)
        paths.append(path)
    return paths


def _write(world: Path, text: str) -> None:
    folder = next((world / "transcripts").iterdir())
    (folder / "v1.txt").write_text(text, encoding="utf-8")


def _exceptions(path: Path, *pairs: list[str]) -> Path:
    path.write_text(
        yaml.safe_dump({"accepted": [{"reason": "a test", "pairs": list(pairs)}]}), "utf-8"
    )
    return path


def test_people_are_in_one_partition_only() -> None:
    seen: dict[str, str] = {}
    for world_id in WORLDS:
        partition = world_id.split("-")[0]
        for person in load_spec(DATASETS / "worlds" / world_id / "spec").persona.people:
            assert seen.setdefault(person.name.casefold(), partition) == partition, person.name


def test_different_texts_pass(worlds: list[Path]) -> None:
    _write(worlds[0], TEXT)
    _write(
        worlds[1],
        "Lunch orders close on Tuesday. Write your name, your class and what you can't eat, and "
        "put the form in the box by the stairs. The kitchen cooks for sixty people and has no "
        "room for late changes, so ask early if you are unsure.",
    )
    report = check_partitions(worlds, MANIFEST)
    assert report.problems == []
    assert report.texts > 2


def test_a_copied_text_with_new_numbers_and_dates_is_found(
    worlds: list[Path], tmp_path: Path
) -> None:
    _write(worlds[0], TEXT + " This holds from Monday 2 March 2026 for 14 days.")
    _write(worlds[1], TEXT + " This holds from Friday 8 May 2026 for 21 days.")
    problems = check_partitions(worlds, MANIFEST).problems
    assert len(problems) == 1
    assert "near-duplicate across partitions" in problems[0]

    pair = ["dev-02 document handover/v1", "val-04 document notice/v1"]
    accepted = check_partitions(worlds, MANIFEST, _exceptions(tmp_path / "ok.yaml", pair))
    assert accepted.problems == []
    assert len(accepted.accepted) == 1


def test_an_exception_that_matches_nothing_is_a_problem(worlds: list[Path], tmp_path: Path) -> None:
    _write(worlds[0], TEXT)
    pair = ["dev-02 document handover/v1", "val-04 document notice/v1"]
    report = check_partitions(worlds, MANIFEST, _exceptions(tmp_path / "old.yaml", pair))
    assert [p.split(":")[0] for p in report.problems] == ["unused exception"]


def test_a_world_in_the_wrong_partition_is_found(worlds: list[Path], tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.yaml"
    text = MANIFEST.read_text(encoding="utf-8")
    entries = yaml.safe_load(text)
    for entry in entries["worlds"]:
        if entry["world_id"] == "val-04":
            entry["partition"] = "development"
    entries["worlds"] = [e for e in entries["worlds"] if e["world_id"] != "dev-02"]
    manifest.write_text(yaml.safe_dump(entries), encoding="utf-8")
    problems = check_partitions(worlds, manifest).problems
    assert any("dev-02 is not in the split manifest" in p for p in problems)
    assert any("val-04 is validation in its specification" in p for p in problems)


def test_the_locked_partition_is_refused(worlds: list[Path]) -> None:
    spec = worlds[1] / "spec" / "world.yaml"
    text = spec.read_text(encoding="utf-8")
    spec.write_text(text.replace("partition: validation", "partition: locked_test"), "utf-8")
    with pytest.raises(LockedPartitionError):
        check_partitions(worlds, MANIFEST)
    assert main([str(w) for w in worlds] + ["--manifest", str(MANIFEST)]) == 2
