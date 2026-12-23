"""MVP 2 extraction (M11) on a built world: email extraction quality on DS5's email gold.

Runs exactly the worker's code on every message the app can read: the message's ``.eml`` goes
through the product's normalizer and email document (``autonoetic.email``: subject, header
paragraph, new body text), the backend's chunker and ``autonoetic.extraction.engine.extract``
with ``provenance="email"`` and the message's ``Date`` as the anchor, as the worker does. The
email gold (``mvp2/extraction.jsonl``) is written on the message's new body text
(``mvp2/email_transcripts/<id>.txt``), which the email document contains verbatim after its
header paragraph; predictions are shifted to that text and matched with E02's matcher
(``extraction_eval.match``: same kind, IoU ≥ 0.5, dates by resolved value). A prediction taken
from the subject or the header lines matches no gold: the header is not a fact.

With ``--sources documents`` (or ``emails,documents``) the world's MVP 1 document versions run
too, scored against ``gold/extraction.jsonl`` exactly as ``extraction_eval`` does, so a prompt
change for email can be checked against MVP 1's claim F1.

Every prediction and each batch's model draft are kept, as in ``extraction_eval``.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction \
        datasets/worlds/dev-01 datasets/worlds/dev-02 --out eval/reports/<run>/mvp2-extraction.json
"""

import argparse
import json
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from autonoetic.clock import SimulatedClock, system_clock
from autonoetic.config import get_settings
from autonoetic.email import to_parsed_document
from autonoetic.email.mime import from_eml
from autonoetic.extraction.commitments import COMMITMENTS_PROMPT_ID
from autonoetic.extraction.draft import DraftExtraction, draft_schema
from autonoetic.extraction.engine import (
    ROUTE,
    ExtractionInput,
    _commitment_pass,
    extract,
    finish_batch,
    plan_batches,
    provider_failures,
    schema_validity,
)
from autonoetic.extraction.prompt import EMAIL_SECTION_ID, PROMPT_ID
from autonoetic.extraction.relations import RELATIONS_PROMPT_ID, DraftRelations
from autonoetic.extraction.verify import ChunkText
from autonoetic.llm_gateway import CallContext, LlmGateway, build_gateway
from autonoetic.parsing.chunker import chunk_document
from autonoetic.safety.injection import injected_spans, scan
from autonoetic_contracts.worlds import ExtractionGoldSpan

from autonoetic_eval.extraction_eval import (
    KINDS,
    NAMESPACE,
    PROVIDER_RETRIES,
    RETRY_WAIT_S,
    Prediction,
    _f1,
    _request,
    match,
    predictions_of,
    world_documents,
)
from autonoetic_eval.mvp2.world import Mvp2World, jsonl

SOURCES = ("emails", "documents")
EMAIL_GOLD = "mvp2/extraction.jsonl"
TRANSCRIPTS = "mvp2/email_transcripts"


@dataclass(frozen=True)
class Source:
    """One document version or one email message, as the worker would extract it."""

    kind: str  # "email" | "document"
    source: str  # "gmail:<thread>/<message>" or "<doc>@<version>"
    gold_key: tuple[str, int]  # (doc_id, version) in the gold file
    request: ExtractionInput
    offset: int  # where the gold's text starts in the document text (0 for a document)


def _shift(predictions: Sequence[Prediction], offset: int) -> list[Prediction]:
    if not offset:
        return list(predictions)
    return [
        Prediction(p.kind, p.start - offset, p.end - offset, p.value, p.predicate)
        for p in predictions
    ]


def email_sources(world: Mvp2World, injection_scan: str = "all") -> list[Source]:
    """Every message with email gold text, in the order it was sent. The chunks are the
    product's: the email document of ``autonoetic.email``, the backend's chunker, and the
    injection detector on every email chunk (``flagged``), as ``record_parse_result`` does."""
    persona = world.yaml("spec/persona.yaml")
    me = next(p for p in persona["people"] if p.get("is_self"))
    messages = world.messages
    found: list[Source] = []
    for text_path in sorted((world.path / TRANSCRIPTS).glob("*.txt")):
        message = messages[text_path.stem]
        body = text_path.read_text(encoding="utf-8")
        email = from_eml((world.path / message["eml"]).read_bytes())
        parsed = to_parsed_document(email)
        offset = parsed.text.find(body)
        if offset < 0:
            raise ValueError(f"{message['source']}: the gold text is not in the email document")
        version_id = uuid.uuid5(NAMESPACE, f"{world.world_id}/gmail/{text_path.stem}")
        chunks = [
            ChunkText(
                c.id,
                f"C{c.ordinal + 1}",
                c.text,
                c.char_start,
                c.token_count,
                flagged=scan(c.text) is not None,
                injected=tuple(injected_spans(c.text)) if injection_scan == "all" else (),
            )
            for c in chunk_document(parsed, version_id)
        ]
        found.append(
            Source(
                "email",
                str(message["source"]),
                (text_path.stem, 1),
                ExtractionInput(
                    title=email.subject or "(no subject)",
                    chunks=chunks,
                    anchor=datetime.fromisoformat(message["sent_at"]),
                    timezone=str(world.spec["timezone"]),
                    user_name=me["name"],
                    user_email=me.get("email"),
                    provenance="email",
                ),
                offset,
            )
        )
    return sorted(found, key=lambda s: s.request.anchor)


def document_sources(world: Mvp2World, injection_scan: str = "all") -> list[Source]:
    return [
        Source(
            "document",
            f"{d.doc_id}@{d.version}",
            (d.doc_id, d.version),
            _request(world.path, d, injection_scan),
            0,
        )
        for d in world_documents(world.path)
    ]


def _gold(world: Mvp2World, kind: str) -> dict[tuple[str, int], list[ExtractionGoldSpan]]:
    path = world.path / (EMAIL_GOLD if kind == "email" else "gold/extraction.jsonl")
    by_key: dict[tuple[str, int], list[ExtractionGoldSpan]] = defaultdict(list)
    for row in jsonl(path):
        span = ExtractionGoldSpan.model_validate(row)
        by_key[(span.doc_id, span.version)].append(span)
    return by_key


def scores(results: Sequence[dict[str, Any]]) -> dict[str, dict[str, float | int]]:
    totals = {kind: {"tp": 0, "fp": 0, "fn": 0} for kind in KINDS}
    for result in results:
        for kind in KINDS:
            for key in ("tp", "fp", "fn"):
                totals[kind][key] += result["counts"][kind][key]
    return {kind: _f1(totals[kind]) for kind in KINDS}


@dataclass(frozen=True)
class Options:
    """The extraction settings a run uses (``Settings`` fields of the same names)."""

    prompt_version: str
    steps: frozenset[str]
    value_pass: bool
    injection_scan: str
    email_section: str
    relations: str = "off"
    commitments: str = "1"

    @classmethod
    def from_settings(cls) -> "Options":
        s = get_settings()
        return cls(
            s.extraction_prompt_version,
            frozenset(s.extraction_steps),
            s.extraction_value_pass,
            s.injection_scan,
            s.extraction_email_section,
            s.extraction_relations,
            s.extraction_commitments,
        )

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "steps": sorted(self.steps)}


def run_source(
    gateway: LlmGateway,
    source: Source,
    gold: list[ExtractionGoldSpan],
    options: Options,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any], list[Any]]:
    """Extract one source as the worker would, score it, and keep its drafts and usage."""
    prompt_version = options.prompt_version
    ctx = CallContext.synthetic(purpose="eval", prompt_id=PROMPT_ID, prompt_version=prompt_version)
    drafts: list[dict[str, Any]] = []
    relation_drafts: list[dict[str, Any]] = []

    def keep(labels: list[str], draft: DraftExtraction) -> None:
        drafts.append({"labels": labels, "draft": draft.model_dump(mode="json")})

    def keep_relations(labels: list[str], answer: DraftRelations) -> None:
        relation_drafts.append({"labels": labels, "draft": answer.model_dump(mode="json")})

    def once() -> Any:
        drafts.clear()
        relation_drafts.clear()
        return extract(
            gateway,
            ctx,
            source.request,
            prompt_version=prompt_version,
            steps=options.steps,
            value_pass=options.value_pass,
            email_section=options.email_section,
            relations=options.relations,
            commitments=options.commitments,
            on_draft=keep,
            on_relations=keep_relations,
        )

    started = time.perf_counter()
    outcome = once()
    retries = 0
    while (
        outcome.status == "failed"
        and outcome.error_code == "provider_error"
        and retries < PROVIDER_RETRIES
    ):
        sleep(RETRY_WAIT_S[retries])
        retries += 1
        outcome = once()
    seconds = round(time.perf_counter() - started, 3)
    predictions = _shift(predictions_of(outcome), source.offset)
    result = {
        "kind": source.kind,
        "source": source.source,
        "doc_id": source.gold_key[0],
        "version": source.gold_key[1],
        "status": outcome.status,
        "error_code": outcome.error_code,
        "provider_retries": retries,
        "seconds": seconds,
        "counts": match(predictions, gold),
        "predictions": [asdict(p) for p in predictions],
        "drafts": drafts,
        "relation_drafts": relation_drafts,
        "relations": sum(
            len(b.verification.relations) for b in outcome.batches if b.verification is not None
        ),
    }
    return result, list(outcome.usage)


def evaluate(
    world_dir: Path,
    gateway: LlmGateway,
    options: Options,
    *,
    sources: Sequence[str] = ("emails",),
    only: set[str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """``progress`` sees one line per source as it finishes (a long run shows it is alive)."""
    world = Mvp2World.load(world_dir)
    planned: list[Source] = []
    if "documents" in sources:
        planned += document_sources(world, options.injection_scan)
    if "emails" in sources:
        planned += email_sources(world, options.injection_scan)
    golds = {"email": _gold(world, "email"), "document": _gold(world, "document")}
    results: list[dict[str, Any]] = []
    usage: list[Any] = []
    for source in planned:
        if only is not None and source.source not in only:
            continue
        result, used = run_source(
            gateway, source, golds[source.kind][source.gold_key], options, sleep=sleep
        )
        results.append(result)
        usage += used
        if progress is not None:
            progress(
                f"{world.world_id} {len(results)}/{len(planned)} {source.source}"
                f" {result['status']} {result['seconds']} s"
            )
    return report(world.world_id, gateway, options, results, usage)


def report(
    world_id: str,
    gateway: LlmGateway,
    options: Options,
    results: list[dict[str, Any]],
    usage: list[Any],
) -> dict[str, Any]:
    calls, valid, repaired = schema_validity(usage)
    route = gateway.routes["extraction"]
    by_kind = {kind: [r for r in results if r["kind"] == kind] for kind in ("email", "document")}
    seconds = sorted(r["seconds"] for r in by_kind["email"])
    return {
        "world_id": world_id,
        "prompt": {"id": PROMPT_ID, "version": options.prompt_version},
        "email_section": {"id": EMAIL_SECTION_ID, "version": options.email_section},
        "relations": {"id": RELATIONS_PROMPT_ID, "version": options.relations},
        "commitments": {"id": COMMITMENTS_PROMPT_ID, "version": options.commitments},
        "options": options.as_dict(),
        "model": {"adapter": route.adapter, "model": route.model},
        "e02_email": scores(by_kind["email"]),
        "e02_documents": scores(by_kind["document"]),
        "e03": {
            "structured_calls": calls,
            "valid": valid,
            "repaired": repaired,
            "rate": round(valid / calls, 4) if calls else None,
            "provider_failed": provider_failures(usage),
        },
        "email_seconds": {
            "messages": len(seconds),
            "p50": seconds[len(seconds) // 2] if seconds else None,
            "p95": seconds[min(len(seconds) - 1, int(0.95 * len(seconds)))] if seconds else None,
            "total": round(sum(seconds), 1),
        },
        "usage": {
            "tokens_in": sum(r.input_tokens for r in usage),
            "tokens_out": sum(r.output_tokens for r in usage),
        },
        "failed": [f"{r['source']}: {r['error_code']}" for r in results if r["status"] == "failed"],
        "provider_retries": sum(r["provider_retries"] for r in results),
        "results": results,
    }


def replay(
    saved: dict[str, Any], world_dir: Path, options: Options | None = None
) -> dict[str, Any]:
    """One world's saved report again: its model drafts through the deterministic steps of
    ``options`` (the report's own when None) and the verifier, scored with no model call.
    E03, usage and timings stay as measured."""
    world = Mvp2World.load(world_dir)
    options = options or Options(
        **{**saved["options"], "steps": frozenset(saved["options"]["steps"])}
    )
    sources = {
        s.source: s
        for s in email_sources(world, options.injection_scan)
        + document_sources(world, options.injection_scan)
    }
    golds = {"email": _gold(world, "email"), "document": _gold(world, "document")}

    @dataclass
    class _Replayed:
        batches: list[Any]

    @dataclass
    class _Batch:
        verification: Any

    results = []
    for result in saved["results"]:
        source = sources[result["source"]]
        by_labels = {tuple(c.label for c in b): b for b in plan_batches(source.request.chunks)}
        batches = [
            _Batch(
                finish_batch(
                    draft_schema(options.commitments).model_validate(d["draft"]),
                    by_labels[tuple(d["labels"])],
                    source.request,
                    steps=options.steps,
                    email_section=options.email_section,
                )
            )
            for d in result["drafts"]
        ]
        predictions = _shift(predictions_of(_Replayed(batches)), source.offset)
        counts = match(predictions, golds[source.kind][source.gold_key])
        results.append(
            {**result, "counts": counts, "predictions": [asdict(p) for p in predictions]}
        )
    by_kind = {k: [r for r in results if r["kind"] == k] for k in ("email", "document")}
    return {
        **saved,
        "options": options.as_dict(),
        "e02_email": scores(by_kind["email"]),
        "e02_documents": scores(by_kind["document"]),
        "replayed": {"from_options": saved["options"]},
        "results": results,
    }


def call_commitments(
    saved: dict[str, Any],
    world_dir: Path,
    gateway: LlmGateway,
    *,
    kinds: Sequence[str] = ("email", "document"),
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Commitments v2 on one world's saved report: the commitment call on each batch's saved
    model draft, as the engine makes it after the main answer, then the deterministic steps and
    the scoring (``replay``). The main answers are the saved ones, so claims, dates and entities
    stay exactly the report's: in a new run, the extra call between main calls changes the model
    server's state and the main answers vary (Z2, mvp2-z2-commitments-v2-call-dev-rev2)."""
    world = Mvp2World.load(world_dir)
    kept = saved["options"]
    scan = kept.get("injection_scan", "all")
    sources = {s.source: s for s in email_sources(world, scan) + document_sources(world, scan)}
    ctx = CallContext.synthetic(
        purpose="eval", prompt_id=PROMPT_ID, prompt_version=kept["prompt_version"]
    )
    chosen = [r for r in saved["results"] if r["kind"] in kinds]
    results = []
    for n, result in enumerate(chosen, start=1):
        source = sources[result["source"]]
        by_labels = {tuple(c.label for c in b): b for b in plan_batches(source.request.chunks)}
        started = time.perf_counter()
        drafts = []
        for d in result["drafts"]:
            labels = tuple(d["labels"])
            draft = DraftExtraction.model_validate(d["draft"])
            draft = _commitment_pass(gateway, ctx, ROUTE, source.request, by_labels[labels], draft)
            drafts.append({"labels": d["labels"], "draft": draft.model_dump(mode="json")})
        seconds = round(time.perf_counter() - started, 3)
        results.append({**result, "drafts": drafts, "commitment_seconds": seconds})
        if progress is not None:
            progress(f"{world.world_id} {n}/{len(chosen)} {source.source} {seconds} s")
    updated = {**saved, "options": {**kept, "commitments": "2"}, "results": results}
    return replay(updated, world_dir)


def pooled(reports: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """tp, fp and fn summed over the worlds, then P, R and F1 (as MVP 1 pooled DEV)."""
    results = [r for rep in reports for r in rep["results"]]
    return {
        "worlds": [rep["world_id"] for rep in reports],
        "e02_email": scores([r for r in results if r["kind"] == "email"]),
        "e02_documents": scores([r for r in results if r["kind"] == "document"]),
    }


def _print(name: str, block: dict[str, Any]) -> None:
    for part in ("e02_email", "e02_documents"):
        if not any(block[part][k]["tp"] + block[part][k]["fn"] for k in KINDS):
            continue
        cells = ", ".join(
            f"{k} {block[part][k]['f1']:.3f} (P {block[part][k]['precision']:.3f},"
            f" R {block[part][k]['recall']:.3f})"
            for k in KINDS
        )
        print(f"{name} {part}: {cells}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-mvp2-extraction")
    parser.add_argument("worlds", type=Path, nargs="+", help="built worlds with MVP 2 parts")
    parser.add_argument("--sources", default="emails", help="emails, documents or both")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--replay",
        type=Path,
        default=None,
        help="a saved report: run the current settings' deterministic steps again on its model"
        " drafts and score them, no model call (the worlds are where its worlds live)",
    )
    parser.add_argument(
        "--call-commitments",
        type=Path,
        default=None,
        help="a saved report: make the commitment call (commitments v2) on its model drafts for"
        " --sources, then score them (model calls for the commitments only)",
    )
    args = parser.parse_args(argv)
    if args.call_commitments is not None:
        saved = json.loads(args.call_commitments.read_text(encoding="utf-8"))
        by_id = {Mvp2World.load(w).world_id: w for w in args.worlds}
        gateway = build_gateway(get_settings(), clock=SimulatedClock(system_clock.now()))
        names = {"emails": "email", "documents": "document"}
        kinds = [names[s.strip()] for s in args.sources.split(",") if s.strip()]
        reports = [
            call_commitments(
                rep,
                by_id[rep["world_id"]],
                gateway,
                kinds=kinds,
                progress=lambda line: print(line, flush=True),
            )
            for rep in saved["worlds"]
        ]
        for rep in reports:
            _print(rep["world_id"], rep)
        out_called: dict[str, Any] = {"pooled": pooled(reports), "worlds": reports}
        _print("pooled", out_called["pooled"])
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(out_called, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        return 0
    if args.replay is not None:
        saved = json.loads(args.replay.read_text(encoding="utf-8"))
        by_id = {Mvp2World.load(w).world_id: w for w in args.worlds}
        current = Options.from_settings()
        reports = []
        for rep in saved["worlds"]:
            kept = rep["options"]
            options = Options(
                kept["prompt_version"],
                current.steps,
                kept["value_pass"],
                kept["injection_scan"],
                current.email_section,
                kept.get("relations", "off"),
                kept.get("commitments", "1"),
            )
            reports.append(replay(rep, by_id[rep["world_id"]], options))
            _print(rep["world_id"], reports[-1])
        out_replay: dict[str, Any] = {"pooled": pooled(reports), "worlds": reports}
        _print("pooled", out_replay["pooled"])
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(out_replay, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        return 0
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    unknown = sorted(set(sources) - set(SOURCES))
    if unknown:
        parser.error(f"unknown sources: {', '.join(unknown)}")
    settings = get_settings()
    gateway = build_gateway(settings, clock=SimulatedClock(system_clock.now()))
    options = Options.from_settings()
    reports = []
    for world in args.worlds:
        started = time.perf_counter()
        rep = evaluate(
            world, gateway, options, sources=sources, progress=lambda line: print(line, flush=True)
        )
        rep["wall_seconds"] = round(time.perf_counter() - started, 1)
        reports.append(rep)
        _print(rep["world_id"], rep)
        print(
            f"  E03 {rep['e03']['rate']}, failed {len(rep['failed'])},"
            f" retries {rep['provider_retries']}, {rep['wall_seconds']} s"
        )
    out: dict[str, Any] = {"pooled": pooled(reports), "worlds": reports}
    if len(reports) > 1:
        _print("pooled", out["pooled"])
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
