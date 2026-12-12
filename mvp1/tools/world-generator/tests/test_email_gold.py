"""DS2 extension (mvp2/README.md §5.6): extraction gold for email bodies, on DEV-01 (an existing
world, 60 spans) and DEV-03 (a new world, 130). Every span is an ``ExtractionGoldSpan`` that
resolves exactly in the message's new text, as ``autonoetic.email`` reads the Gmail resource;
only fetched messages have gold; the target is checked; and the DS2 audit sheets sample 20%."""

import csv
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from autonoetic.email import from_gmail
from autonoetic_contracts.worlds import ExtractionGoldSpan

from autonoetic_worldgen.audit_mvp2 import write_mvp2_sheets
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.email_gold import (
    COUNTED_KINDS,
    TRANSCRIPTS,
    check_email_gold,
    counted,
    email_target,
)
from autonoetic_worldgen.google_build import assemble, build_google

DATASETS = Path(__file__).resolve().parents[3] / "datasets"


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module", params=("dev-01", "dev-03"))
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("email-gold") / request.param
    shutil.copytree(DATASETS / "worlds" / request.param / "spec", path / "spec")
    build_world(path)
    build_google(path)
    yield path


def _resources(world: Path) -> dict[str, dict[str, Any]]:
    found = {
        r["id"]: r
        for r in (
            json.loads(p.read_text(encoding="utf-8"))
            for p in (world / "gmail" / "messages").glob("*.json")
        )
    }
    for step in jsonl(world / "gmail" / "history.jsonl"):
        if step["gmail"]["op"] == "add":
            found[step["gmail"]["message"]["id"]] = step["gmail"]["message"]
    return found


def test_the_email_gold_meets_its_target_and_resolves_exactly(world: Path) -> None:
    rows = jsonl(world / "mvp2" / "extraction.jsonl")
    spans = [ExtractionGoldSpan.model_validate(r) for r in rows]
    assert counted(spans) >= email_target(world.name)
    assert email_target(world.name) == (130 if world.name == "dev-03" else 60)
    bodies = {mid: from_gmail(r).body for mid, r in _resources(world).items()}
    for span in spans:
        text = (world / TRANSCRIPTS / f"{span.doc_id}.txt").read_text(encoding="utf-8")
        assert text == bodies[span.doc_id]  # the new text autonoetic.email keeps
        assert text[span.char_start : span.char_end] == span.quote, span.span_id
        assert span.version == 1 and span.span_id.startswith("gmail:")
    assert len({s.span_id for s in spans}) == len(spans)
    kinds = {s.kind for s in spans}
    assert set(COUNTED_KINDS) <= kinds  # claims, commitments and dates
    manifest = json.loads((world / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    assert "mvp2/extraction.jsonl" in {f["path"] for f in manifest["files"]}


def test_only_fetched_messages_have_gold(world: Path) -> None:
    messages = jsonl(world / "mvp2" / "messages.jsonl")
    labels = json.loads((world / "gmail" / "labels.json").read_text(encoding="utf-8"))["labels"]
    newsletters = {m["message_id"] for m in messages if m["thread_type"] == "newsletter"}
    assert newsletters and labels
    gold = {r["doc_id"] for r in jsonl(world / "mvp2" / "extraction.jsonl")}
    assert not gold & newsletters  # an unselected label is never fetched
    assert gold <= {m["message_id"] for m in messages}


def test_the_ds2_audit_sheets_sample_twenty_percent(world: Path, tmp_path: Path) -> None:
    write_mvp2_sheets(world, tmp_path)
    with (tmp_path / "mvp2-ds2-spans.csv").open(encoding="utf-8-sig", newline="") as handle:
        spans = list(csv.DictReader(handle))
    with (tmp_path / "mvp2-ds2-messages.csv").open(encoding="utf-8-sig", newline="") as handle:
        messages = list(csv.DictReader(handle))
    gold = jsonl(world / "mvp2" / "extraction.jsonl")
    assert len(spans) >= 0.2 * len(gold)
    sampled = {m["message"] for m in messages}
    assert {s["message"] for s in spans} == sampled
    per_message = {m["message"]: int(m["gold_spans"]) for m in messages}
    assert sum(per_message.values()) == len(spans)
    assert all(not s["A_correct_Y_N"] and not s["final_Y_N"] for s in spans)


def test_the_email_gold_check_catches_drift_and_a_short_world() -> None:
    built, problems = assemble(DATASETS / "worlds" / "dev-01" / "spec")
    assert built is not None and problems == []
    spans, texts = built.email_spans, built.email_texts
    assert check_email_gold("dev-01", spans, texts) == []
    moved = spans[0].model_copy(update={"char_start": spans[0].char_start + 1})
    moved = moved.model_copy(update={"char_end": moved.char_end + 1})
    assert any("not at its offsets" in p for p in check_email_gold("dev-01", [moved], texts))
    assert any("repeat" in p for p in check_email_gold("dev-01", [spans[0], spans[0]], texts))
    short = check_email_gold("dev-03", spans, texts)  # DEV-01's spans fall short of 130
    assert any("expected 130" in p for p in short)
