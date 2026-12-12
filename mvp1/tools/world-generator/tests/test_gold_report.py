"""DS5/DS6: the §5.6 gold-set sizes across worlds (gold_report.py), on DEV-02 and DEV-03 built
from their specifications: the totals scale with the worlds read, every row and sample is
reported, a short set fails, and the locked test or a changed world is refused."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from autonoetic_worldgen.audit import AuditError
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.gold_report import SizeRow, gold_report, main, render
from autonoetic_worldgen.google_build import build_google
from autonoetic_worldgen.layout import LockedPartitionError

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-02", "dev-03")


@pytest.fixture(scope="module")
def worlds(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[Path]]:
    root = tmp_path_factory.mktemp("report")
    paths = []
    for name in WORLDS:
        path = root / name
        shutil.copytree(DATASETS / "worlds" / name / "spec", path / "spec")
        build_world(path)
        build_google(path)
        paths.append(path)
    yield paths


def test_the_report_sizes_every_set_against_its_target(worlds: list[Path]) -> None:
    report = gold_report(worlds)
    assert report.problems == []
    rows = {row.gold_set: row for row in report.sizes}
    identity = rows["DS5a identity_gold"]
    assert identity.target == 60 * len(worlds)  # §5.6: 300 across five worlds
    assert identity.counts == {"dev-02": 60, "dev-03": 60}
    assert "initials" in identity.breakdown and "nickname" in identity.breakdown
    assert rows["DS5b relation gold"].target == 40 * len(worlds)
    for sample in report.samples:  # 20%, at least one row per reason or predicate
        for world, sampled in sample.sampled.items():
            assert sampled >= 0.2 * sample.of[world]


def test_the_report_renders_a_table_and_writes_it(worlds: list[Path], tmp_path: Path) -> None:
    text = render(gold_report(worlds))
    row = "| DS5a identity_gold | mention pairs | 60 | 60 | 120 | 120 (≥ 60 per world) | yes |"
    assert row in text
    assert "Every §5.6 size is met." in text
    out = tmp_path / "gold-sizes.md"
    assert main([*map(str, worlds), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == text


def test_a_short_set_is_reported_and_fails() -> None:
    row = SizeRow("DS6b conflict set", "conflicts", {"a": 30, "b": 5}, 40, {"b": 8})
    assert row.short() == [
        "DS6b conflict set: 35 conflicts, expected 40",
        "DS6b conflict set: b has 5 conflicts, expected 8",
    ]


def test_the_report_refuses_a_changed_or_locked_world(worlds: list[Path], tmp_path: Path) -> None:
    world = tmp_path / "dev-02"
    shutil.copytree(worlds[0], world)
    (world / "mvp2" / "gold" / "identity.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(AuditError, match="doesn't match"):
        gold_report([world])
    assert main([str(world)]) == 1
    path = world / "spec" / "world.yaml"
    spec = path.read_text(encoding="utf-8")
    path.write_text(spec.replace("partition: development", "partition: locked_test"), "utf-8")
    with pytest.raises(LockedPartitionError):
        gold_report([world])
    assert main([str(world)]) == 2


def test_the_report_sizes_the_ds6_sets(worlds: list[Path]) -> None:
    """DS6a meetings (at least 8 per world, with their variants), DS6b conflicts (40 across five
    worlds), DS6c forgetting and DS6d longitudinal (60), DS6e reranking (50)."""
    report = gold_report(worlds)
    rows = {row.gold_set: row for row in report.sizes}
    n = len(worlds)
    assert rows["DS6a meeting gold"].target == 8 * n
    assert all(c >= 8 for c in rows["DS6a meeting gold"].counts.values())
    assert "counterfactual variants" in rows["DS6a meeting gold"].breakdown
    assert rows["DS6b conflict set"].target == 8 * n
    assert rows["DS6c forgetting set"].target == 12 * n
    assert "false_premise" in rows["DS6c forgetting set"].breakdown
    assert rows["DS6d longitudinal set"].target == 12 * n
    assert rows["DS6e reranking pairs"].target == 10 * n
    high = next(s for s in report.samples if s.gold_set.startswith("DS6a"))
    assert all(high.sampled[w] == 8 for w in high.sampled)  # 2 high scenarios x 4 rows
    assert report.problems == []


def test_the_report_sizes_the_email_extraction_gold(worlds: list[Path]) -> None:
    """DS2 extension: 60 claim, commitment and date spans per existing world, 130 per new one."""
    row = next(r for r in gold_report(worlds).sizes if r.gold_set.startswith("DS2"))
    assert row.per_world == {"dev-02": 60, "dev-03": 130} and row.target == 190
    assert row.counts["dev-02"] >= 60 and row.counts["dev-03"] >= 130
    assert not row.short()
