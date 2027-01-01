"""What the model returns for one chunk batch (the gateway validates it against this schema).

The model never gives character offsets. It copies a ``quote`` from a named chunk, and the
backend finds the quote in the chunk text (``verify.py``). Values and dates are copied exactly
as written, so they can be checked against the quote too. There is no free-form instruction or
action field: the output can only describe the document.
"""

from enum import StrEnum
from typing import Annotated, Literal

from autonoetic_contracts.extraction import EntityType, Predicate
from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

Ref = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")]
ChunkLabel = Annotated[str, Field(pattern=r"^C[0-9]{1,5}$")]
Quote = Annotated[str, Field(min_length=1, max_length=1000)]
Short = Annotated[str, Field(min_length=1, max_length=300)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class DocumentKind(StrEnum):
    """How the document speaks, which decides its default authority."""

    OFFICIAL = "official"  # issued by an institution, instructor, client or employer
    RECORD = "record"  # a timetable, register or system export
    PARTICIPANT = "participant"  # notes or messages by people taking part
    PERSONAL = "personal"  # the user's own notes, plans or to-do lists
    HEARSAY = "hearsay"  # second-hand reports, flyers, rumours


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftEntity(_Item):
    ref: Ref
    name: Short
    type: EntityType
    email: Annotated[str, Field(max_length=320)] | None = None
    is_self: bool = False
    chunk: ChunkLabel
    quote: Quote


class DraftClaim(_Item):
    subject: Ref
    predicate: Predicate
    qualifier: Annotated[str, Field(max_length=100)] | None = None
    value: Short | None = None
    object: Ref | None = None
    date_text: Short | None = None
    date_iso: Annotated[str, Field(max_length=40)] | None = None
    hearsay: bool = False
    chunk: ChunkLabel
    quote: Quote
    confidence: Confidence
    # Set by a deterministic complement (REQ-4.7-01), never by the model: it is not in the
    # schema the model is given, so the model's answers and the prompt are unchanged.
    origin: SkipJsonSchema[Literal["model", "deterministic"]] = "model"


class DraftCommitment(_Item):
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner: Ref | None = None
    counterparty: Ref | None = None
    due_text: Short | None = None
    due_iso: Annotated[str, Field(max_length=40)] | None = None
    chunk: ChunkLabel
    quote: Quote
    confidence: Confidence
    owner_confidence: Confidence
    # Commitment fields v2 (prompt commitments/v2): what the text says about it being done or
    # called off. Never "uncertain": that is the world state's decision (contracts 1.5.0).
    status: Literal["open", "done", "cancelled"] = "open"


class DraftCommitmentV2(DraftCommitment):
    """Commitments v2 (M11): the status the text states. "uncertain" is never proposed: the
    world-state service sets it from the owner and its confidence (REQ-4.12-08)."""

    status: Literal["open", "done", "cancelled"] = "open"


class DraftGoal(_Item):
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner: Ref | None = None
    target_text: Short | None = None
    target_iso: Annotated[str, Field(max_length=40)] | None = None
    chunk: ChunkLabel
    quote: Quote
    confidence: Confidence


class DraftExtraction(_Item):
    document_kind: DocumentKind
    entities: list[DraftEntity] = Field(default_factory=list, max_length=200)
    claims: list[DraftClaim] = Field(default_factory=list, max_length=200)
    commitments: list[DraftCommitment] = Field(default_factory=list, max_length=100)
    goals: list[DraftGoal] = Field(default_factory=list, max_length=50)


class DraftExtractionV2(DraftExtraction):
    """The draft with commitments v2 (AUTONOETIC_EXTRACTION_COMMITMENTS="2")."""

    commitments: list[DraftCommitmentV2] = Field(  # type: ignore[assignment]
        default_factory=list, max_length=100
    )


def draft_schema(commitments: str = "1") -> type[DraftExtraction]:
    """The schema the model answers: commitments v2 adds each commitment's stated status."""
    return DraftExtractionV2 if commitments == "2" else DraftExtraction
