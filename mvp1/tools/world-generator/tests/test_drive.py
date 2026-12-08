"""F12 Drive part: DEV-02's Drive renders to the §5.3 plan, every version parses back to its
transcript, every gold item resolves to its evidence, and the mock Drive serves it."""

import json
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from autonoetic.ingestion.inspect import FileKind, inspect_upload
from autonoetic.parsing.parsers import parse
from autonoetic.parsing.quality import char_f1
from autonoetic_mock_providers import MockState

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.drive_render import BOM
from autonoetic_worldgen.google_build import build_google, check_google

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
_WS = re.compile(r"\s+")


def copy_spec(tmp: Path) -> Path:
    world = tmp / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", world / "spec")
    return world


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = copy_spec(tmp_path_factory.mktemp("drive"))
    build_world(path)
    build_google(path)
    yield path


def files(world: Path) -> list[dict[str, Any]]:
    return jsonl(world / "mvp2" / "drive_files.jsonl")


def parsed_text(world: Path, content: str) -> str:
    data = (world / content).read_bytes()
    extension = content.rsplit(".", 1)[1]
    kind = FileKind.CSV if extension == "csv" else inspect_upload(data, f"f.{extension}").kind
    return parse(kind, data).text


def test_drive_meets_the_plan(world: Path) -> None:
    index = files(world)
    picked = [f for f in index if f["picked"]]
    assert len(picked) == 10 and len(index) - len(picked) == 4
    readable = [f for f in picked if not f["export_too_large"]]
    assert Counter(f["kind"] for f in readable) == {"doc": 3, "sheet": 1, "pdf": 3, "docx": 2}
    edited = [f for f in readable if f["kind"] == "doc"]
    assert all(any(1 <= len(v["changes"]) <= 3 for v in f["versions"][1:]) for f in edited)
    tagged = [f for f in picked if f["authority"] == "authoritative_issuer"]
    assert len(tagged) == 1 and tagged[0]["kind"] in ("pdf", "docx")
    too_large = [f for f in index if f["export_too_large"]]
    assert len(too_large) == 1 and too_large[0]["google_type"] and too_large[0]["picked"]
    resource = json.loads(
        (world / "drive" / "files" / f"{too_large[0]['file_id']}.json").read_text("utf-8")
    )
    assert resource["mock"] == {"export_too_large": True}
    pick = json.loads((world / "drive" / "picker.json").read_text("utf-8"))
    assert pick["action"] == "picked"
    assert {d["id"] for d in pick["docs"]} == {f["file_id"] for f in picked}
    assert set(pick["unpicked"]) == {f["file_id"] for f in index if not f["picked"]}
    ops = Counter(step["drive"]["op"] for step in jsonl(world / "drive" / "changes.jsonl"))
    assert ops == {"edit": 3, "trash": 2, "restore": 1, "unshare": 1}
    unshare = next(
        s for s in jsonl(world / "drive" / "changes.jsonl") if s["drive"]["op"] == "unshare"
    )
    assert unshare["unshared_status"] == 403


def test_exports_look_like_google_exports(world: Path) -> None:
    for file in files(world):
        for version in file["versions"]:
            data = (world / version["content"]).read_bytes()
            if file["kind"] == "doc":
                assert data.startswith(BOM) and b"\r\n" in data and b"\n\n" not in data
            elif file["kind"] == "sheet":
                assert data.endswith(b"\r\n") and not data.startswith(BOM)
            elif file["kind"] == "pdf":
                assert data.startswith(b"%PDF-")
            else:
                assert data.startswith(b"PK")


def test_every_version_parses_to_its_transcript(world: Path) -> None:
    evidence = [
        e for e in jsonl(world / "mvp2" / "evidence.jsonl") if e["provider"] == "google_drive"
    ]
    for file in files(world):
        for version in file["versions"]:
            text = parsed_text(world, version["content"])
            transcript = (world / version["transcript"]).read_text(encoding="utf-8")
            assert char_f1(text, transcript) >= 0.99, (file["key"], version["version"])
            for row in evidence:
                if row["item_id"] == file["file_id"] and row["version"] == version["version"]:
                    assert transcript[row["char_start"] : row["char_end"]] == row["quote"]
                    assert _WS.sub(" ", row["quote"]) in _WS.sub(" ", text)


def test_every_drive_gold_item_resolves_to_its_evidence(world: Path) -> None:
    planned: set[tuple[str, str]] = set()
    displays: dict[tuple[str, str], str] = {}
    for row in jsonl(world / "mvp2" / "ledger.jsonl"):
        statements = (
            [(row["fact_id"], row)]
            if row["type"] == "statement"
            else [(row["fact_id"], s) for s in row["statements"]]
            if row["type"] == "fact"
            else []
        )
        for fact_id, statement in statements:
            for source in statement["stated_in"]:
                if source.startswith("drive:"):
                    planned.add((fact_id, source))
                    displays[(fact_id, source)] = statement["display"]
    evidence = [
        e for e in jsonl(world / "mvp2" / "evidence.jsonl") if e["provider"] == "google_drive"
    ]
    assert {(e["ref"], e["source"]) for e in evidence} == planned
    for row in evidence:
        assert displays[(row["ref"], row["source"])] == row["quote"]
        assert row["independent"] and row["origin_fingerprint"] == f"google_drive:{row['item_id']}"
    index = {f["file_id"]: f for f in files(world)}
    hidden = {e["ref"] for e in evidence if not index[e["item_id"]]["picked"]}
    assert hidden == {"qa-salary-band", "hannah-rent", "qa-final-interviews", "holiday-flights"}
    assert not any(e["visible_at_connect"] for e in evidence if e["ref"] in hidden)
    assert not [e for e in evidence if index[e["item_id"]]["export_too_large"]]


def test_the_mock_drive_serves_the_files(world: Path) -> None:
    state = MockState.from_world(world).drive
    index = {f["file_id"]: f for f in files(world)}
    assert set(state.files) == set(index)
    assert state.export_too_large == {i for i, f in index.items() if f["export_too_large"]}
    for file_id, file in index.items():
        first = file["versions"][0]
        assert state.current[file_id] == 1
        served = state.files[file_id]
        assert served["mimeType"] == file["mimeType"] and "mock" not in served
        if not file["google_type"]:  # the mock derives size and md5 from the binary
            assert int(served["size"]) == len((world / first["content"]).read_bytes())
    state.pick(
        [d["id"] for d in json.loads((world / "drive" / "picker.json").read_text("utf-8"))["docs"]]
    )
    for step in jsonl(world / "drive" / "changes.jsonl"):
        if "unshared_status" in step:
            state.set_unshared_status(step["unshared_status"])
        state.apply_change(step["drive"])
    by_key = {f["key"]: i for i, f in index.items()}
    assert state.files[by_key["team-rota"]]["trashed"] is True
    assert state.files[by_key["uat-test-plan"]]["trashed"] is False
    assert state.unshared == {by_key["nw-dpa"]} and state.unshared_status == 403
    assert {i for i, v in state.current.items() if v == 2} == {
        by_key["sprint-plan"],
        by_key["workshop-notes"],
        by_key["backlog"],
    }


def test_the_seed_decides_the_file_ids(world: Path, tmp_path: Path) -> None:
    other = copy_spec(tmp_path)
    path = other / "spec" / "world.yaml"
    path.write_text(path.read_text("utf-8").replace("seed: 202", "seed: 203"), encoding="utf-8")
    build_google(other)
    ids = {f["key"]: f["file_id"] for f in files(world)}
    moved = {f["key"]: f["file_id"] for f in files(other)}
    assert ids.keys() == moved.keys() and all(ids[k] != moved[k] for k in ids)
    assert all(re.fullmatch(r"1[A-Za-z0-9_-]{32}", i) for i in ids.values())


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "changes: [blp-sprint8-end]}",
            "changes: []}",
            "changes ['blp-sprint8-end'], declared []",
        ),
        (
            '      - {version: 2, at: "2026-03-30T10:00:00+01:00", changes: [blp-sprint8-end]}',
            '      - {version: 2, at: "2026-03-10T10:00:00+00:00", changes: [blp-sprint8-end]}',
            "edits happen after the connection",
        ),
        (
            '    picked: false\n    versions:\n      - {version: 1, at: "2026-03-08',
            '    picked: true\n    versions:\n      - {version: 1, at: "2026-03-08',
            "11 picked files, expected 10",
        ),
        (
            '      - p: "Full export of appointment records for the three pilot clinics."',
            '      - p: "Full export: {{nws-pilot-sites}}."',
            "no statement of",
        ),
        (
            "op: trash, file: uat-test-plan",
            'op: rename, file: uat-test-plan, name: "UAT plan"',
            "is not in the trash",
        ),
        (
            "op: unshare, file: nw-dpa, status: 403",
            "op: unshare, file: nw-dpa, status: 404",
            "no file is unshared with a 403",
        ),
        (
            "    owner: felix\n",
            "    owner: nobody\n",
            "unknown owner",
        ),
        (
            '      - p: "Sprint goal: {{blp-sprint8-goal}}."',
            '      - p: "Sprint goal: {{blp-sprint8-goal}}, reviewed on 3 April."',
            "unplanned date",
        ),
    ],
)
def test_checks_catch_planted_mistakes(tmp_path: Path, old: str, new: str, expected: str) -> None:
    world = copy_spec(tmp_path)
    path = world / "spec" / "mvp2" / "drive.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = check_google(world)
    assert any(expected in p for p in problems), problems
