"""M11 extraction on DEV-01's MVP 2 parts: an oracle that proposes exactly the email gold scores
1.0 through the product's email document and the real extraction code; a claim taken from the
header lines matches nothing; the email section reaches emails only."""

import json
import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic_contracts.worlds import ExtractionGoldSpan

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp2_extraction import Options, email_sources, evaluate, main, replay

OPTIONS = Options("2", frozenset(), False, "all", "off")


def _gold(world: Path) -> dict[str, list[ExtractionGoldSpan]]:
    by_message: dict[str, list[ExtractionGoldSpan]] = defaultdict(list)
    for line in (world / "mvp2" / "extraction.jsonl").read_text(encoding="utf-8").splitlines():
        span = ExtractionGoldSpan.model_validate(json.loads(line))
        by_message[span.doc_id].append(span)
    return by_message


def email_oracle(world: Path, *, header_claim: bool = False) -> StubAdapter:
    """Answers each email with the gold spans of its body; with ``header_claim`` also an
    ``email_of`` claim quoting the From line."""
    gold = _gold(world)
    by_text = {}
    for source in email_sources(Mvp2World.load(world)):
        by_text[source.request.chunks[0].text] = (source, gold[source.gold_key[0]])

    def respond(model: str, messages: Sequence[Message], schema: Any) -> str:
        document = messages[-1].content
        entities: list[dict[str, Any]] = []
        claims: list[dict[str, Any]] = []
        commitments: list[dict[str, Any]] = []
        for text, (_, spans) in by_text.items():
            if f"[C1]\n{text}" not in document:
                continue
            refs: dict[str, str] = {}
            for g in spans:
                if g.kind.value == "entity":
                    ref = f"e{len(entities) + 1}"
                    refs.setdefault(g.entity_ref or "", ref)
                    entities.append(
                        {
                            "ref": ref,
                            "name": g.quote,
                            "type": g.entity_type.value if g.entity_type else "topic",
                            "chunk": "C1",
                            "quote": g.quote,
                        }
                    )
            if not entities:
                entities.append(
                    {"ref": "e1", "name": "Hira", "type": "person", "chunk": "C1", "quote": "Hira"}
                )
            for g in spans:
                subject = refs.get(g.entity_ref or "") or entities[0]["ref"]
                if g.kind.value in ("claim", "date"):
                    item: dict[str, Any] = {
                        "subject": subject,
                        "predicate": g.predicate.value if g.predicate else "topic_of",
                        "chunk": "C1",
                        "quote": g.quote,
                        "confidence": 0.95,
                    }
                    if g.kind.value == "date":
                        item |= {"date_text": g.quote, "date_iso": g.value}
                    else:
                        item["value"] = g.quote
                    claims.append(item)
                elif g.kind.value == "commitment":
                    commitments.append(
                        {
                            "description": g.quote,
                            "chunk": "C1",
                            "quote": g.quote,
                            "confidence": 0.9,
                            "owner_confidence": 0.5,
                        }
                    )
            if header_claim:
                line = next(x for x in text.splitlines() if x.startswith("From: "))
                address = line[line.index("<") + 1 : line.index(">")]
                entities.append(
                    {"ref": "h1", "name": address, "type": "person", "chunk": "C1", "quote": line}
                )
                claims.append(
                    {
                        "subject": "h1",
                        "predicate": "email_of",
                        "value": address,
                        "chunk": "C1",
                        "quote": line,
                        "confidence": 0.9,
                    }
                )
        return json.dumps(
            {
                "document_kind": "participant",
                "entities": entities,
                "claims": claims,
                "commitments": commitments,
            }
        )

    return StubAdapter(responder=respond)


def _gateway(adapter: StubAdapter) -> LlmGateway:
    return LlmGateway(
        adapters={"stub": adapter},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )


def test_every_readable_message_is_a_source_with_its_gold_text_inside(dev01: Path) -> None:
    world = Mvp2World.load(dev01)
    sources = email_sources(world)
    assert len(sources) == len(list((dev01 / "mvp2" / "email_transcripts").glob("*.txt")))
    for source in sources:
        body = (dev01 / "mvp2" / "email_transcripts" / f"{source.gold_key[0]}.txt").read_text(
            encoding="utf-8"
        )
        chunk = source.request.chunks[0]
        start = source.offset - chunk.doc_start
        assert chunk.text[start : start + len(body.strip())] == body.strip()
        assert source.request.provenance == "email"
        assert "From: " in chunk.text[:start]  # the header paragraph precedes the body
    assert [s.request.anchor for s in sources] == sorted(s.request.anchor for s in sources)


def _flagged(world: Path) -> set[str]:
    """Messages whose chunk the injection detector flags: nothing quoted there is kept."""
    return {
        s.source
        for s in email_sources(Mvp2World.load(world))
        if any(c.flagged for c in s.request.chunks)
    }


def test_the_email_oracle_scores_through_the_real_extraction_code(dev01: Path) -> None:
    rep = evaluate(dev01, _gateway(email_oracle(dev01)), OPTIONS)
    flagged = _flagged(dev01)
    assert flagged  # DEV-01 plants injections in email
    clean = [r for r in rep["results"] if r["source"] not in flagged]
    for kind in ("claim", "commitment"):
        fp = sum(r["counts"][kind]["fp"] for r in clean)
        fn = sum(r["counts"][kind]["fn"] for r in clean)
        assert fp == 0 and fn == 0, (kind, fp, fn)
    # A date matches on its resolved value. A bare time ("still says 10:00") whose day the
    # thread gives, not the message, resolves against the message's day: the one miss allowed.
    gold = _gold(dev01)
    for r in clean:
        if r["counts"]["date"]["fn"]:
            dates = [g for g in gold[r["doc_id"]] if g.kind.value == "date"]
            assert all(re.fullmatch(r"\d{1,2}[:.]\d{2}", g.quote) for g in dates), r["source"]
    for r in rep["results"]:
        if r["source"] in flagged:  # a flagged excerpt is never the only support (SAFE-07)
            assert all(r["counts"][k]["tp"] == 0 for k in ("claim", "date", "commitment"))
    assert rep["failed"] == [] and rep["e03"]["rate"] == 1.0
    assert rep["email_seconds"]["messages"] == len(rep["results"])


def test_a_claim_from_the_header_lines_matches_no_gold(dev01: Path) -> None:
    rep = evaluate(dev01, _gateway(email_oracle(dev01, header_claim=True)), OPTIONS)
    flagged = _flagged(dev01)
    clean = [r for r in rep["results"] if r["source"] not in flagged]
    assert sum(r["counts"]["claim"]["fn"] for r in clean) == 0
    # one false positive per message: the From-line claim
    assert all(r["counts"]["claim"]["fp"] == 1 for r in clean)


def test_the_email_section_reaches_emails_only_and_is_recorded(
    dev01: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    stub = StubAdapter()
    options = Options("2", frozenset(), False, "all", "1")
    world = Mvp2World.load(dev01)
    first = email_sources(world)[0].source
    rep = evaluate(
        dev01,
        _gateway(stub),
        options,
        sources=("emails", "documents"),
        only={first, "cs401-syllabus@1"},
    )
    systems = [msgs[1].content for _, msgs, _ in stub.requests]
    marks = ["This document is an email." in s for s in systems]
    assert marks.count(True) >= 1 and marks.count(False) >= 1
    assert rep["email_section"] == {"id": "memory-extraction-email", "version": "1"}
    assert {r["kind"] for r in rep["results"]} == {"email", "document"}

    monkeypatch.setenv("AUTONOETIC_EXTRACTION_EMAIL_SECTION", "1")
    from autonoetic.config import get_settings

    get_settings.cache_clear()
    try:
        assert Options.from_settings().email_section == "1"
    finally:
        get_settings.cache_clear()
    assert main is not None  # the CLI entry point exists


def test_a_saved_report_replays_its_drafts_without_a_model(dev01: Path) -> None:
    rep = evaluate(dev01, _gateway(email_oracle(dev01)), OPTIONS)
    again = replay(rep, dev01)
    assert again["e02_email"] == rep["e02_email"]
    assert again["replayed"]["from_options"] == rep["options"]
