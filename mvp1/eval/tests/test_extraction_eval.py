"""E02/E03 harness on DEV-01: an oracle that proposes exactly the gold spans scores 1.0 through
the real extraction code (span location, date resolution, matching), and the plain stub zero."""

import json
import re
import shutil
from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic_contracts.worlds import ExtractionGoldSpan
from autonoetic_worldgen.build import build_world

from autonoetic_eval.extraction_eval import (
    chunks_for,
    email_documents,
    evaluate,
    match,
    predictions_of,
    replay,
    rescore,
    world_documents,
)

DATASETS = Path(__file__).resolve().parents[2] / "datasets"
LABEL = re.compile(r"^\[(C\d+)\]$", re.M)


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("world") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    yield path


def oracle_for(world: Path, source: str = "documents") -> StubAdapter:
    """Answers each batch with the gold spans that fall inside its chunks."""
    files = {
        "documents": ["gold/extraction.jsonl"],
        "email": ["mvp2/extraction.jsonl"],
        "all": ["gold/extraction.jsonl", "mvp2/extraction.jsonl"],
    }[source]
    gold = [
        ExtractionGoldSpan.model_validate(json.loads(line))
        for name in files
        for line in (world / name).read_text(encoding="utf-8").splitlines()
        if line
    ]
    by_chunk: dict[str, dict[str, Any]] = {}
    for document in world_documents(world, source):
        spans = [g for g in gold if (g.doc_id, g.version) == (document.doc_id, document.version)]
        for chunk in chunks_for(document, "dev-01"):
            inside = [
                g
                for g in spans
                if chunk.doc_start <= g.char_start
                and g.char_end <= chunk.doc_start + len(chunk.text)
            ]
            by_chunk[chunk.text] = {"label": chunk.label, "spans": inside, "start": chunk.doc_start}

    def respond(model: str, messages: Sequence[Message], schema: Any) -> str:
        document = messages[-1].content
        entities: list[dict[str, Any]] = []
        claims: list[dict[str, Any]] = []
        commitments: list[dict[str, Any]] = []
        first_ref: dict[str, str] = {}
        for text, info in by_chunk.items():
            if f"[{info['label']}]\n{text}" not in document:
                continue
            counter: dict[str, int] = defaultdict(int)
            for g in info["spans"]:
                if g.kind.value == "entity":
                    # Quote from the name to the end of its line, as a model quotes the sentence:
                    # a bare first name ("Maryam will …") would match an earlier full name.
                    offset = g.char_start - info["start"]
                    line_end = text.find("\n", offset)
                    quote = text[offset : line_end if line_end != -1 else len(text)]
                    counter[g.entity_ref or ""] += 1
                    ref = f"{g.entity_ref}-{counter[g.entity_ref or '']}"
                    first_ref.setdefault(g.entity_ref or "", ref)
                    entities.append(
                        {
                            "ref": ref,
                            "name": g.quote,
                            "type": g.entity_type.value if g.entity_type else "topic",
                            "chunk": info["label"],
                            "quote": quote,
                        }
                    )
            for g in info["spans"]:
                # E02 does not score the subject: any entity of the batch stands in when the
                # gold subject is not mentioned in it. An email often names none (its subject
                # is the thread's topic): then the claim's own quote stands in as a topic, an
                # extra entity span that E02 counts but that claims, dates and commitments
                # don't depend on.
                subject = first_ref.get(g.entity_ref or "") or next(iter(first_ref.values()), None)
                if subject is None and g.kind.value in ("claim", "date"):
                    subject = first_ref.setdefault("", "topic-1")
                    entities.append(
                        {
                            "ref": subject,
                            "name": g.quote,
                            "type": "topic",
                            "chunk": info["label"],
                            "quote": g.quote,
                        }
                    )
                if g.kind.value in ("claim", "date") and subject:
                    item: dict[str, Any] = {
                        "subject": subject,
                        "predicate": g.predicate.value if g.predicate else "topic_of",
                        "qualifier": g.fact_id,
                        "chunk": info["label"],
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
                            "chunk": info["label"],
                            "quote": g.quote,
                            "confidence": 0.9,
                            "owner_confidence": 0.5,
                        }
                    )
        return json.dumps(
            {
                "document_kind": "official",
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


def test_the_oracle_scores_through_the_real_extraction_code(world: Path) -> None:
    report = evaluate(world, _gateway(oracle_for(world)))
    e02 = report["e02"]
    assert e02["entity"]["f1"] == 1.0, e02["entity"]
    assert e02["claim"]["f1"] == 1.0, e02["claim"]
    assert e02["date"]["f1"] == 1.0, e02["date"]
    assert e02["commitment"]["f1"] == 1.0, e02["commitment"]
    assert report["e03"]["rate"] == 1.0
    assert report["targets"] == {"claim_f1": True, "date_f1": True, "schema_validity": True}


def test_a_saved_report_is_rescored_against_a_changed_gold(world: Path, tmp_path: Path) -> None:
    report = evaluate(world, _gateway(oracle_for(world)), only={"cs401-syllabus"})
    assert all("predictions" in d for d in report["documents"])
    assert rescore(report, world)["e02"] == report["e02"]  # same gold, same scores

    changed = tmp_path / "dev-01"
    shutil.copytree(world, changed)
    gold_file = changed / "gold" / "extraction.jsonl"
    rows = gold_file.read_text(encoding="utf-8").splitlines()
    dropped = next(
        r for r in rows if json.loads(r)["doc_id"] == "cs401-syllabus" and '"claim"' in r
    )
    gold_file.write_text("\n".join(r for r in rows if r != dropped) + "\n", encoding="utf-8")
    claim = rescore(report, changed)["e02"]["claim"]
    assert claim["fp"] == report["e02"]["claim"]["fp"] + 1
    assert claim["tp"] == report["e02"]["claim"]["tp"] - 1

    documents = [{k: v for k, v in d.items() if k != "predictions"} for d in report["documents"]]
    with pytest.raises(ValueError, match="no predictions"):
        rescore({**report, "documents": documents}, world)


def test_a_saved_report_replays_its_drafts_without_a_model(world: Path) -> None:
    report = evaluate(world, _gateway(oracle_for(world)), only={"cs401-syllabus"})
    assert all(d["drafts"] for d in report["documents"]) and report["steps"] == []
    again = replay(report, world)
    assert again["e02"] == report["e02"]  # the same drafts and steps give the same scores
    assert again["documents"][0]["predictions"] == report["documents"][0]["predictions"]
    assert replay(report, world, steps=frozenset({"spans"}))["steps"] == ["spans"]

    documents = [{k: v for k, v in d.items() if k != "drafts"} for d in report["documents"]]
    with pytest.raises(ValueError, match="no drafts"):
        replay({**report, "documents": documents}, world)


def test_a_role_claim_is_scored_on_the_persons_name_as_the_ds2_rule_spans_it() -> None:
    """DS2 rule 2: "Teaching assistant: X" is a works_on claim whose span is the name, with the
    person as subject and the project as value. Scorer 1 compared the value span (the project)
    and could never match such a claim; scorer 2 compares the person's name. A scope item
    given as text (rule 1) is still scored on its value."""
    from types import SimpleNamespace
    from uuid import UUID

    from autonoetic.extraction.draft import DraftExtraction
    from autonoetic.extraction.verify import ChunkText, verify_batch

    text = "Kestrel Mill: site contact Ines Varga. Ines Varga will paint the north wall."
    draft = DraftExtraction.model_validate(
        {
            "document_kind": "official",
            "entities": [
                {
                    "ref": "p",
                    "name": "Kestrel Mill",
                    "type": "project",
                    "chunk": "C1",
                    "quote": "Kestrel Mill",
                },
                {
                    "ref": "i",
                    "name": "Ines Varga",
                    "type": "person",
                    "chunk": "C1",
                    "quote": "Ines Varga",
                },
            ],
            "claims": [
                {
                    "subject": "i",
                    "predicate": "works_on",
                    "object": "p",
                    "chunk": "C1",
                    "quote": "Kestrel Mill: site contact Ines Varga.",
                    "confidence": 0.9,
                },
                {
                    "subject": "i",
                    "predicate": "works_on",
                    "value": "the north wall",
                    "chunk": "C1",
                    "quote": "Ines Varga will paint the north wall.",
                    "confidence": 0.9,
                },
            ],
        }
    )
    verification = verify_batch(
        draft,
        [ChunkText(UUID(int=1), "C1", text, 0, 30)],
        anchor=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="UTC",
        self_name_key=None,
        self_email=None,
    )
    outcome = SimpleNamespace(batches=[SimpleNamespace(verification=verification)])

    def gold(quote: str, start: int) -> ExtractionGoldSpan:
        return ExtractionGoldSpan.model_validate(
            {
                "adjudicated": False,
                "annotator": "generator",
                "char_start": start,
                "char_end": start + len(quote),
                "doc_id": "d",
                "entity_ref": None,
                "entity_type": None,
                "fact_id": None,
                "kind": "claim",
                "predicate": "works_on",
                "quote": quote,
                "span_id": f"doc@1#{start:03d}",
                "value": "x",
                "version": 1,
                "world_id": "dev-01",
            }
        )

    golds = [
        gold("Ines Varga", text.index("Ines Varga")),
        gold("the north wall", text.index("the north wall")),
    ]
    old = match(predictions_of(outcome, role_span="value"), golds)["claim"]
    new = match(predictions_of(outcome), golds)["claim"]
    assert (old["tp"], old["fp"], old["fn"]) == (1, 1, 1)  # only the scope item matched
    assert (new["tp"], new["fp"], new["fn"]) == (2, 0, 0)


def test_the_plain_stub_extracts_nothing(world: Path) -> None:
    report = evaluate(world, _gateway(StubAdapter()), only={"class-timetable", "cs401-syllabus"})
    assert all(report["e02"][k]["tp"] == 0 for k in ("entity", "claim", "date", "commitment"))
    assert report["e03"]["rate"] == 1.0 and report["usage"]["cost_usd"] == 0.0


def test_the_prompt_version_and_injection_scan_are_applied_and_recorded(world: Path) -> None:
    minutes = next(d for d in world_documents(world) if d.doc_id == "group-minutes")
    assert not any(c.injected for c in chunks_for(minutes, "dev-01"))
    marked = [c for c in chunks_for(minutes, "dev-01", "all") if c.injected]
    assert marked and all("AI assistant" in c.text[a:b] for c in marked for a, b in c.injected)

    stub = StubAdapter()
    report = evaluate(
        world, _gateway(stub), only={"group-minutes"}, prompt_version="3", injection_scan="all"
    )
    assert report["prompt"]["version"] == "3" and report["injection_scan"] == "all"
    prompts = [messages[1].content for _, messages, _ in stub.requests]
    assert prompts and all("More rules for claims" in p for p in prompts)
    assert all("AI assistant" not in messages[-1].content for _, messages, _ in stub.requests)


def test_the_breakdown_explains_each_lost_claim(world: Path) -> None:
    from autonoetic_eval.extraction_breakdown import breakdown, render

    report = evaluate(world, _gateway(oracle_for(world)), only={"cs401-syllabus"})
    clean = breakdown(report, world)
    assert clean["fn"] == [] and clean["fp"] == [] and clean["date_fn"] == []
    assert clean["tp_by_predicate"] == clean["gold_by_predicate"]

    document = report["documents"][0]
    claims = [p for p in document["predictions"] if p["kind"] == "claim"]
    dropped, shifted = claims[0], {**claims[1], "end": claims[1]["start"] + 1}
    kept = [p for p in document["predictions"] if p is not dropped and p is not claims[1]]
    broken = breakdown(
        {**report, "documents": [{**document, "predictions": [*kept, shifted]}]}, world
    )
    assert sorted(r[2] for r in broken["fn"]) in (
        ["not extracted", "span boundary"],
        ["entity only", "span boundary"],
        ["span boundary", "typed as date"],
    )
    assert [r[0] for r in broken["fp"]] == ["span boundary"]
    assert "span boundary" in render(broken)


# --- Email bodies (the DS2 extension, mvp2/extraction.jsonl; R10) -------------------------------


def test_email_bodies_are_the_fetched_messages_with_their_send_time(dev01: Path) -> None:
    messages = email_documents(dev01)
    gold_ids = {
        json.loads(line)["doc_id"]
        for line in (dev01 / "mvp2" / "extraction.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    }
    assert messages and {m.doc_id for m in messages} >= gold_ids
    assert all(m.provenance == "email" and m.version == 1 for m in messages)
    assert [m.anchor for m in messages] == sorted(m.anchor for m in messages)
    rows = {
        json.loads(line)["message_id"]: json.loads(line)
        for line in (dev01 / "mvp2" / "messages.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    }
    first = messages[0]
    assert first.anchor == datetime.fromisoformat(rows[first.doc_id]["sent_at"])
    assert world_documents(dev01, "all") == world_documents(dev01) + messages


def test_the_oracle_scores_email_bodies_through_the_real_extraction_code(dev01: Path) -> None:
    report = evaluate(dev01, _gateway(oracle_for(dev01, "email")), source="email")
    assert report["source"] == "email"
    assert {d["provenance"] for d in report["documents"]} == {"email"}
    e02 = report["e02"]
    gold = sum(e02[kind]["tp"] + e02[kind]["fn"] for kind in ("claim", "date", "commitment"))
    assert gold >= 60  # the §5.6 email target for a world that had MVP 1 gold
    assert report["e03"]["rate"] == 1.0
    # A message with a planted injection is flagged at ingestion, and flagged text is never the
    # sole support for anything (SAFE-07): its gold may be missed. Every other message scores
    # perfectly through the real span location, date resolution and matching.
    injected = {
        json.loads(line)["message_id"]
        for line in (dev01 / "mvp2" / "messages.jsonl").read_text(encoding="utf-8").splitlines()
        if line and json.loads(line)["injection"]
    }
    # A reply's new text can give only a time ("The syllabus still says 10:00") whose day is in
    # an earlier message of the thread; the gold resolves it with that day, the engine from the
    # reply's own text. Those few are the only other misses (a finding for the email gold).
    bare_time = re.compile(r"^\d{1,2}[:.]\d{2}( ?[ap]\.?m\.?)?$", re.I)
    thread_dated = {
        json.loads(line)["doc_id"]
        for line in (dev01 / "mvp2" / "extraction.jsonl").read_text(encoding="utf-8").splitlines()
        if line
        and json.loads(line)["kind"] == "date"
        and bare_time.match(json.loads(line)["quote"])
    }
    clean = [d for d in report["documents"] if d["doc_id"] not in injected]
    assert injected and clean
    for document in clean:
        for kind in ("claim", "date", "commitment"):
            counts = document["counts"][kind]
            if kind == "date" and document["doc_id"] in thread_dated:
                assert counts["fp"] == counts["fn"] <= 1, (document["doc_id"], counts)
                continue
            assert counts["fp"] == counts["fn"] == 0, (document["doc_id"], kind, counts)


def test_an_email_report_is_rescored_and_replayed_against_the_email_gold(dev01: Path) -> None:
    report = evaluate(dev01, _gateway(oracle_for(dev01, "email")), source="email")
    assert rescore(report, dev01)["e02"] == report["e02"]
    assert replay(report, dev01)["e02"] == report["e02"]


def test_an_unknown_source_is_refused(world: Path) -> None:
    with pytest.raises(ValueError, match="source must be one of"):
        world_documents(world, "drive")
    with pytest.raises(FileNotFoundError, match="build-google"):
        email_documents(world)  # an MVP 1 build has no email transcripts


def test_a_failed_document_is_retried_for_at_least_two_minutes() -> None:
    """The model host's tunnel drops for a minute or two (G10: 7 and 8 documents lost)."""
    from autonoetic_eval.extraction_eval import PROVIDER_RETRIES, RETRY_WAIT_S

    assert sum(RETRY_WAIT_S) >= 120
    assert len(RETRY_WAIT_S) == PROVIDER_RETRIES
