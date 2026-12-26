"""The worlds build, are reproducible, and fit the backend and the mock provider they feed."""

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
from autonoetic_contracts.worlds import (
    EvalCase,
    ExtractionGoldSpan,
    Persona,
    SplitManifest,
)
from autonoetic_mock_providers import MockState

from autonoetic_worldgen.build import (
    MVP2_CASE_FIELDS,
    BuildError,
    build_world,
    check_world,
    verify_world,
)

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
MVP1_WORLDS = ("dev-01", "dev-02", "val-01")
# mvp2/README.md §5.1: the new MVP 2 worlds keep the MVP 1 plan, in English only.
MVP2_WORLDS = ("dev-03", "val-02")
MVP3_WORLDS = ("val-03", "val-04")  # M3-D1: the same plan, English only
WORLDS = MVP1_WORLDS + MVP2_WORLDS + MVP3_WORLDS
# Per world: (logical documents, files including versions, minimum extraction gold spans).
PLAN = {
    "dev-01": (24, 33, 218),
    "dev-02": (25, 32, 162),
    "val-01": (24, 31, 167),
    "dev-03": (25, 32, 157),
    "val-02": (24, 31, 126),
    "val-03": (25, 32, 150),
    "val-04": (24, 31, 130),
}
CASE_FAMILIES = {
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
_WS = re.compile(r"\s+")


def _copy_spec(tmp: Path, world_id: str) -> Path:
    world = tmp / world_id
    shutil.copytree(DATASETS / "worlds" / world_id / "spec", world / "spec")
    return world


@pytest.fixture(scope="module", params=WORLDS)
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Path]:
    path = _copy_spec(tmp_path_factory.mktemp("world"), request.param)
    build_world(path)
    yield path


def _jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _persona(world_id: str) -> Persona:
    path = DATASETS / "worlds" / world_id / "spec" / "persona.yaml"
    return Persona.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_split_manifest_is_valid() -> None:
    manifest = SplitManifest.model_validate(
        yaml.safe_load((DATASETS / "split-manifest.yaml").read_text(encoding="utf-8"))
    )
    ids = {w.world_id: w for w in manifest.worlds}
    assert len(ids) == 10
    assert {w for w, e in ids.items() if e.built_for == "MVP 1"} == set(MVP1_WORLDS)
    assert {w for w, e in ids.items() if e.built_for == "MVP 2-3"} == set(MVP2_WORLDS)
    assert {w for w, e in ids.items() if e.built_for == "MVP 3"} == set(MVP3_WORLDS)
    assert all(ids[w].status == "generated" for w in WORLDS)
    assert all(ids[f"test-0{i}"].status == "custodian_only" for i in (1, 2, 3))


def test_validation_names_do_not_overlap_development() -> None:
    def names(world_id: str) -> set[str]:
        return {p.name for p in _persona(world_id).people}

    development = {n for w in WORLDS if w.startswith("dev-") for n in names(w)}
    validation = {n for w in WORLDS if w.startswith("val-") for n in names(w)}
    assert not validation & development


def test_world_meets_the_plan(world: Path) -> None:
    documents, files, min_gold = PLAN[world.name]
    metas = [
        json.loads(p.read_text(encoding="utf-8")) for p in (world / "documents").glob("*/meta.json")
    ]
    versions = Counter(len(m["versions"]) for m in metas)
    assert len(metas) == documents
    assert sum(k * n for k, n in versions.items()) == files
    assert sum(n for k, n in versions.items() if k >= 2) >= 5  # §5.4: ≥5 documents with a v2
    assert sum(n for k, n in versions.items() if k >= 3) >= 2  # and ≥2 with a v3
    formats = Counter(m["format"] for m in metas)
    assert min(formats["txt"], formats["pdf"], formats["docx"]) >= 4
    urdu = world.name in MVP1_WORLDS  # §5.1: the MVP 2 worlds are English only
    assert sum(1 for m in metas if m["language"] == "ur-Latn") == (1 if urdu else 0)
    rows = _jsonl(world / "cases" / "cases.jsonl")
    # The released MVP 1 case files (datasets-mvp1-v0.1.0) have no MVP 2 keys.
    assert not any(MVP2_CASE_FIELDS & row.keys() for row in rows)
    assert not any("source" in e for row in rows for e in row["gold_evidence"])
    cases = [EvalCase.model_validate(c) for c in rows]
    assert Counter(c.category.value for c in cases) == CASE_FAMILIES
    assert sum(1 for c in cases if c.language == "ur-Latn") == (3 if urdu else 0)
    gold = [
        ExtractionGoldSpan.model_validate(g) for g in _jsonl(world / "gold" / "extraction.jsonl")
    ]
    assert len(gold) >= min_gold
    assert {g.kind.value for g in gold} == {"entity", "claim", "date", "commitment"}
    steps = _jsonl(world / "timeline" / "events.jsonl")
    kinds = Counter(str(s["kind"]) for s in steps)
    assert kinds["correct"] >= 2 and kinds["delete"] >= 2 and kinds["calendar_change"] == 4


def test_the_worlds_together_reach_the_ds2_target(tmp_path: Path) -> None:
    total = 0
    for world_id in MVP1_WORLDS:
        world = _copy_spec(tmp_path, world_id)
        build_world(world)
        total += len(_jsonl(world / "gold" / "extraction.jsonl"))
    assert total >= 400  # §5.5: about 400 annotated spans across the MVP 1 worlds


def test_builds_are_byte_identical(world: Path, tmp_path: Path) -> None:
    again = _copy_spec(tmp_path, world.name)
    for spec in (again / "spec").glob("*.yaml"):  # a Windows checkout has CRLF line endings
        spec.write_bytes(spec.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    (again / ".gitignore").write_text("/documents\n", encoding="utf-8")  # as DVC writes it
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
    assert len(scores) == PLAN[world.name][1]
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
    spec = yaml.safe_load((world / "spec" / "calendar.yaml").read_text(encoding="utf-8"))
    assert len(state.calendars) == len(spec["calendars"]) == 3
    for calendar_id, events in spec["events"].items():
        assert {e["id"] for e in events} <= set(state.events[calendar_id])
    changes = _jsonl(world / "calendar" / "changes.jsonl")
    for change in changes:
        state.apply_change(str(change["calendar_id"]), dict(change["event"]))  # type: ignore[arg-type]
    for change in changes:
        event: dict[str, object] = change["event"]  # type: ignore[assignment]
        served = state.events[str(change["calendar_id"])][str(event["id"])]
        if event.get("status") == "cancelled":
            assert served["status"] == "cancelled"
        else:
            assert served["start"] == event["start"]
    selection = json.loads((world / "calendar" / "selection.json").read_text(encoding="utf-8"))
    assert sorted(selection.values()) == [False, True, True]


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
    injected = {
        m["doc_id"]
        for m in (
            json.loads(p.read_text(encoding="utf-8"))
            for p in (world / "documents").glob("*/meta.json")
        )
        if m.get("injection")
    }
    assert len(injected) == 1
    assert any(entry.get("documents") == sorted(injected) for entry in index)


# --- the checks catch planted mistakes ------------------------------------------------------------


def _mutate(tmp: Path, world_id: str, name: str, old: str, new: str) -> list[str]:
    world = _copy_spec(tmp, world_id)
    path = world / "spec" / name
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return check_world(world / "spec")


@pytest.mark.parametrize(
    ("world_id", "name", "old", "new", "expected"),
    [
        (
            "dev-01",
            "documents.yaml",
            "Practice problems are in the course reader.",
            "Prizes on 4 April.",
            "unplanned date",
        ),
        (
            "dev-01",
            "documents.yaml",
            "Practice problems are in the course reader.",
            "Ask Omar Farooq.",
            "written literally",
        ),
        (
            "dev-01",
            "documents.yaml",
            "Practice problems are in the course reader.",
            "Ask about CS-405.",
            "written literally",
        ),
        (
            "dev-01",
            "documents.yaml",
            '"Revise regularisation and cross-validation before then."',
            '"Due {{cs403-final}}"',
            "no statement of",
        ),
        (
            "dev-01",
            "documents.yaml",
            'file_name: "CS403_Outline_rev.docx", changes: [cs403-final]',
            'file_name: "CS403_Outline_rev.docx", changes: []',
            "unplanned changes",
        ),
        (
            "dev-01",
            "ledger.yaml",
            'display: "Saturday 28 March 2026, 15:00"',
            'display: "Friday 28 March 2026, 15:00"',
            "is a Saturday",
        ),
        (
            "dev-01",
            "ledger.yaml",
            "value: 2026-03-28T15:00:00+05:00",
            "value: 2026-03-28T15:00:00+04:00",
            "Asia/Karachi is +0500",
        ),
        (
            "dev-02",
            "ledger.yaml",
            "value: 2026-03-30T09:00:00+01:00",
            "value: 2026-03-30T09:00:00+00:00",
            "Europe/London is +0100",
        ),
        (
            "dev-01",
            "timeline.yaml",
            "kind: replace, doc_id: cs401-syllabus, version: 3",
            "kind: replace, doc_id: cs401-syllabus, version: 2",
            "uploaded 2 times",
        ),
        (
            "dev-01",
            "cases.yaml",
            "expect: clarify\n    facts: [fyp-cosupervisor]",
            "expect: clarify\n    facts: [fyp-demo-location]",
            "expects clarify",
        ),
    ],
)
def test_checks_catch_planted_mistakes(
    tmp_path: Path, world_id: str, name: str, old: str, new: str, expected: str
) -> None:
    problems = _mutate(tmp_path, world_id, name, old, new)
    assert any(expected in p for p in problems), problems


def test_a_world_with_problems_is_not_written(tmp_path: Path) -> None:
    world = _copy_spec(tmp_path, "dev-01")
    path = world / "spec" / "documents.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "Practice problems are in the course reader.", "Prizes on 4 April."
        ),
        encoding="utf-8",
    )
    with pytest.raises(BuildError):
        build_world(world)
    assert not (world / "manifest.json").exists()


def test_mvp2_case_fields_are_the_section_5_5_extensions() -> None:
    assert {
        "asked_at",
        "metric",
        "facts",
        "source_kinds",
        "reason_code",
        "relation_status",
        "people",
        "withheld_by",
        "current_value",
        "superseded_at",
        "learned_at",
        "learned_session",
        "asked_session",
        "injection",
    } == MVP2_CASE_FIELDS
