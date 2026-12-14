"""DS2 gold coverage check: statements of a supported kind that have no extraction gold span.

The generator emits gold spans only where a template places a value (``build_gold``). A
sentence written as plain text, such as "Final examination: 45%", states a fact the extraction
model is right to find, but without a span it scores as a false positive. This check finds such
sentences with fixed patterns and no model at all:

* ``percent`` and ``amount``: percentages, money, and numbers with a unit or a count;
* ``email``: email addresses;
* ``place``: rooms, halls, labs, offices, libraries and other venues;
* ``datetime``: dates, clock times, weekdays and relative dates (also Roman Urdu);
* ``role``: a person named with a role cue (supervisor, led by, approver, sponsor, contact,
  reviewed by, owner, instructor, members…) and no claim span in the sentence;
* ``commitment``: "X will …", Roman Urdu future forms, and to-do items, with no commitment span.

A value match is covered when a gold span overlaps it; a ``role`` or ``commitment`` flag needs a
claim or commitment span in the same sentence. Flags a person reviewed and judged not to be a
fact are listed in ``spec/coverage.yaml`` with the reason, and the check reports only the rest:

    python -m autonoetic_worldgen coverage datasets/worlds/dev-01

The rule the gold follows: every statement of a supported kind (``PREDICATE_GUIDE`` in the
extraction prompt; entity, claim, date and commitment spans) is gold, whether or not the world's
cases use it. The locked test partition is refused before anything is read.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from autonoetic_contracts.worlds import ExtractionGoldSpan
from pydantic import BaseModel, ConfigDict, Field

from autonoetic_worldgen.checks import DATE_LIKE, WEEKDAYS, Transcripts
from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition
from autonoetic_worldgen.spec import WorldSpecBundle
from autonoetic_worldgen.text import RenderedBlock, Transcript

ROMAN_URDU_DAYS = "Peer|Somvaar|Mangal|Budh|Jumeraat|Jumma|Hafta|Itwaar|kal|parson|baje|subah|shaam"
NUMBER_WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty"
UNITS = (
    r"pages?|words?|days?|nights?|weeks?|months?|hours?|minutes?|members?|people|clinics?|sites?|"
    r"seats?|credits?|marks?|points?|teams?|users?|defects?|sessions?|chapters?|papers?|"
    r"students?|GB|MB|TB|k|K"
)

PATTERNS: dict[str, re.Pattern[str]] = {
    "percent": re.compile(r"\b\d+(?:\.\d+)?\s?%"),
    "amount": re.compile(
        rf"[£$€]\s?\d[\d,.]*\w*|\b(?:Rs\.?|PKR|GBP|USD)\s?\d[\d,.]*|"
        rf"\b(?:\d+|{NUMBER_WORDS})(?:-|\s+)(?:{UNITS})\b|\b(?:of|top|first|last)\s+(?:{NUMBER_WORDS})\b",
        re.IGNORECASE,
    ),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    "place": re.compile(
        r"\b(?:(?:seminar|meeting|lecture|exam(?:ination)?|class)\s+)?"
        r"(?:room|hall|lab|laboratory|office|auditorium|library|building|block|floor|campus|"
        r"venue|theatre|hotel)\b(?:\s+[A-Z0-9][\w.]*)?",
        re.IGNORECASE,
    ),
    "datetime": re.compile(
        rf"{DATE_LIKE.pattern}|\b(?:{'|'.join(WEEKDAYS)})s?\b|\b\d{{1,2}}\s?(?:am|pm)\b|"
        rf"\b(?:today|tomorrow|tonight|yesterday|next\s+(?:week|month|meeting)|this\s+week|"
        rf"end\s+of\s+(?:the\s+)?(?:week|month|term|semester)|weekly|daily|monthly|"
        rf"(?:{NUMBER_WORDS}|\d+)\s+(?:days?|weeks?|months?)\s+(?:before|after|from))\b|"
        rf"\b(?:{ROMAN_URDU_DAYS})\b",
        re.IGNORECASE,
    ),
}

ROLE_CUES = re.compile(
    r"\b(?:supervis\w*|co-supervisor|led\s+by|leads?|lead:|approv\w*|sponsor\w*|contact\w*|"
    r"review\w*|owner\w*|owned\s+by|instructor|teaching\s+assistants?|examiner|chair\w*|"
    r"organi[sz]\w*|prepared\s+by|issued\s+by|attendees|present:|members?|manager|"
    r"assigned\s+to|responsible|reports?\s+to|submit\w*\s.*\bto\b|go(?:es)?\s+to|ask|"
    r"student:|authors?:|maintainer:|signed:|hosted\s+by|moderation\s+by|president|"
    r"pairing|with)\b",
    re.IGNORECASE,
)
STATUS_CUES = re.compile(
    r"\b(?:status|signed\s+off|in\s+progress|complete[d]?|done|drafted|accepted|rejected|"
    r"waiting|started|blocked|blockers?|on\s+track|at\s+risk|delayed|finished|pending|"
    r"tested|agreed)\b",
    re.IGNORECASE,
)
STATUS_PREDICATES = {"project_status", "milestone_status"}
VALUE_COLUMNS = re.compile(
    r"^(?:time|when|date|due|room|where|place|location|venue|owner|lead|instructor)$",
    re.IGNORECASE,
)
COMMITMENT_CUES = re.compile(
    r"\b(?:will|shall|agreed\s+to|promised?\s+to|is\s+going\s+to|plans?\s+to|next\s+step|"
    r"\w+(?:egi|ega|enge|ogi|oga|dega|degi))\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bProf\.)(?<=[.!?])\s+")
PERSONAL_KINDS = {"personal_note"}


class NotAFact(BaseModel):
    """A reviewed flag judged not to state a fact of a supported kind."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc: str
    rule: str
    match: str
    context: str | None = None  # a substring of the sentence, when the match repeats
    reason: str = Field(min_length=10)


class CoverageReview(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    not_facts: list[NotAFact] = Field(default_factory=list)


@dataclass(frozen=True)
class Flag:
    doc_id: str
    version: int
    rule: str
    match: str
    start: int
    end: int
    sentence: str

    def describe(self) -> str:
        return f"{self.doc_id}@{self.version} [{self.rule}] {self.match!r} in: {self.sentence}"


def load_review(spec_dir: Path) -> CoverageReview:
    path = spec_dir / "coverage.yaml"
    if not path.exists():
        return CoverageReview()
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return CoverageReview.model_validate(data)


def _sentences(text: str) -> list[tuple[int, int]]:
    """Character ranges of the sentences in a transcript (blocks, then sentence ends)."""
    out: list[tuple[int, int]] = []
    position = 0
    for block in text.split("\n\n"):
        start = position
        for piece in _SENTENCE.split(block):
            index = text.index(piece, start) if piece else start
            if piece.strip():
                out.append((index, index + len(piece)))
            start = index + len(piece)
        position += len(block) + 2
    return out


def _overlaps(span: ExtractionGoldSpan, start: int, end: int) -> bool:
    return span.char_start < end and start < span.char_end


def _blocks(transcript: Transcript) -> list[tuple[int, RenderedBlock]]:
    """Each rendered block with its start offset in the transcript."""
    out: list[tuple[int, RenderedBlock]] = []
    offset = 0
    for block in transcript.blocks:
        out.append((offset, block))
        offset += len(block.text) + 2
    return out


def _structure_flags(transcript: Transcript, spans: list[ExtractionGoldSpan]) -> list[Flag]:
    """Table cells under a value column, and list items beside spanned siblings."""
    flags: list[Flag] = []
    blocks = _blocks(transcript)
    where = (transcript.doc_id, transcript.version)
    header: tuple[str, ...] | None = None
    for offset, block in blocks:
        if block.kind != "row" or block.cells is None:
            header = None
            continue
        if header is None:
            header = block.cells
            continue
        cell_start = offset
        for column, cell in enumerate(block.cells):
            label = header[column] if column < len(header) else ""
            cell_end = cell_start + len(cell)
            if VALUE_COLUMNS.match(label.strip()) and not any(
                _overlaps(g, cell_start, cell_end) and g.kind.value != "entity" for g in spans
            ):
                flags.append(Flag(*where, "table", cell, cell_start, cell_end, block.text))
            cell_start = cell_end + 3
    runs: list[list[tuple[int, RenderedBlock]]] = []
    previous: RenderedBlock | None = None
    for offset, block in blocks:
        if block.kind == "li":
            if runs and previous is not None and previous.kind == "li":
                runs[-1].append((offset, block))
            else:
                runs.append([(offset, block)])
        previous = block
    for run in runs:
        valued = [
            any(
                _overlaps(g, o, o + len(b.text)) and g.kind.value in ("claim", "date")
                for g in spans
            )
            for o, b in run
        ]
        if not any(valued):
            continue
        for (offset, block), has_value in zip(run, valued, strict=True):
            end = offset + len(block.text)
            if not has_value and not any(_overlaps(g, offset, end) for g in spans):
                flags.append(Flag(*where, "list", block.text, offset, end, block.text))
    return flags


def coverage_flags(
    bundle: WorldSpecBundle, transcripts: Transcripts, gold: list[ExtractionGoldSpan]
) -> list[Flag]:
    """Every statement that looks like a supported fact but has no gold span."""
    names = sorted({p.name for p in bundle.persona.people}, key=len, reverse=True)
    ids_by_name = {n: {p.person_id for p in bundle.persona.people if p.name == n} for n in names}
    kinds = {d.doc_id: d.kind for d in bundle.documents}
    flags: list[Flag] = []
    for (doc_id, version), transcript in sorted(transcripts.items()):
        text = transcript.text
        spans = [g for g in gold if g.doc_id == doc_id and g.version == version]
        flags += _structure_flags(transcript, spans)
        personal = kinds.get(doc_id) in PERSONAL_KINDS
        for s_start, s_end in _sentences(text):
            sentence = text[s_start:s_end]
            inside = [g for g in spans if _overlaps(g, s_start, s_end)]
            for rule, pattern in PATTERNS.items():
                for match in pattern.finditer(sentence):
                    start, end = s_start + match.start(), s_start + match.end()
                    if not any(_overlaps(g, start, end) for g in inside):
                        flags.append(
                            Flag(doc_id, version, rule, match.group(0), start, end, sentence)
                        )
            claims = [
                g
                for g in inside
                if g.kind.value in ("claim", "date", "commitment")
                and (g.predicate is None or g.predicate.value != "email_of")
            ]
            people = [n for n in names if n in sentence]
            cue = ROLE_CUES.search(sentence)
            if cue and people:
                covered = {
                    n
                    for n in people
                    for g in claims
                    if n in g.quote or g.entity_ref in ids_by_name[n]
                }
                for name in people:
                    if name not in covered and not any(
                        name in other and name != other for other in people
                    ):
                        start = s_start + sentence.index(name)
                        flags.append(
                            Flag(doc_id, version, "role", name, start, start + len(name), sentence)
                        )
            cue = STATUS_CUES.search(sentence)
            if cue and not any(
                g.predicate is not None and g.predicate.value in STATUS_PREDICATES for g in inside
            ):
                start, found = s_start + cue.start(), cue.group(0)
                flags.append(
                    Flag(doc_id, version, "status", found, start, start + len(found), sentence)
                )
            commitments = [g for g in inside if g.kind.value == "commitment"]
            cue = COMMITMENT_CUES.search(sentence)
            # In the user's own notes an action without a stated fact is a to-do item.
            todo = personal and s_start > 0 and not any(g.kind.value != "entity" for g in inside)
            if (cue or todo) and not commitments:
                found = cue.group(0) if cue else sentence
                start = s_start + (cue.start() if cue else 0)
                flags.append(
                    Flag(doc_id, version, "commitment", found, start, start + len(found), sentence)
                )
    return flags


def _reviewed(flag: Flag, review: CoverageReview) -> NotAFact | None:
    for entry in review.not_facts:
        if (
            entry.doc == flag.doc_id
            and entry.rule == flag.rule
            and entry.match == flag.match
            and (entry.context is None or entry.context in flag.sentence)
        ):
            return entry
    return None


@dataclass(frozen=True)
class CoverageReport:
    world_id: str
    open: list[Flag]  # flags nobody has reviewed: a missing gold span or a missing review
    rejected: list[tuple[Flag, NotAFact]]  # reviewed and judged not to be facts
    unused: list[NotAFact]  # review entries that match no flag any more


def check_coverage(world_dir: Path) -> CoverageReport:
    """Run the coverage check on a world's specification (nothing is written)."""
    from autonoetic_worldgen.build import render_all  # noqa: PLC0415 - avoid an import cycle
    from autonoetic_worldgen.derive import build_gold  # noqa: PLC0415
    from autonoetic_worldgen.spec import custodian_active, load_spec  # noqa: PLC0415

    partition = world_partition(world_dir)
    custodian = custodian_active() and partition == "locked_test"  # custodian-build only
    if partition not in ALLOWED_PARTITIONS and not custodian:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")

    bundle = load_spec(world_dir / "spec")
    transcripts, problems = render_all(bundle)
    if problems:
        raise ValueError("; ".join(problems))
    review = load_review(world_dir / "spec")
    flags = coverage_flags(bundle, transcripts, build_gold(bundle, transcripts))
    open_flags: list[Flag] = []
    rejected: list[tuple[Flag, NotAFact]] = []
    used: set[NotAFact] = set()
    for flag in flags:
        entry = _reviewed(flag, review)
        if entry is None:
            open_flags.append(flag)
        else:
            rejected.append((flag, entry))
            used.add(entry)
    unused = [e for e in review.not_facts if e not in used]
    return CoverageReport(bundle.world.world_id, open_flags, rejected, unused)
