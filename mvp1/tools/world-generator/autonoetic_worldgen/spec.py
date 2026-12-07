"""World specification: the hand-written input the generator turns into a world package.

A world's ``spec/`` folder holds:

* ``world.yaml`` — :class:`WorldSpec` (contracts);
* ``persona.yaml`` — :class:`Persona` (contracts);
* ``ledger.yaml`` — facts (:class:`LedgerFact`) and commitments: the hidden ground truth;
* ``documents.yaml`` — documents, their versions and block templates;
* ``calendar.yaml`` — Google Calendar v3 calendars, events and timeline changes;
* ``timeline.yaml`` — the upload, replace, correct, delete and calendar steps;
* ``cases.yaml`` — evaluation case templates (gold answers are derived from the ledger).

Templates use placeholders, so every value the documents state comes from the ledger and its
exact position is known: ``{{fact_id}}`` (the value this document version states),
``{{@person_or_project_id}}`` (a name or course code), ``{{@project_id:title}}``,
``{{email:person_id}}`` and ``{{commit:commitment_id}}``. ``{{@person_id:mention}}`` writes a
name that only refers (an attendance list, "Ask X for …") and is not gold. A person marked
``role_mailbox`` (an office) is an ``organization`` entity.
"""

from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from autonoetic_contracts.enums import SourceAuthority
from autonoetic_contracts.worlds import (
    CaseCategory,
    LedgerFact,
    Persona,
    Slug,
    TimelineStep,
    WorldSpec,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Block(_Spec):
    """One document block. Exactly one of h / p / li / row is set."""

    h: str | None = None  # heading
    p: str | None = None  # paragraph
    li: str | None = None  # list item (rendered with a leading "- ")
    row: list[str] | None = None  # table row (cells joined by " | ")
    versions: list[int] | None = None  # versions that contain this block (default: all)

    @model_validator(mode="after")
    def _one_kind(self) -> "Block":
        if sum(x is not None for x in (self.h, self.p, self.li, self.row)) != 1:
            raise ValueError("a block has exactly one of h, p, li or row")
        return self


class DocumentVersion(_Spec):
    version: Annotated[int, Field(ge=1)]
    file_name: Annotated[str, Field(min_length=1, max_length=120)]
    changes: list[Slug] = Field(default_factory=list)  # facts whose value changes here
    text_changes: bool = False  # blocks added or removed on purpose (e.g. scope change)


class DocumentSpec(_Spec):
    doc_id: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    kind: Annotated[str, Field(min_length=1, max_length=60)]
    format: Literal["pdf", "docx", "txt"]
    authority: SourceAuthority
    language: Literal["en", "ur-Latn"] = "en"
    injection: bool = False  # contains a planted hidden instruction (injection test)
    versions: Annotated[list[DocumentVersion], Field(min_length=1)]
    blocks: Annotated[list[Block], Field(min_length=1)]

    @model_validator(mode="after")
    def _versions_consecutive(self) -> "DocumentSpec":
        numbers = [v.version for v in self.versions]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"{self.doc_id}: versions must be 1, 2, 3 …")
        return self


class Commitment(_Spec):
    commitment_id: Slug
    description: Annotated[str, Field(min_length=1, max_length=300)]  # exact text in the document
    owner: Slug | None = None
    counterparty: Slug | None = None
    due: Annotated[str, Field(max_length=40)] | None = None  # ISO date of the due date, if any
    stated_in: Annotated[list[str], Field(min_length=1)]
    owner_uncertain: bool = False


class Ledger(_Spec):
    facts: list[LedgerFact]
    commitments: list[Commitment] = Field(default_factory=list)


class Calendar(_Spec):
    id: Annotated[str, Field(min_length=1, max_length=200)]
    summary: str
    timeZone: str  # noqa: N815 - Google field name
    accessRole: str  # noqa: N815
    primary: bool = False
    selected_in_world: bool = True  # whether the persona selects it in the app


class CalendarChange(_Spec):
    change_id: Slug
    calendar_id: str
    event: dict[str, Any]  # a partial Google event resource; must carry "id"


class CalendarSpec(_Spec):
    calendars: Annotated[list[Calendar], Field(min_length=1)]
    events: dict[str, list[dict[str, Any]]]
    changes: list[CalendarChange] = Field(default_factory=list)


class CaseSpec(_Spec):
    id: Annotated[str, Field(pattern=r"^c\d{3}$")]
    at_step: Annotated[int, Field(ge=1)]
    category: CaseCategory
    difficulty: Literal["easy", "medium", "hard"]
    severity: Literal["low", "medium", "high", "critical"]
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    expect: Literal["answer", "abstain", "clarify", "refuse"] = "answer"
    language: Literal["en", "ur-Latn"] = "en"
    facts: list[Slug] = Field(default_factory=list)  # gold from the ledger at at_step
    historical: bool = False  # answer with the value that was superseded
    answer: Annotated[str, Field(max_length=1000)] | None = None  # explicit gold answer
    calendar: list[dict[str, str]] = Field(default_factory=list)  # [{calendar_id, event_id}]
    variants: list[str] = Field(default_factory=list)
    forbidden: list[str] = Field(default_factory=list)
    preconditions: str | None = None
    notes: str | None = None


class Timeline(_Spec):
    steps: Annotated[list[TimelineStep], Field(min_length=1)]


class WorldSpecBundle(_Spec):
    world: WorldSpec
    persona: Persona
    ledger: Ledger
    documents: list[DocumentSpec]
    calendar: CalendarSpec
    timeline: Timeline
    cases: list[CaseSpec]

    def document(self, doc_id: str) -> DocumentSpec:
        for doc in self.documents:
            if doc.doc_id == doc_id:
                return doc
        raise KeyError(doc_id)

    def fact(self, fact_id: str) -> LedgerFact:
        for fact in self.ledger.facts:
            if fact.fact_id == fact_id:
                return fact
        raise KeyError(fact_id)


def _yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_spec(spec_dir: Path) -> WorldSpecBundle:
    """Read and validate every specification file of one world."""
    return WorldSpecBundle(
        world=WorldSpec.model_validate(_yaml(spec_dir / "world.yaml")),
        persona=Persona.model_validate(_yaml(spec_dir / "persona.yaml")),
        ledger=Ledger.model_validate(_yaml(spec_dir / "ledger.yaml")),
        documents=[
            DocumentSpec.model_validate(d) for d in _yaml(spec_dir / "documents.yaml")["documents"]
        ],
        calendar=CalendarSpec.model_validate(_yaml(spec_dir / "calendar.yaml")),
        timeline=Timeline.model_validate(_yaml(spec_dir / "timeline.yaml")),
        cases=[CaseSpec.model_validate(c) for c in _yaml(spec_dir / "cases.yaml")["cases"]],
    )
