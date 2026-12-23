"""E02 extraction quality and E03 schema validity on a generated world's DS2 gold.

Runs exactly the worker's extraction code (``autonoetic.extraction.engine.extract``) on each
document version's transcript, chunked by the backend's own chunker, with the document's upload
time from the world timeline as the anchor. Predictions are matched one-to-one with gold spans
of the same kind when their character ranges overlap by at least half (IoU ≥ 0.5):

* ``entity``: an entity mention's name span;
* ``claim``: a claim's value span (values that are not dates); a ``works_on`` or
  ``member_of`` claim about a person whose value is an entity is scored on the person's name
  in its quote instead, as the DS2 rule spans a role ("the span is the name"; scorer 2, from
  2026-12-12; ``--role-span value`` with ``--replay`` gives scorer 1);
* ``date``: a claim's date span whose resolved value equals the gold value;
* ``commitment``: a commitment's quote.

Targets (provisional, mvp1/README.md MVP1 4): claim F1 ≥ 0.75, date F1 ≥ 0.9, E03 ≥ 98%.

    uv run --package autonoetic-eval python -m autonoetic_eval.extraction_eval \
        datasets/worlds/dev-01

``--source email`` scores the email bodies of an MVP 2 world instead (the DS2 extension,
``mvp2/extraction.jsonl``, mvp2/README.md §5.6): each fetched message's new text from
``mvp2/email_transcripts/`` is extracted as the product extracts an email (``provenance``
"email", chunks checked by the injection detector as ``parsing/service.py`` checks them, the
subject as the title, the send time as the anchor) and matched against the email gold the same
way. ``--source all`` scores documents and email bodies together. Build the world with
``autonoetic-worldgen build-google`` first.

    uv run --package autonoetic-eval python -m autonoetic_eval.extraction_eval \
        datasets/worlds/dev-03 --source email

The report keeps every prediction, so it can be re-scored against a corrected gold without
calling a model again (``--rescore``):

    uv run --package autonoetic-eval python -m autonoetic_eval.extraction_eval \
        datasets/worlds/dev-01 --rescore eval/reports/<run>/extraction-dev-01.json --out …

It also keeps each batch's model draft (after gleaning, before the deterministic steps), so
the deterministic steps can be changed and measured on the same model output (``--replay``),
with no model call and none of the run-to-run variation of a new model run:

    uv run --package autonoetic-eval python -m autonoetic_eval.extraction_eval \
        datasets/worlds/dev-01 --replay eval/reports/<run>/extraction-dev-01.json --out …
"""

import argparse
import json
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml
from autonoetic.clock import SimulatedClock, system_clock
from autonoetic.config import get_settings
from autonoetic.extraction.draft import DraftExtraction
from autonoetic.extraction.engine import (
    ExtractionInput,
    extract,
    finish_batch,
    plan_batches,
    provider_failures,
    schema_validity,
)
from autonoetic.extraction.prompt import PROMPT_ID, PROMPT_VERSION
from autonoetic.extraction.verify import ChunkText, locate
from autonoetic.llm_gateway import CallContext, LlmGateway, build_gateway
from autonoetic.parsing.chunker import chunk_document
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument
from autonoetic.safety.injection import injected_spans, scan
from autonoetic_contracts.extraction import EntityType
from autonoetic_contracts.worlds import ExtractionGoldSpan

KINDS = ("entity", "claim", "date", "commitment")
# The worker retries an extraction that failed at the provider (ExtractionRetryError); the
# evaluation does the same, so it scores what the worker would store, and reports the retries.
# The model host's tunnel drops for a minute or two at a time (host README §6: growing waits
# adding up to at least two minutes), as the MVP 2 runner waits (mvp2/model_cache.py). 230 s.
RETRY_WAIT_S = (5.0, 15.0, 30.0, 60.0, 120.0)
PROVIDER_RETRIES = len(RETRY_WAIT_S)
TARGETS = {"claim": 0.75, "date": 0.9, "schema_validity": 0.98}
# Scorer 2 (2026-12-12): role claims about a person are scored on the person's name, as the
# DS2 rules span them; scorer 1 ("value") scored every claim on its value span.
ROLE_PREDICATES = frozenset({"works_on", "member_of"})
ROLE_SPAN = "person"
IOU = 0.5
NAMESPACE = uuid.UUID("5d1b7c3e-91a4-4c1e-9b0f-6a2e8f0c4d11")
SOURCES = ("documents", "email", "all")
EMAIL_GOLD = Path("mvp2") / "extraction.jsonl"
EMAIL_TRANSCRIPTS = Path("mvp2") / "email_transcripts"
NO_SUBJECT = "(no subject)"  # as autonoetic.gmail.sink titles a message without one


@dataclass(frozen=True)
class Prediction:
    kind: str
    start: int
    end: int
    value: str | None = None  # ISO value for dates
    predicate: str | None = None  # claims and dates (diagnostics; scoring ignores it)


@dataclass(frozen=True)
class DocumentVersion:
    doc_id: str
    version: int
    title: str
    text: str
    anchor: datetime
    provenance: str = "document"  # "email" for an email body (scored with --source email)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def world_documents(world: Path, source: str = "documents") -> list[DocumentVersion]:
    """The texts E02 scores: uploaded document versions, the fetched email bodies of an MVP 2
    world (``email``), or both (``all``), each in time order."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}, not {source!r}")
    out: list[DocumentVersion] = []
    if source in ("documents", "all"):
        out += _uploaded_documents(world)
    if source in ("email", "all"):
        out += email_documents(world)
    return out


def email_documents(world: Path) -> list[DocumentVersion]:
    """Every message that has email gold, with its new text (what ``autonoetic.email`` keeps),
    its subject and its send time; ``doc_id`` is the Gmail message ID, ``version`` 1."""
    transcripts = world / EMAIL_TRANSCRIPTS
    if not transcripts.is_dir():
        raise FileNotFoundError(
            f"{transcripts} is missing: build the world's Gmail part with"
            " `autonoetic-worldgen build-google` first"
        )
    out = []
    for row in sorted(
        _jsonl(world / "mvp2" / "messages.jsonl"), key=lambda r: (r["sent_at"], r["message_id"])
    ):
        path = transcripts / f"{row['message_id']}.txt"
        if not path.is_file():
            continue  # never fetched (no selected label), so it has no gold
        out.append(
            DocumentVersion(
                row["message_id"],
                1,
                (row.get("subject") or "").strip() or NO_SUBJECT,
                path.read_text(encoding="utf-8"),
                datetime.fromisoformat(row["sent_at"]),
                "email",
            )
        )
    return out


def _uploaded_documents(world: Path) -> list[DocumentVersion]:
    anchors = {
        (s["doc_id"], s["version"]): datetime.fromisoformat(s["at"])
        for s in _jsonl(world / "timeline" / "events.jsonl")
        if s["kind"] in ("upload", "replace")
    }
    out = []
    for (doc_id, version), anchor in sorted(anchors.items(), key=lambda kv: kv[1]):
        meta = json.loads((world / "documents" / doc_id / "meta.json").read_text(encoding="utf-8"))
        text = (world / "transcripts" / doc_id / f"v{version}.txt").read_text(encoding="utf-8")
        out.append(DocumentVersion(doc_id, version, meta["title"], text, anchor))
    return out


def chunks_for(
    document: DocumentVersion, world_id: str, injection_scan: str = "email"
) -> list[ChunkText]:
    """``injection_scan`` as AUTONOETIC_INJECTION_SCAN: with ``all`` the detector marks
    injected text in each chunk, as the product does; ``email`` (documents unchecked) is how
    claim F1 was measured before the setting existed. An email body's chunks are also flagged
    when the detector finds an injection in them, as ingestion flags email chunks."""
    blocks = tuple(Block(BlockKind.PARAGRAPH, part) for part in document.text.split("\n\n") if part)
    version_id = uuid.uuid5(NAMESPACE, f"{world_id}/{document.doc_id}/{document.version}")
    chunks = chunk_document(ParsedDocument(blocks), version_id)
    return [
        ChunkText(
            c.id,
            f"C{c.ordinal + 1}",
            c.text,
            c.char_start,
            c.token_count,
            flagged=document.provenance == "email" and scan(c.text) is not None,
            injected=tuple(injected_spans(c.text)) if injection_scan == "all" else (),
        )
        for c in chunks
    ]


def _iou(a: tuple[int, int], b: tuple[int, int]) -> float:
    overlap = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return overlap / union if union else 0.0


def _same_value(predicted: str | None, gold: str | None) -> bool:
    if predicted is None or gold is None:
        return False
    try:
        if len(gold) == 10:
            return (
                date.fromisoformat(predicted[:10]) == date.fromisoformat(gold)
                and len(predicted) == 10
            )
        return datetime.fromisoformat(predicted) == datetime.fromisoformat(gold)
    except ValueError:
        return False


def match(
    predictions: list[Prediction], gold: list[ExtractionGoldSpan]
) -> dict[str, dict[str, int]]:
    counts = {kind: {"tp": 0, "fp": 0, "fn": 0} for kind in KINDS}
    for kind in KINDS:
        preds = [p for p in predictions if p.kind == kind]
        golds = [g for g in gold if g.kind.value == kind]
        used: set[int] = set()
        for pred in preds:
            best, best_iou = None, IOU
            for i, g in enumerate(golds):
                if i in used:
                    continue
                score = _iou((pred.start, pred.end), (g.char_start, g.char_end))
                if score >= best_iou and (kind != "date" or _same_value(pred.value, g.value)):
                    best, best_iou = i, score
            if best is None:
                counts[kind]["fp"] += 1
            else:
                used.add(best)
                counts[kind]["tp"] += 1
        counts[kind]["fn"] += len(golds) - len(used)
    return counts


def _f1(c: dict[str, int]) -> dict[str, float | int]:
    precision = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 0.0
    recall = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {**c, "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def _gold_by_version(
    world: Path, source: str = "documents"
) -> dict[tuple[str, int], list[ExtractionGoldSpan]]:
    files = {
        "documents": [world / "gold" / "extraction.jsonl"],
        "email": [world / EMAIL_GOLD],
        "all": [world / "gold" / "extraction.jsonl", world / EMAIL_GOLD],
    }[source]
    by_version: dict[tuple[str, int], list[ExtractionGoldSpan]] = defaultdict(list)
    for path in files:
        for row in _jsonl(path):
            span = ExtractionGoldSpan.model_validate(row)
            by_version[(span.doc_id, span.version)].append(span)
    return by_version


def _scores(documents: list[dict[str, Any]]) -> dict[str, dict[str, float | int]]:
    totals = {kind: {"tp": 0, "fp": 0, "fn": 0} for kind in KINDS}
    for document in documents:
        for kind in KINDS:
            for key in ("tp", "fp", "fn"):
                totals[kind][key] += document["counts"][kind][key]
    return {kind: _f1(totals[kind]) for kind in KINDS}


def rescore(report: dict[str, Any], world: Path) -> dict[str, Any]:
    """Score a saved report's predictions against the world's current gold, with no model call.

    E03 and usage stay as measured. A report saved before predictions were kept raises
    ``ValueError``."""
    by_version = _gold_by_version(world, report.get("source", "documents"))
    documents = []
    for document in report["documents"]:
        if "predictions" not in document:
            raise ValueError(
                f"{document['doc_id']}@{document['version']}: the report has no predictions"
                " (saved before they were kept); run the extraction again"
            )
        predictions = [Prediction(**p) for p in document["predictions"]]
        counts = match(predictions, by_version[(document["doc_id"], document["version"])])
        documents.append({**document, "counts": counts})
    scores = _scores(documents)
    return {
        **report,
        "documents": documents,
        "e02": scores,
        "targets": {
            **report["targets"],
            "claim_f1": scores["claim"]["f1"] >= TARGETS["claim"],
            "date_f1": scores["date"]["f1"] >= TARGETS["date"],
        },
        "rescored": {"gold_spans": sum(len(v) for v in by_version.values())},
    }


def _request(world: Path, document: DocumentVersion, injection_scan: str) -> ExtractionInput:
    spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
    persona = yaml.safe_load((world / "spec" / "persona.yaml").read_text(encoding="utf-8"))
    me = next(p for p in persona["people"] if p.get("is_self"))
    return ExtractionInput(
        title=document.title,
        chunks=chunks_for(document, spec["world_id"], injection_scan),
        provenance=document.provenance,
        anchor=document.anchor,
        timezone=spec["timezone"],
        user_name=me["name"],
        user_email=me.get("email"),
    )


@dataclass
class _Replayed:
    batches: list[Any]


@dataclass
class _Batch:
    verification: Any


def replay(
    report: dict[str, Any],
    world: Path,
    *,
    steps: frozenset[str] = frozenset(),
    role_span: str = ROLE_SPAN,
) -> dict[str, Any]:
    """Run the deterministic steps again on a saved report's model drafts, with ``steps``,
    and score the result against the world's gold: no model call. E03 and usage stay as
    measured. A report saved before drafts were kept raises ``ValueError``."""
    source = report.get("source", "documents")
    by_version = _gold_by_version(world, source)
    versions = {(d.doc_id, d.version): d for d in world_documents(world, source)}
    injection_scan = report.get("injection_scan", "email")
    documents = []
    for document in report["documents"]:
        if "drafts" not in document:
            raise ValueError(
                f"{document['doc_id']}@{document['version']}: the report has no drafts"
                " (saved before they were kept); run the extraction again"
            )
        key = (document["doc_id"], document["version"])
        request = _request(world, versions[key], injection_scan)
        by_labels = {tuple(c.label for c in b): b for b in plan_batches(request.chunks)}
        batches = []
        for saved in document["drafts"]:
            batch = by_labels[tuple(saved["labels"])]
            draft = DraftExtraction.model_validate(saved["draft"])
            batches.append(_Batch(finish_batch(draft, batch, request, steps=steps)))
        predictions = predictions_of(_Replayed(batches), role_span=role_span)
        counts = match(predictions, by_version[key])
        documents.append(
            {**document, "counts": counts, "predictions": [asdict(p) for p in predictions]}
        )
    scores = _scores(documents)
    return {
        **report,
        "documents": documents,
        "e02": scores,
        "steps": sorted(steps),
        "scorer": {"role_span": role_span},
        "targets": {
            **report["targets"],
            "claim_f1": scores["claim"]["f1"] >= TARGETS["claim"],
            "date_f1": scores["date"]["f1"] >= TARGETS["date"],
        },
        "replayed": {
            "from_steps": report.get("steps", []),
            "gold_spans": sum(len(v) for v in by_version.values()),
        },
    }


def _person_span(claim: Any, people: dict[str, str]) -> tuple[int, int] | None:
    """Where a role claim's person is named in its quote: the subject of a ``works_on`` or
    ``member_of`` claim whose value is an entity (DS2 rule 2: "the span is the name", with the
    person as the subject and the project as the value)."""
    if claim.predicate.value not in ROLE_PREDICATES or claim.object_ref is None:
        return None
    name = people.get(claim.subject_ref)
    if name is None:
        return None
    found = locate(name, claim.evidence.text, fold_case=True)
    if found is None:
        return None
    return claim.evidence.doc_start + found[0], claim.evidence.doc_start + found[1]


def predictions_of(outcome: Any, *, role_span: str = ROLE_SPAN) -> list[Prediction]:
    """``role_span`` "person" (the default since scorer 2): a ``works_on`` or ``member_of``
    claim about a person, with an entity as its value, is scored on the person's name in its
    quote, as the DS2 rule spans it; "value": on its value span, as scorer 1 did. A scope item
    given as text ("will build the web client") is scored on its value either way (rule 1)."""
    out: list[Prediction] = []
    for batch in outcome.batches:
        verification = batch.verification
        if verification is None:
            continue
        out += [
            Prediction("entity", e.span.doc_start, e.span.doc_end) for e in verification.entities
        ]
        people = {
            e.ref: e.name for e in verification.entities if e.entity_type is EntityType.PERSON
        }
        for claim in verification.claims:
            span = claim.value_span
            person = _person_span(claim, people) if role_span == "person" else None
            if person is not None:
                out.append(Prediction("claim", *person, None, claim.predicate.value))
                continue
            if claim.temporal is not None and claim.temporal.value is not None:
                out.append(
                    Prediction(
                        "date",
                        span.doc_start,
                        span.doc_end,
                        claim.temporal.value.isoformat(),
                        claim.predicate.value,
                    )
                )
            else:
                out.append(
                    Prediction("claim", span.doc_start, span.doc_end, None, claim.predicate.value)
                )
        out += [
            Prediction("commitment", c.evidence.doc_start, c.evidence.doc_end)
            for c in verification.commitments
        ]
    return out


def evaluate(
    world: Path,
    gateway: LlmGateway,
    *,
    only: set[str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    prompt_version: str = PROMPT_VERSION,
    injection_scan: str = "email",
    steps: frozenset[str] = frozenset(),
    value_pass: bool = False,
    source: str = "documents",
) -> dict[str, Any]:
    spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
    persona = yaml.safe_load((world / "spec" / "persona.yaml").read_text(encoding="utf-8"))
    me = next(p for p in persona["people"] if p.get("is_self"))
    world_id, timezone = spec["world_id"], spec["timezone"]
    by_version = _gold_by_version(world, source)
    usage = []
    documents = []
    for document in world_documents(world, source):
        if only is not None and document.doc_id not in only:
            continue
        ctx = CallContext.synthetic(
            purpose="eval", prompt_id=PROMPT_ID, prompt_version=prompt_version
        )
        request = ExtractionInput(
            title=document.title,
            chunks=chunks_for(document, world_id, injection_scan),
            provenance=document.provenance,
            anchor=document.anchor,
            timezone=timezone,
            user_name=me["name"],
            user_email=me.get("email"),
        )
        retries = 0
        drafts: list[dict[str, Any]] = []

        def keep(
            labels: list[str], draft: DraftExtraction, drafts: list[dict[str, Any]] = drafts
        ) -> None:
            drafts.append({"labels": labels, "draft": draft.model_dump(mode="json")})

        outcome = extract(
            gateway,
            ctx,
            request,
            prompt_version=prompt_version,
            steps=steps,
            value_pass=value_pass,
            on_draft=keep,
        )
        while (
            outcome.status == "failed"
            and outcome.error_code == "provider_error"
            and retries < PROVIDER_RETRIES
        ):
            sleep(RETRY_WAIT_S[retries])
            retries += 1
            drafts.clear()
            outcome = extract(
                gateway,
                ctx,
                request,
                prompt_version=prompt_version,
                steps=steps,
                value_pass=value_pass,
                on_draft=keep,
            )
        usage += outcome.usage
        predictions = predictions_of(outcome)
        counts = match(predictions, by_version[(document.doc_id, document.version)])
        documents.append(
            {
                "doc_id": document.doc_id,
                "version": document.version,
                "provenance": document.provenance,
                "status": outcome.status,
                "error_code": outcome.error_code,
                "provider_retries": retries,
                "counts": counts,
                "predictions": [asdict(p) for p in predictions],
                "drafts": drafts,
            }
        )

    calls, valid, repaired = schema_validity(usage)
    scores = _scores(documents)
    validity = round(valid / calls, 4) if calls else None
    route = gateway.routes["extraction"]
    return {
        "world_id": world_id,
        "prompt": {"id": PROMPT_ID, "version": prompt_version},
        "source": source,
        "injection_scan": injection_scan,
        "steps": sorted(steps),
        "value_pass": value_pass,
        "scorer": {"role_span": ROLE_SPAN},
        "model": {"adapter": route.adapter, "model": route.model},
        "e02": scores,
        "e03": {
            "structured_calls": calls,
            "valid": valid,
            "repaired": repaired,
            "rate": validity,
            "provider_failed": provider_failures(usage),
        },
        "targets": {
            "claim_f1": scores["claim"]["f1"] >= TARGETS["claim"],
            "date_f1": scores["date"]["f1"] >= TARGETS["date"],
            "schema_validity": validity is not None and validity >= TARGETS["schema_validity"],
        },
        "usage": {
            "tokens_in": sum(r.input_tokens for r in usage),
            "tokens_out": sum(r.output_tokens for r in usage),
            "cost_usd": round(sum(r.cost_usd for r in usage), 6),
        },
        "documents": documents,
        "failed_documents": [
            f"{d['doc_id']}@{d['version']}: {d['error_code']}"
            for d in documents
            if d["status"] == "failed"
        ],
        "provider_retries": sum(d["provider_retries"] for d in documents),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-extraction-eval")
    parser.add_argument(
        "world", type=Path, help="a built world folder, e.g. datasets/worlds/dev-01"
    )
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--source",
        choices=SOURCES,
        default="documents",
        help="score uploaded documents (MVP 1's DS2), the email bodies of an MVP 2 world"
        " (the DS2 extension), or both; --rescore and --replay use the report's own source",
    )
    parser.add_argument(
        "--rescore",
        type=Path,
        default=None,
        help="a saved report: score its predictions against the world's gold, no model call",
    )
    parser.add_argument(
        "--replay",
        type=Path,
        default=None,
        help="a saved report with drafts: run the deterministic steps of the current settings"
        " again on its model drafts and score them, no model call",
    )
    parser.add_argument(
        "--role-span",
        choices=("person", "value"),
        default=ROLE_SPAN,
        help="with --replay: score role claims about a person on the person's name (scorer 2,"
        " the default) or on their value span (scorer 1)",
    )
    args = parser.parse_args(argv)
    if args.rescore is not None:
        report = rescore(json.loads(args.rescore.read_text(encoding="utf-8")), args.world)
    elif args.replay is not None:
        report = replay(
            json.loads(args.replay.read_text(encoding="utf-8")),
            args.world,
            steps=frozenset(get_settings().extraction_steps),
            role_span=args.role_span,
        )
    else:
        settings = get_settings()
        gateway = build_gateway(settings, clock=SimulatedClock(system_clock.now()))
        report = evaluate(
            args.world,
            gateway,
            prompt_version=settings.extraction_prompt_version,
            injection_scan=settings.injection_scan,
            steps=frozenset(settings.extraction_steps),
            value_pass=settings.extraction_value_pass,
            source=args.source,
        )
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    e02, e03 = report["e02"], report["e03"]
    print(
        f"{report['world_id']} ({report.get('source', 'documents')}) with"
        f" {report['model']['adapter']}/{report['model']['model']}:"
    )
    for kind in KINDS:
        print(
            f"  {kind:<10} F1 {e02[kind]['f1']:.3f}"
            f" (P {e02[kind]['precision']:.3f}, R {e02[kind]['recall']:.3f})"
        )
    print(f"  E03 schema validity {e03['rate']}  ({e03['repaired']} repaired)")
    print(
        f"  failed documents {len(report['failed_documents'])},"
        f" provider retries {report['provider_retries']}"
    )
    print(f"  cost ${report['usage']['cost_usd']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
