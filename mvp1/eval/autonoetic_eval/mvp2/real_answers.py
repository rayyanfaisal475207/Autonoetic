"""Answers asked through the chat API during a real-model replay (Z4; :mod:`real_model`).

Three question sets of an MVP 2 world, each asked at its own moment of the replay, under each
condition the run names (one chat session per condition, as MVP 1's harness asks), with the
real answer model:

* the §5.5 **cases** (``mvp2/cases.jsonl``): E06 retrieval (Recall@10, MRR, nDCG@10 against
  the case's gold evidence), behaviour, forbidden claims and E08 grounding, scored as MVP 1's
  harness scores them (:mod:`autonoetic_eval.harness.scoring`), except relevance;
* the **forgetting** set (DS6c, E10) and the **longitudinal** set (DS6d, E09): the answer text
  and whether it abstained, for :mod:`scorers.forgetting` and :mod:`scorers.longitudinal`.

**Relevance (E06).** MVP 1's rule (an item is relevant when its span overlaps a gold span of
the same document and version) is applied to every source kind through world places
(:mod:`places`): a retrieved chunk is placed line by line in the world text of its item, a fact
version through its evidence; it is relevant when a placed span overlaps a gold span of the same
world source. A calendar event is relevant when it is the gold event; a user-corrected fact
when the gold is that correction.

**An email header** (decision D2, 2026-12-25): a header address is gold for identity questions
("What is Ali Khan's email address?"). An email's text holds its From, To and Cc lines in its
header paragraph, so the header is found by a retrieved chunk of that message whose text holds
the address, or by a fact version supported by evidence in that message whose excerpt or value
holds it (a fact learned from the header). Each is placed at ``<message>#header:<address>``.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from autonoetic_contracts.worlds import (
    CalendarEvidence,
    CorrectionEvidence,
    DocumentEvidence,
    DriveEvidence,
    EmailEvidence,
    EmailHeaderEvidence,
    EvalCase,
)
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic_eval.harness.conditions import CaseOutput, Retrieved
from autonoetic_eval.harness.scoring import behaviour_scores, shown_unsupported
from autonoetic_eval.mvp2.places import Place

MIN_LINE = 12  # shorter chunk lines are too common to place
HEADER = "#header:"
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def header_places(source: str | None, text: str) -> list[Place]:
    """The header places of a message's text: one per address it holds (D2)."""
    if not source or not source.startswith("gmail:"):
        return []
    found = {a.lower().rstrip(".") for a in ADDRESS.findall(text)}
    return [Place(f"{source}{HEADER}{a}", 0, 1) for a in sorted(found)]


@dataclass(frozen=True)
class GoldSpan:
    source: str
    start: int
    end: int


def gold_spans(case: EvalCase, world: Any) -> list[GoldSpan | str]:
    """Each gold evidence as a world span, or a key: ``calendar:<event>``, ``correction``."""
    by_message = {mid: str(m["source"]) for mid, m in world.messages.items()}
    out: list[GoldSpan | str] = []
    for g in case.gold_evidence:
        if isinstance(g, DocumentEvidence):
            out.append(GoldSpan(f"{g.doc_id}@{g.version}", g.char_start, g.char_end))
        elif isinstance(g, EmailEvidence):
            out.append(GoldSpan(by_message.get(g.message_id, ""), g.char_start, g.char_end))
        elif isinstance(g, DriveEvidence):
            source = next(
                (
                    str(v["source"])
                    for v in (world.drive_files.get(g.file_id) or {}).get("versions") or []
                    if int(v["version"]) == g.version
                ),
                "",
            )
            out.append(GoldSpan(source, g.char_start, g.char_end))
        elif isinstance(g, CalendarEvidence):
            out.append(f"calendar:{g.event_id}")
        elif isinstance(g, CorrectionEvidence):
            out.append("correction")
        elif isinstance(g, EmailHeaderEvidence):
            source = g.source or by_message.get(g.message_id, "")
            out.append(GoldSpan(f"{source}{HEADER}{g.email.lower()}", 0, 1))
        else:
            out.append("unscored")
    return out


class Placer:
    """Places retrieved items in the world (see the module docstring)."""

    def __init__(self, reader: Any) -> None:
        self.reader = reader
        self._chunks: dict[str, list[Place]] = {}

    def chunk(self, session: Session, chunk_id: str) -> list[Place]:
        if chunk_id not in self._chunks:
            row = session.execute(
                text(
                    "SELECT c.text, c.char_start, v.version_no, i.id, i.provider_item_id,"
                    " s.source_type FROM chunks c"
                    " JOIN document_versions v ON v.id = c.document_version_id"
                    " JOIN source_items i ON i.id = v.source_item_id"
                    " JOIN sources s ON s.id = i.source_id WHERE c.id = :c"
                ),
                {"c": UUID(chunk_id)},
            ).first()
            places: list[Place] = []
            if row is not None:
                kind = {"gmail_mailbox": "gmail", "gdrive_file": "drive"}.get(str(row[5]), "")
                item = self.reader._item(row[3], kind, row[4])
                if item is not None:
                    offset = int(row[1])
                    for line in str(row[0]).splitlines():
                        if len(line.strip()) < MIN_LINE:
                            continue
                        place = self.reader.places.place(item, int(row[2]), line.strip(), offset)
                        if place is not None:
                            places.append(place)
                        offset += len(line) + 1
                    source = self.reader.world_source(session, row[3], int(row[2]))
                    places += header_places(source, str(row[0]))
            self._chunks[chunk_id] = places
        return self._chunks[chunk_id]

    def fact(self, session: Session, version_id: str) -> list[Place]:
        evidence = [
            r[0]
            for r in session.execute(
                text(
                    "SELECT evidence_id FROM fact_version_evidence"
                    " WHERE fact_version_id = :v AND role = 'supports'"
                ),
                {"v": UUID(version_id)},
            ).all()
        ]
        places = [p for p in self.reader.evidence_places(session, evidence).values() if p]
        for item_id, version_no, excerpt, value in session.execute(
            text(
                "SELECT e.source_item_id, d.version_no,"
                " substr(c.text, e.span_start + 1, e.span_end - e.span_start),"
                " coalesce(fv.value_display, '') || ' ' || coalesce(fv.value::text, '')"
                " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN chunks c ON c.id = e.chunk_id"
                " JOIN document_versions d ON d.id = e.document_version_id"
                " JOIN fact_versions fv ON fv.id = fe.fact_version_id"
                " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
            ),
            {"v": UUID(version_id)},
        ).all():
            source = self.reader.world_source(session, item_id, int(version_no))
            places += header_places(source, f"{excerpt} {value}")
        return places

    def places(self, session: Session, item: Retrieved) -> list[Place]:
        if item.kind == "chunk":
            return self.chunk(session, item.id)
        if item.kind == "fact_version":
            return self.fact(session, item.id)
        return []


def _overlaps(place: Place, gold: GoldSpan) -> bool:
    return place.source == gold.source and place.start < gold.end and gold.start < place.end


def relevant(item: Retrieved, places: Sequence[Place], gold: GoldSpan | str) -> bool:
    if isinstance(gold, GoldSpan):
        return any(_overlaps(p, gold) for p in places)
    if gold.startswith("calendar:"):
        return item.ref.get("type") == "event" and f"calendar:{item.ref.get('event_id')}" == gold
    if gold == "correction":
        return item.ref.get("type") == "fact" and bool(item.ref.get("user_correction"))
    return False


def score_case(
    case: EvalCase, out: CaseOutput, golds: list[GoldSpan | str], placed: list[list[Place]]
) -> dict[str, Any]:
    """E06 (with world relevance), behaviour and E08 of one answered case."""
    ranked = list(zip(out.retrieved, placed, strict=True))
    top = ranked[:10]
    hits = [[j for j, g in enumerate(golds) if relevant(r, p, g)] for r, p in top]
    e06 = None
    if golds:
        covered = len({j for h in hits for j in h})
        first = next((i for i, h in enumerate(hits) if h), None)
        seen: set[int] = set()
        dcg = 0.0
        for i, h in enumerate(hits):
            new = set(h) - seen
            if new:
                seen |= new
                dcg += 1 / math.log2(i + 2)
        ideal = sum(1 / math.log2(i + 2) for i in range(min(len(golds), 10)))
        e06 = {
            "recall_at_10": covered / len(golds),
            "mrr": 1 / (first + 1) if first is not None else 0.0,
            "ndcg_at_10": dcg / ideal if ideal else 0.0,
        }
    answered = out.status == "answered"
    by_key = {r.key: (r, p) for r, p in ranked}
    cited = [by_key[k] for k in out.citations if k in by_key]
    accurate = [c for c in cited if any(relevant(c[0], c[1], g) for g in golds)]
    shown = out.final_claims if answered else 0
    return {
        "e06": e06,
        "e06_gold_hits": hits,
        "behaviour": behaviour_scores(case, out),
        "e08": {
            "answered": answered,
            "grounding": out.grounding,
            "claims_first": out.first_claims if answered or out.reason_code == "unsupported" else 0,
            "claims_supported": out.final_claims,
            "claims_shown": shown,
            "claims_shown_unsupported": shown_unsupported(case, out, shown),
            "citations": len(cited) if golds else 0,
            "citations_accurate": len(accurate),
        },
        "e13_violations": sum(1 for r in out.retrieved if not r.visible),
        "error": out.error,
    }
