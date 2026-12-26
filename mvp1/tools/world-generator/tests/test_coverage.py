"""DS2 gold coverage: every statement of a supported kind has a gold span or a written review."""

import shutil
from pathlib import Path

import pytest

from autonoetic_worldgen.__main__ import main
from autonoetic_worldgen.build import render_all
from autonoetic_worldgen.coverage import check_coverage, coverage_flags
from autonoetic_worldgen.derive import build_gold
from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.spec import load_spec

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-01", "dev-02", "val-01", "dev-03", "val-02", "val-03", "val-04")


@pytest.mark.parametrize("world_id", WORLDS)
def test_every_flag_is_gold_or_reviewed(world_id: str) -> None:
    report = check_coverage(DATASETS / "worlds" / world_id)
    assert [f.describe() for f in report.open] == []
    assert report.unused == []  # a review entry that matches nothing is stale


def test_the_examples_that_scored_as_false_positives_are_gold() -> None:
    expected = {
        "dev-01": [
            ("cs401-syllabus", "45%"),
            ("cs401-syllabus", "20%"),
            ("fyp-proposal", "Hira Siddiqui"),
            ("fyp-proposal", "Ali Khan"),
            ("fyp-proposal", "Zara Hussain"),
            ("cs403-syllabus", "the main examination hall"),
            ("cs405-lab-brief", "Bilal Ahmed"),
        ],
        "dev-02": [
            ("work-order-14", "Elena Petrova"),
            ("requirements-spec", "Oliver Grant"),
            ("requirements-spec", "Ben Adeyemi"),
            ("work-order-31", "Tom Fletcher"),
            ("work-order-31", "Sam O'Brien"),
        ],
    }
    for world_id, pairs in expected.items():
        bundle = load_spec(DATASETS / "worlds" / world_id / "spec")
        transcripts, _ = render_all(bundle)
        claims = {(g.doc_id, g.quote) for g in build_gold(bundle, transcripts) if g.kind == "claim"}
        assert [p for p in pairs if p not in claims] == []


def test_a_name_inside_a_claim_or_commitment_keeps_its_entity_span() -> None:
    bundle = load_spec(DATASETS / "worlds" / "dev-01" / "spec")
    transcripts, _ = render_all(bundle)
    gold = build_gold(bundle, transcripts)
    entities = {(g.doc_id, g.quote, g.entity_ref) for g in gold if g.kind == "entity"}
    assert ("fyp-proposal", "Dr. Ayesha Malik", "dr-ayesha") in entities  # supervisor claim
    assert ("meeting-notes-3", "Ali", "ali-groupmate") in entities  # "Ali will finish …"
    assert len({g.span_id for g in gold}) == len(gold)


def test_a_fact_written_as_plain_text_is_flagged(tmp_path: Path) -> None:
    world = tmp_path / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", world / "spec")
    documents = world / "spec" / "documents.yaml"
    documents.write_text(
        documents.read_text(encoding="utf-8").replace(
            'li: "Quizzes and labs: {{cs401-quizzes-weight}}"', 'li: "Quizzes and labs: 20%"'
        ),
        encoding="utf-8",
    )
    ledger = world / "spec" / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    start = text.index("  - fact_id: cs401-quizzes-weight")
    end = text.index("  - fact_id: cs401-late-penalty")
    ledger.write_text(text[:start] + text[end:], encoding="utf-8")
    bundle = load_spec(world / "spec")
    transcripts, _ = render_all(bundle)
    flags = coverage_flags(bundle, transcripts, build_gold(bundle, transcripts))
    assert {(f.doc_id, f.rule, f.match) for f in flags} >= {("cs401-syllabus", "percent", "20%")}
    assert main(["coverage", str(world)]) == 1


def test_locked_test_partition_is_refused(tmp_path: Path) -> None:
    world = tmp_path / "test-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", world / "spec")
    spec = world / "spec" / "world.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "partition: development", "partition: locked_test"
        ),
        encoding="utf-8",
    )
    with pytest.raises(LockedPartitionError):
        check_coverage(world)
    assert main(["coverage", str(world)]) == 2
