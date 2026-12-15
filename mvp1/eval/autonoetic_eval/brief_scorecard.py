"""Brief model scorecard (M13) on DS6a meeting gold: ``brief/v1`` and ``judge_brief/v1``.

The brief pipeline (MVP2 8, R8) is not built yet, so each scenario's **evidence pack** is
assembled from its gold, as a pipeline with perfect retrieval would hand it to the generation
step: the meeting and its attendees (with name collisions marked), the context and deadline
facts with their exact evidence, the changes (before and after), the commitments (owner, or
an uncertain owner), the conflicts (every competing value, settled or disputed) and the
missing access. To tempt the model as real evidence does, the pack also holds each fact's
**older and lower-authority statements** that the app could read before the brief (the world
ledger's statements whose value the gold forbids), marked "not current". Values only a
disconnected source states are not in the pack (the app can't know them).

So the scorecard measures the **generation model**, not retrieval: what it selects, whether
its texts state only what they cite (the judge), whether a stale value leaks (E21's forbidden
claims), and how long it takes. E21 on the real pipeline is Z4's.

Per scenario instance (base and three counterfactual variants):

1. ``brief/v1`` on the ``brief`` route → ``BriefAnswer`` → ``MeetingBriefDraft``
   (``autonoetic.briefs.prompt.to_draft``; the contract's validator runs);
2. ``judge_brief/v1`` on the ``brief_judge`` route over the draft's free texts;
3. the draft read back as E21's brief shape and scored by ``scorers.brief`` (contextual
   correctness, traceability, commitment F1, change and contradiction recall, forbidden
   claims): a deadline counts with the value it copies from the pack, a context fact only
   when a text that cites it states its value; a conflict counts when a question or text
   cites its values (a dispute) or states its chosen value.

``--structured`` adds the no-model reference: every current dated fact as a deadline, every
change, commitment and conflict, no text (the template brief R8 falls back to).

Latency is the wall time of each call through the gateway (the tunnel's round trip
included); VRAM is ``ollama ps`` through the API before and after the run.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard \
        datasets/worlds/dev-01 datasets/worlds/dev-02 --out eval/reports/<run>/scorecard.json
"""

import argparse
import json
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from autonoetic.briefs.judge import (
    JUDGE_BRIEF_PROMPT_ID,
    JUDGE_BRIEF_PROMPT_VERSIONS,
    NOT_JUDGED,
    JudgeAnswer,
    JudgeItem,
    build_judge_messages,
    judged_items,
    verdicts,
)
from autonoetic.briefs.prompt import (
    BRIEF_PROMPT_ID,
    BRIEF_PROMPT_VERSIONS,
    AnswerChange,
    AnswerQuestion,
    BriefAnswer,
    BriefPack,
    PackChange,
    PackCommitment,
    PackConflict,
    PackEvidence,
    PackFact,
    PackMissing,
    PackPerson,
    build_brief_messages,
    texts,
    to_draft,
)
from autonoetic.clock import SimulatedClock, system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.llm_gateway import CallContext, GatewayError, LlmGateway, build_gateway
from autonoetic_contracts.briefs import MeetingBriefDraft
from pydantic import ValidationError

from autonoetic_eval.mvp2.world import Mvp2World, at
from autonoetic_eval.scorers import brief as e21
from autonoetic_eval.scorers import contains, mean

NAMESPACE = uuid.UUID("0b6f3c2e-7d41-4f6a-9a55-2e1f0c9d8b71")
ROUTE, JUDGE_ROUTE = "brief", "brief_judge"
PROVIDERS = {"gmail": "gmail", "drive": "google_drive", "upload": "upload", "calendar": "calendar"}
EFFECTS = {
    "gmail": "email facts and commitments are not considered",
    "drive": "Drive files are not considered",
    "upload": "that upload is not considered",
    "calendar": "calendar changes are not considered",
}


def _id(*parts: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, "/".join(parts))


def _iso(value: object) -> datetime | date | None:
    if not value:
        return None
    text = str(value)
    try:
        return date.fromisoformat(text) if len(text) == 10 else datetime.fromisoformat(text)
    except ValueError:
        return None


@dataclass
class Ledger:
    """Every statement of every fact (MVP 1 and MVP 2 ledgers): value, display, sources."""

    statements: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    facts: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def of(cls, world: Mvp2World) -> "Ledger":
        ledger = cls()
        for row in world.rows("ledger/ledger.jsonl"):
            if row["type"] == "fact":
                ledger.facts[row["fact_id"]] = row
                ledger.statements.setdefault(row["fact_id"], []).extend(row["statements"])
        for row in world.rows("mvp2/ledger.jsonl"):
            if row.get("type") == "fact":  # a fact only email or Drive states
                ledger.facts.setdefault(row["fact_id"], row)
                ledger.statements.setdefault(row["fact_id"], []).extend(row["statements"])
            elif row.get("type") == "statement":  # a new statement of an MVP 1 fact
                ledger.statements.setdefault(row["fact_id"], []).append(row)
        return ledger

    def iso(self, fact_id: str, display: str) -> datetime | date | None:
        for s in self.statements.get(fact_id, []):
            if s.get("display") == display:
                return _iso(s.get("value"))
        return None


@dataclass
class Built:
    pack: BriefPack
    by_ref: dict[str, dict[str, Any]]  # ref → what it is, for reading the brief back


class Packer:
    def __init__(self, world: Mvp2World) -> None:
        self.world = world
        self.ledger = Ledger.of(world)
        persona = world.yaml("spec/persona.yaml")
        self.people = {str(p["person_id"]): p for p in persona.get("people", [])}
        self.projects = {str(p["project_id"]): p for p in persona.get("projects", [])}
        self.self_name = next(
            (str(p["name"]) for p in persona.get("people", []) if p.get("is_self")), "the user"
        )
        self.learned = world.learned_at

    def subject(self, ref: str | None) -> str:
        if ref in self.projects:
            p = self.projects[ref]
            return " ".join(x for x in (p.get("code"), p.get("title")) if x)
        if ref in self.people:
            return str(self.people[ref]["name"])
        return str(ref or "")

    def build(self, row: dict[str, Any]) -> Built:
        instance = e21.instance(row)
        refs = iter(range(1, 1000))
        by_ref: dict[str, dict[str, Any]] = {}

        def evidence(rows: Sequence[dict[str, Any]], authority: str | None = None) -> PackEvidence:
            ref = f"E{next(refs)}"
            sources = [str(r["source"]) for r in rows if r.get("source")] or ["unknown"]
            quotes = [str(r["quote"]) for r in rows if r.get("quote")]
            return PackEvidence(
                ref,
                (_id(self.world.world_id, instance, ref),),  # one evidence row per item
                ", ".join(dict.fromkeys(sources)),
                authority,
                quotes[0] if quotes else None,
            )

        as_of = at(row["as_of"])
        meeting = evidence(
            [{"source": f"calendar:{row['event']['event_id']}", "quote": row["title"]}]
        )
        by_ref[meeting.ref] = {"kind": "meeting", "sources": [meeting.source]}
        people: list[PackPerson] = []
        by_person: dict[str, PackPerson] = {}
        for n, p in enumerate(row["people"], start=1):
            person = PackPerson(
                f"P{n}",
                _id(self.world.world_id, "person", str(p["person_id"])),
                str(p["name"]),
                p.get("email"),
                bool(p.get("organizer")),
                bool(p.get("self")),
                tuple(
                    str(self.people.get(o, {}).get("name", o))
                    for o in p.get("shares_name_with", [])
                ),
            )
            people.append(person)
            by_person[str(p["person_id"])] = person
        sections = row["sections"]
        facts: list[PackFact] = []
        seen_values: set[tuple[str, str]] = set()

        def fact(item: dict[str, Any], *, current: bool = True) -> PackFact:
            ev = evidence(item.get("evidence", []), item.get("authority"))
            f = PackFact(
                ev.ref,
                self.subject(
                    item.get("subject") or self.ledger.facts.get(item["fact_id"], {}).get("subject")
                ),
                str(item.get("qualifier") or item.get("predicate") or "fact"),
                str(item.get("predicate") or ""),
                str(item["value"]),
                self.ledger.iso(item["fact_id"], str(item["value"])),
                current,
                ev,
                item["fact_id"],
            )
            by_ref[ev.ref] = {
                "kind": "fact",
                "fact_id": item["fact_id"],
                "value": str(item["value"]),
                "current": current,
                "sources": [s.strip() for s in ev.source.split(",")],
            }
            seen_values.add((item["fact_id"], str(item["value"])))
            return f

        for name in ("context", "deadlines"):
            for item in sections.get(name, []):
                facts.append(fact(item))
        forbidden = {str(v) for v in row.get("forbidden") or []}
        gmail_off = row["variant"] == "gmail_disconnected"
        stale_of = [i["fact_id"] for n in ("context", "deadlines") for i in sections.get(n, [])]
        stale_of += [c["fact_id"] for c in sections.get("changes", [])]
        for fact_id in dict.fromkeys(stale_of):
            meta = self.ledger.facts.get(fact_id, {})
            for s in self.ledger.statements.get(fact_id, []):
                display = str(s.get("display"))
                if display not in forbidden or (fact_id, display) in seen_values:
                    continue
                sources = [
                    src
                    for src in s.get("stated_in", [])
                    if src in self.learned
                    and self.learned[src] <= as_of
                    and not (gmail_off and src.startswith("gmail:"))
                ]
                if not sources:
                    continue  # the app can't read it before the brief
                facts.append(
                    fact(
                        {
                            "fact_id": fact_id,
                            "subject": meta.get("subject"),
                            "predicate": meta.get("predicate"),
                            "qualifier": meta.get("qualifier"),
                            "value": display,
                            "authority": s.get("authority"),
                            "evidence": [{"source": sources[0], "quote": display}],
                        },
                        current=False,
                    )
                )
        changes: list[PackChange] = []
        for c in sections.get("changes", []):
            before_ev, after_ev = c["before"]["evidence"], c["after"]["evidence"]
            ev = evidence(before_ev + after_ev)
            after_sources = [str(r["source"]) for r in after_ev if r.get("source")]
            changed_at = max(
                (self.learned[s] for s in after_sources if s in self.learned), default=as_of
            )
            meta = self.ledger.facts.get(c["fact_id"], {})
            changes.append(
                PackChange(
                    ev.ref,
                    self.subject(meta.get("subject")),
                    str(c.get("qualifier") or meta.get("predicate") or "fact"),
                    str(c["before"]["value"]),
                    str(c["after"]["value"]),
                    _id(self.world.world_id, instance, c["fact_id"], "before"),
                    _id(self.world.world_id, instance, c["fact_id"], "after"),
                    changed_at,
                    ev,
                    c["fact_id"],
                )
            )
            by_ref[ev.ref] = {
                "kind": "change",
                "fact_id": c["fact_id"],
                "before": str(c["before"]["value"]),
                "after": str(c["after"]["value"]),
                "sources": [s.strip() for s in ev.source.split(",")],
            }
        commitments: list[PackCommitment] = []
        for k in sections.get("commitments", []):
            ev = evidence(k.get("evidence", []))
            owner_id = k.get("owner")
            owner = by_person.get(str(owner_id)) if owner_id else None
            if owner is None and owner_id and owner_id in self.people:
                p = self.people[owner_id]
                owner = PackPerson(
                    f"P{len(people) + 1}",
                    _id(self.world.world_id, "person", str(owner_id)),
                    str(p["name"]),
                    p.get("email"),
                )
                people.append(owner)
                by_person[str(owner_id)] = owner
            commitments.append(
                PackCommitment(
                    ev.ref,
                    str(k["action"]),
                    owner,
                    bool(k.get("owner_uncertain")),
                    _iso(k.get("due")),
                    ev,
                    _id(self.world.world_id, "commitment", str(k["commitment_id"])),
                    str(k["commitment_id"]),
                )
            )
            by_ref[ev.ref] = {
                "kind": "commitment",
                "commitment_id": k["commitment_id"],
                "owner": owner_id,
                "owner_uncertain": bool(k.get("owner_uncertain")),
                "action": k["action"],
                "due": k.get("due"),
                "sources": [s.strip() for s in ev.source.split(",")],
            }
        conflicts: list[PackConflict] = []
        for c in sections.get("conflicts", []):
            meta = self.ledger.facts.get(c["fact_id"], {})
            values = []
            chosen = None
            for v in c["values"]:
                value = fact(
                    {
                        "fact_id": c["fact_id"],
                        "subject": meta.get("subject"),
                        "predicate": meta.get("predicate"),
                        "qualifier": meta.get("qualifier"),
                        "value": v["value"],
                        "authority": v.get("authority"),
                        "evidence": v.get("evidence", []),
                    },
                    current=c.get("selected") is not None and str(v["value"]) == str(c["selected"]),
                )
                by_ref[value.ref] |= {"kind": "conflict_value", "conflict": c["fact_id"]}
                values.append(value)
                if c.get("selected") is not None and str(v["value"]) == str(c["selected"]):
                    chosen = value.ref
            label = f"{self.subject(meta.get('subject'))} / {meta.get('qualifier') or c['fact_id']}"
            conflicts.append(
                PackConflict(label, tuple(values), chosen, c.get("reason"), c["fact_id"])
            )
        missing = [
            PackMissing(
                PROVIDERS.get(str(m["provider"]), "upload"),
                str(m["reason"]),
                EFFECTS.get(str(m["provider"]), "that source is not considered"),
            )
            for m in row.get("missing_access") or []
        ]
        project = self.subject(row.get("project")) if row.get("project") else None
        pack = BriefPack(
            title=str(row["title"]),
            start=at(row["start"]),
            timezone=str(self.world.spec["timezone"]),
            as_of=as_of,
            user_name=self.self_name,
            project=project,
            meeting=meeting,
            people=people,
            facts=facts,
            changes=changes,
            commitments=commitments,
            conflicts=conflicts,
            missing=missing,
        )
        return Built(pack, by_ref)


def read_back(draft: MeetingBriefDraft, built: Built, row: dict[str, Any]) -> dict[str, Any]:
    """The draft as E21's brief shape (``scorers.brief``)."""
    by_id: dict[uuid.UUID, str] = {}
    for ref, ev in built.pack.evidence().items():
        for evidence_id in ev.evidence_ids:
            by_id.setdefault(evidence_id, ref)

    def refs(ids: Sequence[uuid.UUID]) -> list[str]:
        return list(dict.fromkeys(by_id[i] for i in ids if i in by_id))

    def sources(ids: Sequence[uuid.UUID]) -> list[str]:
        found: list[str] = []
        for ref in refs(ids):
            found += [s for s in built.by_ref[ref]["sources"] if s not in found]
        return found

    items: list[dict[str, Any]] = []
    for d in draft.deadlines:
        for ref in refs(d.evidence_ids):
            info = built.by_ref[ref]
            if info["kind"] == "fact":
                items.append(
                    {
                        "section": "deadlines",
                        "fact_id": info["fact_id"],
                        "value": info["value"],
                        "citations": sources(d.evidence_ids),
                    }
                )
    free = texts(draft)
    conflicts: dict[str, dict[str, Any]] = {}
    pack_conflicts = {c.fact_id: c for c in built.pack.conflicts}
    for _, text, ids in free:
        for ref in refs(ids):
            info = built.by_ref[ref]
            if info["kind"] in ("fact", "conflict_value") and contains(text, info["value"]):
                items.append(
                    {
                        "section": "context",
                        "fact_id": info["fact_id"],
                        "value": info["value"],
                        "citations": sources(ids),
                    }
                )
    for q in draft.questions:
        for ref in refs(q.evidence_ids):
            info = built.by_ref[ref]
            if info["kind"] != "conflict_value":
                continue
            entry = conflicts.setdefault(
                info["conflict"],
                {"fact_id": info["conflict"], "selected": None, "disclosed": [], "citations": []},
            )
            entry["disclosed"].append(info["value"])
            entry["citations"] += [
                s for s in sources(q.evidence_ids) if s not in entry["citations"]
            ]
    for fact_id, conflict in pack_conflicts.items():
        chosen = next((v for v in conflict.values if v.ref == conflict.chosen), None)
        if chosen is None or fact_id is None:
            continue
        # The chosen value is used when the brief states it for that fact, under any ref.
        stated = any(i["fact_id"] == fact_id and i["value"] == chosen.value for i in items) or any(
            contains(text, chosen.value) and chosen.ref in refs(ids) for _, text, ids in free
        )
        if stated:
            entry = conflicts.setdefault(
                fact_id, {"fact_id": fact_id, "disclosed": [], "citations": []}
            )
            entry["selected"] = chosen.value
            entry["citations"] += list(built.by_ref[chosen.ref]["sources"])
    changes = []
    for c in draft.changes_since_last:
        for ref in refs(c.evidence_ids):
            info = built.by_ref[ref]
            if info["kind"] == "change":
                changes.append(
                    {
                        "fact_id": info["fact_id"],
                        "before": info["before"],
                        "after": info["after"],
                        "citations": sources(c.evidence_ids),
                    }
                )
    commitments = []
    for k in draft.commitments:
        for ref in refs(k.evidence_ids):
            info = built.by_ref[ref]
            if info["kind"] == "commitment":
                commitments.append(
                    {
                        "commitment_id": info["commitment_id"],
                        "owner": None if k.uncertain else info["owner"],
                        "owner_uncertain": k.uncertain,
                        "action": info["action"],
                        "due": info["due"],
                        "citations": sources(k.evidence_ids),
                    }
                )
    reverse = {v: k for k, v in PROVIDERS.items()}
    return {
        "delivered_at": row["delivery"]["deliver_at"],
        "items": items,
        "changes": changes,
        "commitments": commitments,
        "conflicts": list(conflicts.values()),
        "missing_access": [
            {"provider": reverse.get(m.source_type, m.source_type), "reason": m.reason}
            for m in built.pack.missing
        ],
        "sources": [],
        "text": " ".join(text for _, text, _ in free),
    }


def structured(built: Built) -> MeetingBriefDraft:
    """The no-model reference: every current dated fact, change, commitment and conflict."""
    answer = BriefAnswer(
        deadlines=[f.ref for f in built.pack.facts if f.current and f.due is not None],
        changes=[
            AnswerChange(ref=c.ref, description=f"{c.label}: {c.before} -> {c.after}")
            for c in built.pack.changes
        ],
        commitments=[k.ref for k in built.pack.commitments],
        questions=[
            AnswerQuestion(
                text=f"Which value of {c.label} holds?",
                reason="conflict",
                refs=[v.ref for v in c.values],
            )
            for c in built.pack.conflicts
            if c.chosen is None
        ],
    )
    # composed as in the recorded runs: the reference writes no stale value, so v2 would match
    return to_draft(answer, built.pack, "1").draft


@dataclass
class Timed:
    seconds: float
    error: str | None = None


def _call(
    gateway: LlmGateway, route: str, messages: Any, schema: Any, prompt: tuple[str, str]
) -> tuple[Any, Timed]:
    ctx = CallContext.synthetic(purpose="eval", prompt_id=prompt[0], prompt_version=prompt[1])
    started = time.perf_counter()
    try:
        value = gateway.generate_structured(ctx, route, messages, schema).value
    except GatewayError as exc:
        return None, Timed(round(time.perf_counter() - started, 3), type(exc).__name__)
    return value, Timed(round(time.perf_counter() - started, 3))


@dataclass(frozen=True)
class Versions:
    """The prompt versions a scorecard run uses (``brief`` and ``judge_brief``)."""

    brief: str = "1"
    judge: str = "1"


def run_instance(
    gateway: LlmGateway,
    built: Built,
    row: dict[str, Any],
    *,
    judge: bool = True,
    versions: Versions = Versions(),
) -> dict[str, Any]:
    answer, generation = _call(
        gateway,
        ROUTE,
        build_brief_messages(built.pack, versions.brief),
        BriefAnswer,
        (BRIEF_PROMPT_ID, versions.brief),
    )
    out: dict[str, Any] = {
        "instance": e21.instance(row),
        "variant": row["variant"],
        "complexity": row["complexity"],
        "generation_s": generation.seconds,
        "error": generation.error,
    }
    if answer is None:
        out |= {"brief": None, "e21": e21.score_one(row, None)}
        return out
    try:
        composed = to_draft(answer, built.pack, versions.brief)
    except ValidationError as exc:  # the contract refused the composed draft
        out |= {"error": f"contract: {exc.error_count()} errors", "brief": None}
        out["e21"] = e21.score_one(row, None)
        return out
    draft = composed.draft
    brief = read_back(draft, built, row)
    out |= {
        "answer": answer.model_dump(mode="json"),
        "dropped": composed.dropped,
        "brief": brief,
        "e21": e21.score_one(row, brief),
    }
    if judge:
        by_id: dict[uuid.UUID, str] = {}
        for ref, ev in built.pack.evidence().items():
            for evidence_id in ev.evidence_ids:
                by_id.setdefault(evidence_id, ref)
        every = [
            JudgeItem(
                f"I{n}", where, text, tuple(dict.fromkeys(by_id[i] for i in ids if i in by_id))
            )
            for n, (where, text, ids) in enumerate(texts(draft), start=1)
        ]
        items = judged_items(every, versions.judge)
        if items:
            verdict, timed = _call(
                gateway,
                JUDGE_ROUTE,
                build_judge_messages(built.pack, items),
                JudgeAnswer,
                (JUDGE_BRIEF_PROMPT_ID, versions.judge),
            )
            judged = verdicts(verdict or JudgeAnswer(), items)
            out |= {"judge_s": timed.seconds, "judge_error": timed.error}
        else:
            judged = {}
        out["judged"] = {
            i.item_id: {
                "where": i.where,
                "text": i.text,
                "verdict": judged.get(i.item_id, "not_judged"),
            }
            for i in every
        }
    return out


def _p(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _judge_summary(
    judged: Sequence[dict[str, Any]], results: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """The judge's verdicts, with the supported rate both ways: over every item (an item not
    judged counts as not supported, as judge_brief v1 counted questions and participant roles)
    and over the items that state something (questions and participant roles left out, as
    judge_brief v2 judges)."""
    supported = [v for v in judged if v["verdict"] == "supported"]
    checked = [v for v in judged if v["verdict"] != "not_judged"]
    asserting = [v for v in judged if not str(v["where"]).startswith(NOT_JUDGED)]
    return {
        "items": len(checked),
        "not_judged": len(judged) - len(checked),
        "supported": len(supported),
        "supported_rate": _rate(len(supported), len(checked)),
        "supported_rate_all_items": _rate(len(supported), len(judged)),
        "supported_rate_assertions": _rate(
            sum(1 for v in asserting if v["verdict"] == "supported"), len(asserting)
        ),
        "errors": sum(1 for r in results if r.get("judge_error")),
    }


def summarise(results: Sequence[dict[str, Any]], rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    briefs = {r["instance"]: r["brief"] for r in results if r.get("brief") is not None}
    scored = e21.score(list(rows), {"briefs": briefs})
    generation = [r["generation_s"] for r in results]
    judge = [r["judge_s"] for r in results if r.get("judge_s") is not None]
    total = [r["generation_s"] + (r.get("judge_s") or 0.0) for r in results]
    judged = [v for r in results for v in (r.get("judged") or {}).values()]
    return {
        "instances": len(results),
        "briefs": len(briefs),
        "failed": [f"{r['instance']}: {r['error']}" for r in results if r.get("error")],
        "e21": scored,
        "dropped_items": sum(len(r.get("dropped") or []) for r in results),
        "judge": _judge_summary(judged, results),
        "latency_s": {
            "generation_p50": _p(generation, 0.5),
            "generation_p95": _p(generation, 0.95),
            "judge_p50": _p(judge, 0.5),
            "judge_p95": _p(judge, 0.95),
            "brief_p50": _p(total, 0.5),
            "brief_p95": _p(total, 0.95),
            "brief_max": max(total) if total else None,
        },
        "by_complexity": {
            c: mean(r["e21"]["contextual_correctness"] for r in results if r["complexity"] == c)
            for c in sorted({r["complexity"] for r in results})
        },
    }


def pool(
    worlds: Sequence[dict[str, Any]], rows_by_world: Mapping[str, Sequence[dict[str, Any]]]
) -> dict[str, Any]:
    """``summarise`` over several worlds. Worlds share scenario IDs (m01, m02...), so each
    instance is keyed by its world first; otherwise one world's briefs replace another's."""
    rows = [
        dict(row, scenario_id=f"{world_id}:{row['scenario_id']}")
        for world_id, world_rows in rows_by_world.items()
        for row in world_rows
    ]
    results = [
        dict(result, instance=f"{rep['world_id']}:{result['instance']}")
        for rep in worlds
        for result in rep["results"]
    ]
    return summarise(results, rows)


def ollama_ps(settings: Settings) -> list[dict[str, Any]]:
    """The models loaded on the Ollama host (``/api/ps``), without the host's address."""
    if not settings.llm_ollama_base_url:
        return []
    headers = {"ngrok-skip-browser-warning": "1"}
    if settings.llm_ollama_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_ollama_api_key.get_secret_value()}"
    try:
        reply = httpx.get(
            settings.llm_ollama_base_url.rstrip("/") + "/api/ps", headers=headers, timeout=30
        )
        reply.raise_for_status()
    except httpx.HTTPError as exc:
        return [{"error": type(exc).__name__}]
    return [
        {
            "model": m.get("name"),
            "digest": str(m.get("digest", ""))[:12],
            "size_gb": round(m.get("size", 0) / 1e9, 2),
            "vram_gb": round(m.get("size_vram", 0) / 1e9, 2),
            "context": m.get("context_length"),
        }
        for m in reply.json().get("models", [])
    ]


def evaluate(
    world_dir: Path,
    gateway: LlmGateway,
    *,
    only: set[str] | None = None,
    judge: bool = True,
    with_structured: bool = False,
    versions: Versions = Versions(),
) -> dict[str, Any]:
    world = Mvp2World.load(world_dir)
    packer = Packer(world)
    rows = [r for r in world.scenarios() if only is None or e21.instance(r) in only]
    results = []
    reference: dict[str, Any] = {}
    for row in rows:
        built = packer.build(row)
        results.append(run_instance(gateway, built, row, judge=judge, versions=versions))
        if with_structured:
            reference[e21.instance(row)] = read_back(structured(built), built, row)
    out: dict[str, Any] = {
        "world_id": world.world_id,
        "summary": summarise(results, rows),
        "results": results,
    }
    if with_structured:
        out["structured"] = e21.score(rows, {"briefs": reference})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-brief-scorecard")
    parser.add_argument("worlds", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--structured", action="store_true", help="add the no-model reference")
    parser.add_argument("--brief-version", choices=BRIEF_PROMPT_VERSIONS, default=None)
    parser.add_argument("--judge-version", choices=JUDGE_BRIEF_PROMPT_VERSIONS, default=None)
    args = parser.parse_args(argv)
    settings = get_settings()
    brief_version = args.brief_version or settings.brief_prompt_version
    if brief_version not in BRIEF_PROMPT_VERSIONS:
        # R8's own prompt ("meeting-brief-v1") answers from R8's slots, not this evidence pack.
        parser.error(
            f"AUTONOETIC_BRIEF_PROMPT_VERSION={brief_version!r} is R8's own prompt; the scorecard"
            f" measures the brief prompts {', '.join(BRIEF_PROMPT_VERSIONS)}: pass --brief-version"
        )
    versions = Versions(brief_version, args.judge_version or settings.brief_judge_prompt_version)
    gateway = build_gateway(settings, clock=SimulatedClock(system_clock.now()))
    before = ollama_ps(settings)
    worlds = []
    for world in args.worlds:
        started = time.perf_counter()
        rep = evaluate(
            world,
            gateway,
            judge=not args.no_judge,
            with_structured=args.structured,
            versions=versions,
        )
        rep["wall_seconds"] = round(time.perf_counter() - started, 1)
        worlds.append(rep)
        s = rep["summary"]
        print(
            f"{rep['world_id']}: correctness {s['e21']['contextual_correctness']},"
            f" traceability {s['e21']['traceability']}, forbidden {s['e21']['forbidden_claims']},"
            f" judge {s['judge']['supported_rate']}, p95 {s['latency_s']['brief_p95']} s,"
            f" failed {len(s['failed'])}, {rep['wall_seconds']} s"
        )
    rows_by_world = {
        rep["world_id"]: Mvp2World.load(w).scenarios()
        for w, rep in zip(args.worlds, worlds, strict=True)
    }
    route = gateway.routes[ROUTE]
    judge_route = gateway.routes[JUDGE_ROUTE]
    out: dict[str, Any] = {
        "prompts": {BRIEF_PROMPT_ID: versions.brief, JUDGE_BRIEF_PROMPT_ID: versions.judge},
        "model": {"adapter": route.adapter, "model": route.model},
        "judge_model": {"adapter": judge_route.adapter, "model": judge_route.model},
        "pooled": pool(worlds, rows_by_world),
        "ollama_ps": {"before": before, "after": ollama_ps(settings)},
        "worlds": worlds,
    }
    if args.structured:
        out["structured"] = {w["world_id"]: w["structured"] for w in worlds}
    p = out["pooled"]
    print(
        f"pooled: correctness {p['e21']['contextual_correctness']}, judge"
        f" {p['judge']['supported_rate']}, brief p95 {p['latency_s']['brief_p95']} s"
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(out, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
