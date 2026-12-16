"""Stored evidence → world places, for the real-model runs (Z4).

R10's adapters place a citation by its source item and version (:mod:`adapters.refs`). With
real extraction an adapter also has to say *what* a stored claim or commitment is in the
world's terms: which world fact or commitment its evidence is the evidence of. The world
records where each one is stated, as character spans in the text the app reads:

* documents: ``gold/extraction.jsonl`` (claims and dates with their ``fact_id``) on
  ``transcripts/<doc>/v<n>.txt``;
* email: ``mvp2/extraction.jsonl`` (claims and dates) and ``mvp2/evidence.jsonl`` (facts) on
  ``mvp2/email_transcripts/<message>.txt``;
* Drive: ``mvp2/evidence.jsonl`` on ``drive/transcripts/<file>/v<n>.txt``;
* commitments: the evidence of the relation gold's ``commitment`` rows.

A stored evidence row is placed by its excerpt (the chunk's text at the evidence span): the
excerpt is looked up in the world text of its item, in the version the product stored first,
else in any version that holds it (whitespace may differ). That gives a world span. A world
fact is the evidence's fact when at least half of the fact's span lies inside it; a world
commitment when the two spans overlap with IoU ≥ 0.5, the rule ``mvp2_relations`` matches
commitments with. Nothing here reads a gold *answer*: only where the world states things.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property

from autonoetic_eval.mvp2.world import Mvp2World

COMMITMENT_IOU = 0.5
FACT_INSIDE = 0.5


@dataclass(frozen=True)
class Place:
    source: str  # world reference: <doc>@<v>, gmail:<thread>/<m>, drive:<file>@<v>
    start: int
    end: int


def _iou(a: tuple[int, int], b: tuple[int, int]) -> float:
    overlap = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return overlap / union if union else 0.0


def _inside(span: tuple[int, int], place: tuple[int, int]) -> float:
    """How much of ``span`` lies inside ``place`` (0 to 1)."""
    overlap = max(0, min(span[1], place[1]) - max(span[0], place[0]))
    return overlap / (span[1] - span[0]) if span[1] > span[0] else 0.0


def _occurrences(text: str, excerpt: str) -> list[tuple[int, int]]:
    found = []
    start = text.find(excerpt)
    while start >= 0:
        found.append((start, start + len(excerpt)))
        start = text.find(excerpt, start + 1)
    if found:
        return found
    words = excerpt.split()
    if not words:
        return []
    pattern = re.compile(r"\s+".join(re.escape(w) for w in words))
    return [(m.start(), m.end()) for m in pattern.finditer(text)]


class WorldPlaces:
    """Where the world states each fact and commitment, and where stored evidence lies."""

    def __init__(self, world: Mvp2World) -> None:
        self.world = world
        self._texts: dict[str, str] = {}

    # --- the world's texts ------------------------------------------------------------------

    @cached_property
    def _paths(self) -> dict[str, str]:
        """World source reference → the text file the app reads it as."""
        paths: dict[str, str] = {}
        for path in sorted((self.world.path / "transcripts").glob("*/v*.txt")):
            paths[f"{path.parent.name}@{path.stem[1:]}"] = (
                f"transcripts/{path.parent.name}/{path.name}"
            )
        for message_id, message in self.world.messages.items():
            paths[str(message["source"])] = f"mvp2/email_transcripts/{message_id}.txt"
        for file in self.world.drive_files.values():
            for version in file.get("versions") or []:
                if version.get("transcript"):
                    paths[str(version["source"])] = str(version["transcript"])
        return paths

    @cached_property
    def item_sources(self) -> dict[tuple[str, str], list[str]]:
        """(kind, world item) → its world source references, oldest first. Kinds:
        ``document`` (doc_id), ``gmail`` (message ID), ``drive`` (file ID)."""
        out: dict[tuple[str, str], list[str]] = defaultdict(list)
        for ref in self._paths:
            if ref.startswith("gmail:") or ref.startswith("drive:"):
                continue
            doc, _, version = ref.rpartition("@")
            out[("document", doc)].append(ref)
        for message_id, message in self.world.messages.items():
            out[("gmail", message_id)].append(str(message["source"]))
        for file_id, file in self.world.drive_files.items():
            for version in file.get("versions") or []:
                if version.get("transcript"):
                    out[("drive", file_id)].append(str(version["source"]))
        for refs in out.values():
            refs.sort(key=lambda r: int(r.rpartition("@")[2]) if "@" in r else 0)
        return dict(out)

    def text(self, source: str) -> str | None:
        if source not in self._texts:
            relative = self._paths.get(source)
            if relative is None:
                return None
            self._texts[source] = (self.world.path / relative).read_text(encoding="utf-8")
        return self._texts[source]

    # --- where the world states things --------------------------------------------------------

    @cached_property
    def fact_spans(self) -> dict[str, list[tuple[int, int, str]]]:
        """World source → (start, end, fact ID) of every statement of a fact in it."""
        out: dict[str, set[tuple[int, int, str]]] = defaultdict(set)
        for row in self.world.rows("gold/extraction.jsonl"):
            if row.get("kind") in ("claim", "date") and row.get("fact_id"):
                source = f"{row['doc_id']}@{row['version']}"
                out[source].add((int(row["char_start"]), int(row["char_end"]), row["fact_id"]))
        by_message = {mid: str(m["source"]) for mid, m in self.world.messages.items()}
        for row in self.world.rows("mvp2/extraction.jsonl"):
            if row.get("kind") in ("claim", "date") and row.get("fact_id"):
                message = by_message.get(str(row["doc_id"]))
                if message:
                    out[message].add((int(row["char_start"]), int(row["char_end"]), row["fact_id"]))
        for row in self.world.rows("mvp2/evidence.jsonl"):
            if row.get("kind") == "fact" and row.get("ref") and "char_start" in row:
                out[str(row["source"])].add(
                    (int(row["char_start"]), int(row["char_end"]), str(row["ref"]))
                )
        return {k: sorted(v) for k, v in out.items()}

    @cached_property
    def commitment_spans(self) -> dict[str, list[tuple[int, int, str]]]:
        """World source → (start, end, relation ID) of every gold commitment's evidence."""
        out: dict[str, set[tuple[int, int, str]]] = defaultdict(set)
        for row in self.world.gold("relations"):
            if row["predicate"] != "commitment":
                continue
            for evidence in row["evidence"]:
                if "char_start" in evidence and evidence.get("source"):
                    out[str(evidence["source"])].add(
                        (int(evidence["char_start"]), int(evidence["char_end"]), row["relation_id"])
                    )
        return {k: sorted(v) for k, v in out.items()}

    # --- placing stored evidence --------------------------------------------------------------

    def place(
        self, item: tuple[str, str], version_no: int | None, excerpt: str, doc_start: int = 0
    ) -> Place | None:
        """The world span of a stored excerpt of ``item`` (see the module docstring)."""
        sources = self.item_sources.get(item, [])
        if not sources or not excerpt.strip():
            return None
        preferred = [s for s in sources if s.endswith(f"@{version_no}")] if version_no else []
        ordered = preferred + [s for s in reversed(sources) if s not in preferred]
        for source in ordered:
            body = self.text(source)
            if body is None:
                continue
            found = _occurrences(body, excerpt)
            if found:
                start, end = min(found, key=lambda span: abs(span[0] - doc_start))
                return Place(source, start, end)
        return None

    def facts_at(self, place: Place) -> set[str]:
        return {
            fact
            for start, end, fact in self.fact_spans.get(place.source, [])
            if _inside((start, end), (place.start, place.end)) >= FACT_INSIDE
        }

    def commitments_at(self, place: Place) -> set[str]:
        return {
            relation
            for start, end, relation in self.commitment_spans.get(place.source, [])
            if _iou((start, end), (place.start, place.end)) >= COMMITMENT_IOU
        }
