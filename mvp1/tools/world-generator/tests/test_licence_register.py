"""OTH-13, OTH-14: the dataset licence register lists every dataset the project uses, with the
licence its own files record (datasets/LICENCES.md)."""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[4]
DATASETS = REPO / "mvp1" / "datasets"
REGISTER = DATASETS / "LICENCES.md"


def _rows() -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    in_table = False
    for line in REGISTER.read_text(encoding="utf-8").splitlines():
        if line.startswith("| Dataset |"):
            in_table = True
            continue
        if in_table and line.startswith("|---"):
            continue
        if in_table and line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            rows[cells[0]] = cells
        elif in_table:
            break
    return rows


def _spdx(licence: str) -> str:
    match = re.match(r"[A-Za-z0-9.+-]+", licence.strip().strip('"'))
    assert match, licence
    return match.group(0)


def test_every_world_in_the_split_manifest_has_a_row() -> None:
    manifest = yaml.safe_load((DATASETS / "split-manifest.yaml").read_text(encoding="utf-8"))
    rows = _rows()
    for world in manifest["worlds"]:
        world_id = world["world_id"]
        if world["partition"] == "locked_test":
            assert "test-01..03" in rows
            continue
        assert world_id in rows, f"{world_id} has no row in LICENCES.md"
        assert rows[world_id][1] == world["partition"]


def test_a_worlds_licence_matches_the_one_its_specification_records() -> None:
    rows = _rows()
    worlds = [path.parent.parent for path in (DATASETS / "worlds").glob("*/spec/world.yaml")]
    assert worlds
    for world in worlds:
        spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
        recorded = _spdx(spec["persona_seed"]["licence"])
        assert _spdx(rows[world.name][2]) == recorded, world.name


def test_the_fixture_and_model_selection_datasets_are_registered_and_exist() -> None:
    rows = _rows()
    assert (DATASETS / "injection" / "fixtures.yaml").is_file()
    assert "injection-fixtures" in rows
    assert (REPO / "model-eval" / "datasets").is_dir()
    assert "never validation" in rows["rpwc-v2"][1]  # OTH-14: model selection and smoke only


def test_an_unused_dataset_is_marked_unused() -> None:
    assert "not used" in _rows()["matraix-personas"][1]
