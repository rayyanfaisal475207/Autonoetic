"""Relations and commitment owners at extraction (M11) against DS5b's relation gold.

Scores a saved ``mvp2_extraction`` report with no model call: each source's model drafts go
through the product's deterministic steps and verifier again (``finish_batch``), and the
relation call's answers (when the run made them) through ``verify_relations``. The world model
is not involved: E05 (``scorers.graph``) scores the relationships the world model holds at the
end (MVP2 2, R4); this scores what extraction proposes, which R4 starts from.

**Entities to gold IDs.** A verified entity maps to the persona's people and projects
(``spec/persona.yaml``): a person by email address, else by name (every word of the mention,
titles dropped, is a word of the name; an initial matches its word); a project or course by
its ID, code or title. A name two people share ("Ali Khan") maps to both.

**Relations** (gold rows other than commitments, stated in a document or an email; Drive-only
rows are out of reach and counted apart). A proposal matches a gold row on subject, predicate
and object; the object of ``works_on`` may be text ("the web client"), compared without case,
punctuation or a leading article. Proposals are counted once per world by that key.

* ``relations``: precision, recall and F1. The gold's ``status`` is the world model's at the
  end (a later version makes an earlier one ``former``; a dispute makes it ``possible``), so
  it is reported for the matched rows, not scored as extraction's.
* ``wrong_owner``: proposals with the gold's predicate and object but another subject. A
  relationship belongs to its subject (REQ-4.8-07), so a wrong subject is a wrong owner.
* the **baseline** is MVP 1's: the main answer's ``supervised_by``, ``member_of`` and
  ``works_on`` claims, read as relations. With the relation call (``relations/v1``) its
  relations are scored the same way.

**Commitment owners** (gold commitment rows). A verified commitment matches a gold row when
its quote overlaps the row's evidence in the same source (IoU ≥ 0.5). Its owner is
*established* when it has an owner with an owner confidence at R7's threshold
(``autonoetic.commitments.owner.OWNER_CONFIDENCE_MIN``, 0.7, for commitments v1 and v2
alike; runs before 2026-12-15 used commitments v2's own 0.6); otherwise it is ``uncertain``.
Per gold row:

* the text names the owner: ``correct``, ``wrong`` (another person) or ``uncertain``;
* the text names nobody (gold owner null): ``kept_uncertain`` or ``assigned`` (an owner given
  silently, which REQ-4.12-08 forbids);
* the name is ambiguous in the world (gold ``owner_uncertain``, two people share it): which
  identity resolution settles, reported apart.
"""

import argparse
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from autonoetic.clock import SimulatedClock, system_clock
from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN
from autonoetic.config import get_settings
from autonoetic.extraction.draft import DraftExtraction, draft_schema
from autonoetic.extraction.engine import ROUTE, _relation_pass, finish_batch, plan_batches
from autonoetic.extraction.prompt import PROMPT_ID
from autonoetic.extraction.relations import RELATIONS_PROMPT_ID, DraftRelations, verify_relations
from autonoetic.extraction.verify import BatchVerification, VerifiedEntity, VerifiedRelation
from autonoetic.llm_gateway import CallContext, LlmGateway, build_gateway
from autonoetic_contracts.extraction import RELATION_PREDICATES, EntityType

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp2_extraction import Source, document_sources, email_sources

IOU = 0.5
_TITLE = re.compile(r"^(?:dr|prof|mr|mrs|ms|miss|sir)\.?$")
_ARTICLE = re.compile(r"^(?:the|a|an)\s+")


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.casefold()) if w and not _TITLE.match(w)]


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def object_text(text: str) -> str:
    return _ARTICLE.sub("", " ".join(re.split(r"[^a-z0-9]+", text.casefold())).strip())


@dataclass
class Registry:
    """The persona's people and projects, to map an extracted entity to gold IDs."""

    self_id: str
    people: dict[str, dict[str, Any]]
    projects: dict[str, dict[str, Any]]

    @classmethod
    def of(cls, world: Mvp2World) -> "Registry":
        persona = world.yaml("spec/persona.yaml")
        return cls(
            str(persona["self_id"]),
            {str(p["person_id"]): p for p in persona.get("people", [])},
            {str(p["project_id"]): p for p in persona.get("projects", [])},
        )

    def _person(self, name: str) -> set[str]:
        mention = _words(name)
        if not mention:
            return set()
        found = set()
        for pid, person in self.people.items():
            words = _words(str(person["name"]))
            if all(
                m in words or (len(m) == 1 and any(w.startswith(m) for w in words)) for m in mention
            ) and any(len(m) > 1 for m in mention):
                found.add(pid)
        return found

    def _project(self, name: str) -> set[str]:
        key = _alnum(name)
        if not key:
            return set()
        found = set()
        for pid, project in self.projects.items():
            code = _alnum(str(project.get("code") or ""))
            title = _alnum(str(project.get("title") or ""))
            named = key == _alnum(pid) or (code and code in key) or (title and title in key)
            if named or (len(key) >= 4 and title and key in title):
                found.add(pid)
        return found

    def ids(self, entity: VerifiedEntity | None) -> set[str]:
        if entity is None:
            return set()
        if entity.is_self:
            return {self.self_id}
        if entity.email:
            by_email = {
                pid
                for pid, p in self.people.items()
                if str(p.get("email") or "").casefold() == entity.email
            }
            if by_email:
                return by_email
        if entity.entity_type in (EntityType.PERSON, EntityType.ORGANIZATION):
            return self._person(entity.name) or self._project(entity.name)
        return self._project(entity.name) or self._person(entity.name)


@dataclass(frozen=True)
class Proposed:
    """One relation an extraction proposes, mapped to gold IDs (or text for a works_on part)."""

    subject: frozenset[str]
    subject_name: str
    predicate: str
    object: frozenset[str]
    object_name: str
    status: str
    source: str

    def key(self) -> tuple[Any, ...]:
        return (
            self.subject or self.subject_name.casefold(),
            self.predicate,
            self.object or object_text(self.object_name),
        )


@dataclass
class Verified:
    source: Source
    batches: list[BatchVerification] = field(default_factory=list)
    # The relation call's verified relations, with the entities they may name (relations/v1).
    relations: list[tuple[VerifiedRelation, dict[str, VerifiedEntity]]] = field(
        default_factory=list
    )


def relations_version(report: dict[str, Any]) -> str:
    """The relation prompt a report's relation drafts came from: the relation call on saved
    drafts records it under ``relations``, an engine run in its options; "1" before v2."""
    called = report.get("relations")
    if isinstance(called, dict) and called.get("version"):
        return str(called["version"])
    used = str(report.get("options", {}).get("relations", "off"))
    return used if used != "off" else "1"


def replay_report(
    world: Mvp2World, report: dict[str, Any], *, steps: Iterable[str] | None = None
) -> list[Verified]:
    """Each source's drafts through the deterministic steps and the verifier again."""
    options = report.get("options", {})
    used = frozenset(options.get("steps", []) if steps is None else steps)
    version = relations_version(report)
    scan = options.get("injection_scan", "all")
    sources = {s.source: s for s in email_sources(world, scan) + document_sources(world, scan)}
    out: list[Verified] = []
    for result in report["results"]:
        source = sources[result["source"]]
        by_labels = {tuple(c.label for c in b): b for b in plan_batches(source.request.chunks)}
        verified = Verified(source)
        by_batch: dict[tuple[str, ...], BatchVerification] = {}
        for saved in result.get("drafts", []):
            labels = tuple(saved["labels"])
            draft = draft_class(options).model_validate(saved["draft"])
            checked = finish_batch(
                draft,
                by_labels[labels],
                source.request,
                steps=used,
                email_section=options.get("email_section", "off"),
            )
            verified.batches.append(checked)
            by_batch[labels] = checked
        for saved in result.get("relation_drafts", []):
            labels = tuple(saved["labels"])
            main = by_batch.get(labels)
            if main is None:
                continue
            found = verify_relations(
                DraftRelations.model_validate(saved["draft"]),
                main.entities,
                by_labels[labels],
                anchor=source.request.anchor,
                timezone=source.request.timezone,
                version=version,
            )
            entities = _entities(main, found.entities)
            verified.relations += [(r, entities) for r in found.relations]
        out.append(verified)
    return out


def draft_class(options: dict[str, Any]) -> type[DraftExtraction]:
    return draft_schema(str(options.get("commitments", "1")))


def _entities(
    batch: BatchVerification, extra: Sequence[VerifiedEntity] = ()
) -> dict[str, VerifiedEntity]:
    return {e.ref: e for e in batch.entities} | {e.ref: e for e in extra}


def baseline_relations(registry: Registry, verified: Sequence[Verified]) -> list[Proposed]:
    """MVP 1's relations: the main answer's relation-predicate claims."""
    found: list[Proposed] = []
    for item in verified:
        for batch in item.batches:
            entities = _entities(batch)
            for claim in batch.claims:
                if claim.predicate not in RELATION_PREDICATES:
                    continue
                subject = entities.get(claim.subject_ref)
                target = entities.get(claim.object_ref) if claim.object_ref else None
                found.append(
                    Proposed(
                        frozenset(registry.ids(subject)),
                        subject.name if subject else claim.subject_ref,
                        claim.predicate.value,
                        frozenset(registry.ids(target)),
                        target.name if target else claim.value_display,
                        "current",
                        item.source.source,
                    )
                )
    return found


def v1_relations(registry: Registry, verified: Sequence[Verified]) -> list[Proposed]:
    """The relation call's relations (relations/v1)."""
    found: list[Proposed] = []
    for item in verified:
        for relation, entities in item.relations:
            subject = entities.get(relation.subject_ref)
            target = entities.get(relation.object_ref)
            found.append(
                Proposed(
                    frozenset(registry.ids(subject)),
                    subject.name if subject else relation.subject_ref,
                    relation.predicate.value,
                    frozenset(registry.ids(target)),
                    target.name if target else relation.object_ref,
                    relation.status.value,
                    item.source.source,
                )
            )
    return found


def reachable(row: dict[str, Any]) -> bool:
    return any(e["kind"] in ("document", "email") for e in row["evidence"])


def score_relations(gold: Sequence[dict[str, Any]], proposed: Sequence[Proposed]) -> dict[str, Any]:
    rows = [r for r in gold if r["predicate"] != "commitment"]
    in_reach = [r for r in rows if reachable(r)]
    distinct: dict[tuple[Any, ...], Proposed] = {}
    for p in proposed:
        distinct.setdefault(p.key(), p)

    def same_object(p: Proposed, row: dict[str, Any]) -> bool:
        """The object's ID, or for a part given as text ("the web client") the same words, or
        one part of a listed pair ("the backend API" of "the backend API and the scheduling
        service"), at least two words long."""
        if row["object"] in p.object:
            return True
        if not p.object_name:
            return False
        said, gold = object_text(p.object_name), object_text(str(row["object"]))
        shorter = min(said, gold, key=len)
        return said == gold or (len(shorter.split()) >= 2 and (said in gold or gold in said))

    matched: dict[str, Proposed] = {}
    used: set[tuple[Any, ...]] = set()
    for row in in_reach:
        for key, p in distinct.items():
            if key in used or p.predicate != row["predicate"]:
                continue
            if row["subject"] in p.subject and same_object(p, row):
                matched[row["relation_id"]] = p
                used.add(key)
                break
    wrong_owner = [
        p
        for key, p in distinct.items()
        if key not in used
        and any(
            p.predicate == row["predicate"]
            and same_object(p, row)
            and row["subject"] not in p.subject
            for row in in_reach
        )
    ]
    tp, fp, fn = len(matched), len(distinct) - len(matched), len(in_reach) - len(matched)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    by_predicate: dict[str, dict[str, int]] = {}
    for row in in_reach:
        cell = by_predicate.setdefault(row["predicate"], {"gold": 0, "found": 0})
        cell["gold"] += 1
        cell["found"] += int(row["relation_id"] in matched)
    return {
        "gold": len(rows),
        "in_reach": len(in_reach),
        "out_of_reach": len(rows) - len(in_reach),
        "proposed": len(distinct),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "wrong_owner": len(wrong_owner),
        "wrong_owner_examples": sorted(
            f"{p.subject_name} {p.predicate} {p.object_name} ({p.source})" for p in wrong_owner
        )[:10],
        "by_predicate": by_predicate,
        "gold_status_of_matched": dict(
            Counter(r["status"] for r in in_reach if r["relation_id"] in matched)
        ),
        "proposed_status": dict(Counter(p.status for p in distinct.values())),
        "missed": sorted(
            f"{r['subject']} {r['predicate']} {r['object']}"
            for r in in_reach
            if r["relation_id"] not in matched
        ),
        "errors": errors(in_reach, matched, distinct, used, same_object),
    }


def errors(
    in_reach: Sequence[dict[str, Any]],
    matched: dict[str, Proposed],
    distinct: dict[tuple[Any, ...], Proposed],
    used: set[tuple[Any, ...]],
    same_object: Callable[[Proposed, dict[str, Any]], bool],
) -> dict[str, Any]:
    """Why each gold relation was missed, by its predicate (a diagnostic; P, R and F1 are
    the counts above): proposed with another predicate (same people and thing), proposed the
    other way round (subject and object swapped), proposed for another subject (a wrong
    owner), or not proposed. And the false positives by the predicate proposed."""
    spare = [p for key, p in distinct.items() if key not in used]
    missed: dict[str, Counter[str]] = {}
    for row in in_reach:
        if row["relation_id"] in matched:
            continue
        subject, target = row["subject"], str(row["object"])
        if any(subject in p.subject and same_object(p, row) for p in spare):
            why = "other_predicate"
        elif any(subject in p.object and target in p.subject for p in spare):
            why = "reversed"
        elif any(p.predicate == row["predicate"] and same_object(p, row) for p in spare):
            why = "wrong_owner"
        else:
            why = "not_proposed"
        missed.setdefault(row["predicate"], Counter())[why] += 1
    return {
        "missed": {k: dict(v) for k, v in sorted(missed.items())},
        "false_positives": dict(sorted(Counter(p.predicate for p in spare).items())),
    }


def _iou(a: tuple[int, int], b: tuple[int, int]) -> float:
    overlap = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return overlap / union if union else 0.0


def owner_established(commitment: Any) -> bool:
    """R7's owner policy, which the worker stores the commitment with: an owner the verifier
    kept, named with at least ``OWNER_CONFIDENCE_MIN`` (``commitments.owner.owner_uncertain``)."""
    return commitment.owner_ref is not None and commitment.owner_confidence >= OWNER_CONFIDENCE_MIN


def score_owners(
    registry: Registry,
    gold: Sequence[dict[str, Any]],
    verified: Sequence[Verified],
    version: str,
) -> dict[str, Any]:
    rows = [r for r in gold if r["predicate"] == "commitment" and reachable(r)]
    outcome: dict[str, Counter[str]] = {
        "named": Counter(),
        "nobody": Counter(),
        "ambiguous": Counter(),
    }
    found: set[str] = set()
    examples: list[str] = []
    by_kind: dict[str, Counter[str]] = {"email": Counter(), "document": Counter()}
    for item in verified:
        source = item.source
        for batch in item.batches:
            entities = _entities(batch)
            for commitment in batch.commitments:
                span = (
                    commitment.evidence.doc_start - source.offset,
                    commitment.evidence.doc_end - source.offset,
                )
                row = next(
                    (
                        r
                        for r in rows
                        if r["relation_id"] not in found
                        and any(
                            e["source"] == source.source
                            and _iou(span, (e["char_start"], e["char_end"])) >= IOU
                            for e in r["evidence"]
                        )
                    ),
                    None,
                )
                if row is None:
                    continue
                found.add(row["relation_id"])
                established = owner_established(commitment)
                owner = entities.get(commitment.owner_ref) if commitment.owner_ref else None
                ids = registry.ids(owner) if established else set()
                if row["owner"] is None:
                    group, verdict = "nobody", "assigned" if established else "kept_uncertain"
                elif row.get("owner_uncertain"):
                    group = "ambiguous"
                    verdict = (
                        "uncertain"
                        if not established
                        else "named"
                        if row["owner"] in ids
                        else "wrong"
                    )
                else:
                    group = "named"
                    verdict = (
                        "uncertain"
                        if not established
                        else "correct"
                        if row["owner"] in ids
                        else "wrong"
                    )
                outcome[group][verdict] += 1
                by_kind[source.kind][f"{group}:{verdict}"] += 1
                if verdict in ("wrong", "assigned") and len(examples) < 12:
                    examples.append(
                        f"{source.source}: {commitment.description[:60]!r} owner"
                        f" {owner.name if owner else None} ({commitment.owner_confidence}),"
                        f" gold {row['owner']}"
                    )
    named = outcome["named"]
    matched_named = sum(named.values())
    return {
        "version": version,
        "gold_rows": len(rows),
        "matched": len(found),
        "named": dict(named),
        "nobody": dict(outcome["nobody"]),
        "ambiguous": dict(outcome["ambiguous"]),
        "owner_accuracy_named": round(named["correct"] / matched_named, 4)
        if matched_named
        else None,
        "silent_assignments": outcome["nobody"]["assigned"],
        "by_kind": {kind: dict(counts) for kind, counts in by_kind.items()},
        "examples": examples,
    }


def score(world_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    world = Mvp2World.load(world_dir)
    registry = Registry.of(world)
    gold = world.gold("relations")
    verified = replay_report(world, report)
    version = str(report.get("options", {}).get("commitments", "1"))
    result: dict[str, Any] = {
        "world_id": world.world_id,
        "baseline_relations": score_relations(gold, baseline_relations(registry, verified)),
        "commitment_owners": score_owners(registry, gold, verified, version),
    }
    if any(r.get("relation_drafts") for r in report["results"]):
        part = f"relations_v{relations_version(report)}"
        result[part] = score_relations(gold, v1_relations(registry, verified))
    return result


def _summed(tables: Sequence[dict[str, dict[str, int]]]) -> dict[str, dict[str, int]]:
    out: dict[str, Counter[str]] = {}
    for table in tables:
        for key, counts in table.items():
            out.setdefault(key, Counter()).update(counts)
    return {k: dict(v) for k, v in sorted(out.items())}


def pooled(per_world: Sequence[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for part in ("baseline_relations", "relations_v1", "relations_v2"):
        blocks = [w[part] for w in per_world if part in w]
        if not blocks:
            continue
        tp, fp, fn = (sum(b[k] for b in blocks) for k in ("tp", "fp", "fn"))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[part] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "wrong_owner": sum(b["wrong_owner"] for b in blocks),
            "out_of_reach": sum(b["out_of_reach"] for b in blocks),
            "by_predicate": _summed([b["by_predicate"] for b in blocks]),
            "errors": {
                "missed": _summed([b["errors"]["missed"] for b in blocks if "errors" in b]),
                "false_positives": dict(
                    sum(
                        (Counter(b["errors"]["false_positives"]) for b in blocks if "errors" in b),
                        Counter(),
                    )
                ),
            },
        }
    owners = [w["commitment_owners"] for w in per_world]
    named: Counter[str] = Counter()
    nobody: Counter[str] = Counter()
    ambiguous: Counter[str] = Counter()
    for o in owners:
        named.update(o["named"])
        nobody.update(o["nobody"])
        ambiguous.update(o["ambiguous"])
    total_named = sum(named.values())
    kinds: dict[str, Counter[str]] = {"email": Counter(), "document": Counter()}
    for o in owners:
        for kind, counts in o.get("by_kind", {}).items():
            kinds[kind].update(counts)
    out["commitment_owners"] = {
        "by_kind": {kind: dict(counts) for kind, counts in kinds.items()},
        "gold_rows": sum(o["gold_rows"] for o in owners),
        "matched": sum(o["matched"] for o in owners),
        "named": dict(named),
        "nobody": dict(nobody),
        "ambiguous": dict(ambiguous),
        "owner_accuracy_named": round(named["correct"] / total_named, 4) if total_named else None,
        "silent_assignments": nobody["assigned"],
    }
    return out


def call_relations(
    world_dir: Path,
    report: dict[str, Any],
    gateway: LlmGateway,
    progress: Callable[[str], None] | None = None,
    version: str = "1",
) -> dict[str, Any]:
    """The relation call (relations/v1 or v2) on a saved report's model drafts, as the engine makes
    it after the main answer: the same main answer, so only the relation prompt varies.
    Returns the report with each batch's answer in ``relation_drafts``."""
    world = Mvp2World.load(world_dir)
    scan = report.get("options", {}).get("injection_scan", "all")
    sources = {s.source: s for s in email_sources(world, scan) + document_sources(world, scan)}
    ctx = CallContext.synthetic(purpose="eval", prompt_id=PROMPT_ID, prompt_version="2")
    schema = draft_class(report.get("options", {}))  # commitments v2 drafts carry a status
    results = []
    for n, result in enumerate(report["results"], start=1):
        source = sources[result["source"]]
        by_labels = {tuple(c.label for c in b): b for b in plan_batches(source.request.chunks)}
        answers = []
        started = time.perf_counter()
        for saved in result.get("drafts", []):
            draft = schema.model_validate(saved["draft"])
            if not draft.entities:
                continue
            batch = by_labels[tuple(saved["labels"])]
            answer = _relation_pass(gateway, ctx, ROUTE, source.request, batch, draft, version)
            if answer is not None:
                answers.append({"labels": saved["labels"], "draft": answer.model_dump(mode="json")})
        seconds = round(time.perf_counter() - started, 3)
        results.append({**result, "relation_drafts": answers, "relation_seconds": seconds})
        if progress is not None:
            progress(f"{world.world_id} {n}/{len(report['results'])} {source.source} {seconds} s")
    return {
        **report,
        "relations": {"id": RELATIONS_PROMPT_ID, "version": version},
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-mvp2-relations")
    parser.add_argument("report", type=Path, help="a saved mvp2_extraction report")
    parser.add_argument("--datasets", type=Path, default=Path("datasets/worlds"))
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--call-relations",
        type=Path,
        default=None,
        help="make the relation call on the report's drafts (model calls) and save the report"
        " with its answers there, then score it",
    )
    parser.add_argument(
        "--relations-version",
        choices=("1", "2"),
        default="1",
        help="the relation prompt for --call-relations (relations/v1 or v2)",
    )
    args = parser.parse_args(argv)
    saved = json.loads(args.report.read_text(encoding="utf-8"))
    if args.call_relations is not None:
        settings = get_settings()
        gateway = build_gateway(settings, clock=SimulatedClock(system_clock.now()))
        saved = {
            **saved,
            "worlds": [
                call_relations(
                    args.datasets / rep["world_id"],
                    rep,
                    gateway,
                    progress=lambda line: print(line, flush=True),
                    version=args.relations_version,
                )
                for rep in saved["worlds"]
            ],
        }
        args.call_relations.parent.mkdir(parents=True, exist_ok=True)
        args.call_relations.write_text(
            json.dumps(saved, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    per_world = [score(args.datasets / rep["world_id"], rep) for rep in saved["worlds"]]
    out = {"pooled": pooled(per_world), "worlds": per_world}
    print(json.dumps(out["pooled"], indent=2, sort_keys=True))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
