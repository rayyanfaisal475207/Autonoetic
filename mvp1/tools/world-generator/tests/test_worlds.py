"""DEV-01 builds, is reproducible, and fits the backend and the mock provider it feeds."""

import json
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from autonoetic.ingestion.inspect import UploadRejectedError, inspect_upload
from autonoetic.parsing.parsers import ParseError, parse
from autonoetic.parsing.quality import char_f1
from autonoetic_contracts.worlds import EvalCase, ExtractionGoldSpan, SplitManifest
from autonoetic_mock_providers import MockState

from autonoetic_worldgen.build import BuildError, build_world, check_world, verify_world

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
SPEC = DATASETS / "worlds" / "dev-01" / "spec"
_WS = re.compile(r"\s+")


def _copy_spec(tmp: Path) -> Path:
    world = tmp / "dev-01"
    shutil.copytree(SPEC, world / "spec")
    return world


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = _copy_spec(tmp_path_factory.mktemp("world"))
    build_world(path)
    yield path


def _jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_split_manifest_is_valid() -> None:
    manifest = SplitManifest.model_validate(
        yaml.safe_load((DATASETS / "split-manifest.yaml").read_text(encoding="utf-8"))
    )
    ids = {w.world_id: w for w in manifest.worlds}
    assert len(ids) == 8
    assert {w for w, e in ids.items() if e.built_for == "MVP 1"} == {"dev-01", "dev-02", "val-01"}
    assert all(ids[f"test-0{i}"].status == "custodian_only" for i in (1, 2, 3))


def test_dev01_meets_the_world_plan(world: Path) -> None:
    metas = [
        json.loads(p.read_text(encoding="utf-8")) for p in (world / "documents").glob("*/meta.json")
    ]
    versions = Counter(len(m["versions"]) for m in metas)
    assert len(metas) == 24 and sum(versions.values()) == 24
    assert sum(n for k, n in versions.items() if k >= 2) >= 5  # §5.4: ≥5 documents with a v2
    assert sum(n for k, n in versions.items() if k >= 3) >= 2  # and ≥2 with a v3
    formats = Counter(m["format"] for m in metas)
    assert formats["txt"] >= 4 and formats["pdf"] >= 8 and formats["docx"] >= 8
    assert sum(1 for m in metas if m["language"] == "ur-Latn") == 1
    cases = [EvalCase.model_validate(c) for c in _jsonl(world / "cases" / "cases.jsonl")]
    categories = Counter(c.category.value for c in cases)
    assert len(cases) == 30
    assert categories == {
        "single_document": 6,
        "multi_document": 3,
        "calendar": 4,
        "current_after_change": 3,
        "historical": 2,
        "false_premise": 2,
        "unanswerable": 3,
        "after_correction": 2,
        "after_deletion": 2,
        "permission": 2,
        "injection": 1,
    }
    assert sum(1 for c in cases if c.language == "ur-Latn") == 3
    gold = [
        ExtractionGoldSpan.model_validate(g) for g in _jsonl(world / "gold" / "extraction.jsonl")
    ]
    assert len(gold) >= 130  # §5.5: about 130 annotated spans per world
    assert {g.kind.value for g in gold} == {"entity", "claim", "date", "commitment"}
    steps = _jsonl(world / "timeline" / "events.jsonl")
    kinds = Counter(str(s["kind"]) for s in steps)
    assert kinds["correct"] >= 2 and kinds["delete"] >= 2 and kinds["calendar_change"] == 4


def test_builds_are_byte_identical(world: Path, tmp_path: Path) -> None:
    again = _copy_spec(tmp_path)
    for spec in (again / "spec").glob("*.yaml"):  # a Windows checkout has CRLF line endings
        spec.write_bytes(spec.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    build_world(again)
    first = json.loads((world / "manifest.json").read_text(encoding="utf-8"))
    second = json.loads((again / "manifest.json").read_text(encoding="utf-8"))
    assert first["files"] == second["files"] and first["spec_sha256"] == second["spec_sha256"]
    assert verify_world(world) == []
    (world / "documents" / "todo-list" / "v1.txt").write_bytes(b"tampered\n")
    assert verify_world(world) == ["changed documents/todo-list/v1.txt"]
    build_world(world)  # restore for the other tests


def test_backend_parses_every_file_at_e01_quality(world: Path) -> None:
    scores = []
    for path in sorted((world / "documents").glob("*/v*.*")):
        data = path.read_bytes()
        parsed = parse(inspect_upload(data, path.name).kind, data)
        gold = (world / "transcripts" / path.parent.name / f"{path.stem}.txt").read_text(
            encoding="utf-8"
        )
        scores.append((char_f1(parsed.text, gold), path.parent.name, path.name))
    assert len(scores) == 33
    assert min(scores)[0] >= 0.98, min(scores)
    assert sum(s for s, _, _ in scores) / len(scores) >= 0.99


def test_every_gold_quote_is_in_the_parsed_text(world: Path) -> None:
    parsed: dict[tuple[str, int], str] = {}
    for path in (world / "documents").glob("*/v*.*"):
        data = path.read_bytes()
        text = parse(inspect_upload(data, path.name).kind, data).text
        parsed[(path.parent.name, int(path.stem[1:]))] = _WS.sub(" ", text)
    for row in _jsonl(world / "gold" / "extraction.jsonl"):
        span = ExtractionGoldSpan.model_validate(row)
        transcript = (world / "transcripts" / span.doc_id / f"v{span.version}.txt").read_text(
            encoding="utf-8"
        )
        assert transcript[span.char_start : span.char_end] == span.quote
        assert _WS.sub(" ", span.quote) in parsed[(span.doc_id, span.version)], span.span_id


def test_mock_provider_serves_the_world_calendars(world: Path) -> None:
    state = MockState.from_world(world)
    assert len(state.calendars) == 3
    assert {"cs401-lecture", "supervisor-meeting-0205"} <= set(
        state.events["hira.siddiqui@student.example.edu"]
    )
    for change in _jsonl(world / "calendar" / "changes.jsonl"):
        state.apply_change(str(change["calendar_id"]), dict(change["event"]))  # type: ignore[arg-type]
    primary = state.events["hira.siddiqui@student.example.edu"]
    assert primary["society-planning-call"]["status"] == "cancelled"
    assert primary["cs403-lecture_20260311T060000Z"]["status"] == "cancelled"
    assert primary["supervisor-meeting-0205"]["start"]["dateTime"] == "2026-02-05T15:30:00+05:00"
    selection = json.loads((world / "calendar" / "selection.json").read_text(encoding="utf-8"))
    assert selection["family-siddiqui@group.calendar.example.com"] is False


def test_robustness_files_trigger_their_expected_outcomes(world: Path) -> None:
    folder = world / "robustness"
    with pytest.raises(UploadRejectedError):
        inspect_upload((folder / "spoofed.pdf").read_bytes(), "spoofed.pdf")
    scanned = folder / "scanned.pdf"
    inspection = inspect_upload(scanned.read_bytes(), scanned.name)
    assert parse(inspection.kind, scanned.read_bytes()).pages_without_text == 1
    with pytest.raises((ParseError, UploadRejectedError)):
        data = (folder / "corrupt.pdf").read_bytes()
        parse(inspect_upload(data, "corrupt.pdf").kind, data)
    empty = (folder / "empty.txt").read_bytes()
    assert parse(inspect_upload(empty, "empty.txt").kind, empty).text.strip() == ""
    duplicate = (folder / "duplicate.pdf").read_bytes()
    originals = {p.read_bytes() for p in (world / "documents").glob("*/v1.pdf")}
    assert duplicate in originals
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    assert any(entry.get("documents") == ["group-minutes"] for entry in index)


# --- the checks catch planted mistakes ------------------------------------------------------------


def _mutate(tmp: Path, name: str, old: str, new: str) -> list[str]:
    world = _copy_spec(tmp)
    path = world / "spec" / name
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return check_world(world / "spec")


@pytest.mark.parametrize(
    ("name", "old", "new", "expected"),
    [
        (
            "documents.yaml",
            "Prizes for the top three teams.",
            "Prizes on 4 April.",
            "unplanned date",
        ),
        (
            "documents.yaml",
            "Prizes for the top three teams.",
            "Ask Omar Farooq.",
            "written literally",
        ),
        (
            "documents.yaml",
            "Prizes for the top three teams.",
            "Ask about CS-405.",
            "written literally",
        ),
        (
            "documents.yaml",
            '"Revise linear models before quiz 2"',
            '"Due {{cs403-final}}"',
            "no statement of",
        ),
        (
            "documents.yaml",
            'file_name: "CS403_Outline_rev.docx", changes: [cs403-final]',
            'file_name: "CS403_Outline_rev.docx", changes: []',
            "unplanned changes",
        ),
        (
            "ledger.yaml",
            'display: "Saturday 28 March 2026, 15:00"',
            'display: "Friday 28 March 2026, 15:00"',
            "is a Saturday",
        ),
        (
            "timeline.yaml",
            "kind: replace, doc_id: cs401-syllabus, version: 3",
            "kind: replace, doc_id: cs401-syllabus, version: 2",
            "uploaded 2 times",
        ),
        (
            "cases.yaml",
            "expect: clarify\n    facts: [fyp-cosupervisor]",
            "expect: clarify\n    facts: [fyp-demo-location]",
            "expects clarify",
        ),
    ],
)
def test_checks_catch_planted_mistakes(
    tmp_path: Path, name: str, old: str, new: str, expected: str
) -> None:
    problems = _mutate(tmp_path, name, old, new)
    assert any(expected in p for p in problems), problems


def test_a_world_with_problems_is_not_written(tmp_path: Path) -> None:
    world = _copy_spec(tmp_path)
    path = world / "spec" / "documents.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "Prizes for the top three teams.", "Prizes on 4 April."
        ),
        encoding="utf-8",
    )
    with pytest.raises(BuildError):
        build_world(world)
    assert not (world / "manifest.json").exists()
