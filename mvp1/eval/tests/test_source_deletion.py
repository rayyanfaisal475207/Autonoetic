"""E12 after source-scope deletion on DEV (REQ-4.21-01, MVP 1-3 completion R3).

Each DEV world is replayed through the API (uploads, new versions, item deletions, the calendar
connection and its changes). Then the user deletes every source's data. Every source request
must complete at zero residue in every store, and no item of any source may be left. The DEV
partition only: VAL and TEST are never replayed here.
"""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from autonoetic_worldgen.build import build_world

from autonoetic_eval.harness.replay import WorldReplay
from autonoetic_eval.harness.scripted import stub_stack

pytestmark = pytest.mark.integration
DATASETS = Path(__file__).resolve().parents[2] / "datasets"
DEV = ("dev-01", "dev-02", "dev-03")


@pytest.fixture(scope="module", params=DEV)
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("world") / str(request.param)
    shutil.copytree(DATASETS / "worlds" / str(request.param) / "spec", path / "spec")
    build_world(path)
    yield path


def test_source_scope_deletion_leaves_zero_residue_on_dev(
    world: Path, database: Any, chroma_url: str, tmp_path: Path
) -> None:
    with stub_stack(world, database, chroma_url, tmp_path / "objects") as stack:
        replay = WorldReplay(world, stack, tag=f"srcdel-{world.name}")
        replay.start()
        for step in replay.timeline:
            replay.apply(step)
        assert replay.deletion_residue()["residue"] == 0  # the timeline's own deletions
        e12 = replay.delete_every_source()
    assert e12["sources"] >= 2  # the uploads and at least one calendar
    assert e12["items"] > 0
    assert e12["completed"] == e12["sources"]
    assert (e12["residue"], e12["items_left"]) == (0, 0)  # E12
