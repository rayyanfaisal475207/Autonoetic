"""Audit a built world's gold against the world's own sources (``audit-gold``).

The specification checks (``check``, ``check-google``) look at the specification. This audit
looks at what the build wrote: every gold item in ``cases/``, ``mvp2/cases.jsonl`` and
``mvp2/gold/`` must agree with the sources it cites. It applies the same rules to every world
and names no document:

- **span:** a quoted span is exactly the text at ``[char_start, char_end)`` of its source;
- **time:** no evidence source appears after the question is asked;
- **answer:** every value in the gold answer (each number, month and weekday) is in the quotes of
  its evidence or in the question, for the answer or one of its accepted variants. An item that
  cites a source without a quote (a calendar event, a header, a correction) is not judged on
  this rule;
- **entity:** a relation's subject, owner and object (when the object is an entity, not text)
  are entities of the persona.

It writes nothing and refuses a locked-test world.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition

_NAMES = {
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday",
}  # fmt: skip


@dataclass
class GoldAudit:
    world_id: str
    items: int = 0
    problems: list[str] = field(default_factory=list)
    unjudged: int = 0


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).split()


def _values(text: str) -> set[str]:
    return {w for w in _words(text) if any(c.isdigit() for c in w) or w in _NAMES}


class _World:
    def __init__(self, root: Path) -> None:
        self.root = root
        timeline = [r for f in sorted((root / "timeline").glob("*.jsonl")) for r in _rows(f)]
        self.step_at = {r["step"]: _time(r["at"]) for r in timeline}
        self.doc_at: dict[tuple[str, int], datetime | None] = {}
        for r in timeline:
            if r.get("doc_id") and r.get("version"):
                self.doc_at.setdefault((r["doc_id"], r["version"]), _time(r["at"]))
        self.messages = {m["message_id"]: m for m in _rows(root / "mvp2" / "messages.jsonl")}
        self.drive = {d["file_id"]: d for d in _rows(root / "mvp2" / "drive_files.jsonl")}
        persona = yaml.safe_load((root / "persona.yaml").read_text(encoding="utf-8")) or {}
        self.entities: set[str] = {persona.get("self_id", "")}
        for value in persona.values():
            for entry in value if isinstance(value, list) else []:
                if isinstance(entry, dict):
                    self.entities.update(
                        str(v) for k, v in entry.items() if k.endswith("_id") or k == "organization"
                    )

    def text(self, ev: dict[str, Any]) -> str | None:
        candidates: list[Path] = []
        if "/" in str(ev.get("text", "")):
            candidates += [self.root / ev["text"], self.root / "mvp2" / ev["text"]]
        if ev.get("kind") == "document" and ev.get("doc_id"):
            name = f"v{ev.get('version', 1)}.txt"
            candidates.append(self.root / "transcripts" / ev["doc_id"] / name)
        if ev.get("kind") == "email" and ev.get("message_id"):
            candidates.append(self.root / "mvp2" / "email_transcripts" / f"{ev['message_id']}.txt")
        for path in candidates:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        return None

    def appears(self, ev: dict[str, Any]) -> datetime | None:
        kind = ev.get("kind")
        if kind == "document":
            return self.doc_at.get((ev.get("doc_id", ""), ev.get("version", 1)))
        if kind == "drive" and (file := self.drive.get(ev.get("file_id", ""))):
            versions = file.get("versions") or []
            index = ev.get("version", 1) - 1
            return _time(versions[index].get("at")) if 0 <= index < len(versions) else None
        if kind == "email" and (message := self.messages.get(ev.get("message_id", ""))):
            return _time(message.get("sent_at"))
        return None


def _check(
    world: _World,
    audit: GoldAudit,
    item: str,
    evidence: list[dict[str, Any]],
    asked: datetime | None,
    answers: list[str],
    question: str = "",
) -> None:
    audit.items += 1
    quotes: list[str] = []
    for ev in evidence:
        quote = ev.get("quote") or ""
        quotes.append(quote)
        if quote and "char_start" in ev:
            text = world.text(ev)
            if text is None:
                audit.problems.append(f"{item}: span: no text for {ev.get('source')}")
            elif text[ev["char_start"] : ev["char_end"]] != quote:
                found = text[ev["char_start"] : ev["char_end"]]
                audit.problems.append(
                    f"{item}: span: {ev.get('source')} [{ev['char_start']}:{ev['char_end']}] "
                    f"is {found!r}, not {quote!r}"
                )
        appears = world.appears(ev)
        if asked and appears and appears > asked:
            audit.problems.append(
                f"{item}: time: {ev.get('source')} appears {appears.isoformat()}, "
                f"after the question at {asked.isoformat()}"
            )
    answers = [a for a in answers if a]
    if not answers or not evidence:
        return
    if not all(quotes):
        audit.unjudged += 1
        return
    quoted = set(_words(" ".join([*quotes, question])))
    if not any(_values(a) <= quoted for a in answers):
        missing = sorted(_values(answers[0]) - quoted)
        audit.problems.append(f"{item}: answer: {', '.join(missing)} in no quote of its evidence")


def audit_gold(world_dir: Path) -> GoldAudit:
    """Audit a built world's gold; nothing is written."""
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    world = _World(world_dir)
    audit = GoldAudit(world_id=world_dir.name)

    def answers(case: dict[str, Any]) -> list[str]:
        gold = case.get("gold_answer")
        return [gold] if isinstance(gold, str) else []

    for case in _rows(world_dir / "cases" / "cases.jsonl"):
        if case.get("expected_behaviour") == "answer":
            variants = [*answers(case), *(case.get("acceptable_variants") or [])]
            asked = world.step_at.get(case.get("time_point"))
            evidence = case.get("gold_evidence") or []
            question = case.get("question", "")
            _check(world, audit, case["case_id"], evidence, asked, variants, question)
    for case in _rows(world_dir / "mvp2" / "cases.jsonl"):
        if case.get("expected_behaviour") == "answer":
            variants = [*answers(case), *(case.get("acceptable_variants") or [])]
            asked = _time(case.get("asked_at"))
            evidence = case.get("gold_evidence") or []
            question = case.get("question", "")
            _check(world, audit, case["case_id"], evidence, asked, variants, question)
    for name in ("forgetting", "longitudinal"):
        for case in _rows(world_dir / "mvp2" / "gold" / f"{name}.jsonl"):
            if case.get("expected_behaviour") == "answer":
                asked = _time(case.get("asked_at") or case.get("at"))
                evidence = case.get("evidence") or []
                question = case.get("question", "")
                _check(world, audit, case["case_id"], evidence, asked, answers(case), question)
    for conflict in _rows(world_dir / "mvp2" / "gold" / "conflicts.jsonl"):
        for value in conflict.get("values") or []:
            item = f"{conflict['conflict_id']} ({value.get('value')})"
            evidence = value.get("evidence") or []
            asked = _time(conflict.get("at"))
            _check(world, audit, item, evidence, asked, [str(value.get("value"))])
    for relation in _rows(world_dir / "mvp2" / "gold" / "relations.jsonl"):
        _check(world, audit, relation["relation_id"], relation.get("evidence") or [], None, [])
        for side in ("subject", "owner", "object"):
            value = relation.get(side)
            if value and " " not in value and value not in world.entities:
                name = relation["relation_id"]
                audit.problems.append(f"{name}: entity: {side} {value!r} is no persona entity")
    return audit
