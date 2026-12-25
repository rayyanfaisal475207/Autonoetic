"""Field types and checks shared by the MVP 3 contracts (goals, planning, behaviour,
proactivity, notifications). Private: import the public models, not this module."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from autonoetic_contracts.extraction import TemporalPrecision

Score = Annotated[float, Field(ge=0.0, le=1.0)]
EvidenceIds = Annotated[list[UUID], Field(min_length=1, max_length=50)]
OptionalEvidenceIds = Annotated[list[UUID], Field(max_length=50)]
ShortText = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(min_length=1, max_length=1000)]
ConfigVersion = Annotated[str, Field(min_length=1, max_length=64)]
ReasonCode = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
ReasonCodes = Annotated[list[ReasonCode], Field(min_length=1, max_length=20)]
FactorName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
# An IANA zone name such as "Asia/Karachi" or "UTC" (checked against the zone database by the
# service that stores it; the contract checks the shape only).
_ZONE = r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*$"
TimeZoneName = Annotated[str, Field(min_length=1, max_length=64, pattern=_ZONE)]

# Products such as ``support × consistency × recency`` are stored next to their components;
# a stored product must match them to within rounding.
PRODUCT_TOLERANCE = 1e-6


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def check_due_precision(value: datetime | date | None, precision: TemporalPrecision) -> None:
    """A due value matches its precision: ``none`` has none, ``date`` a date only (no time is
    ever inferred, REQ-4.6-02) and ``datetime`` an aware datetime."""
    if precision is TemporalPrecision.NONE:
        if value is not None:
            raise ValueError("precision 'none' carries no due value")
    elif value is None:
        raise ValueError(f"precision {precision.value!r} needs a due value")
    elif (precision is TemporalPrecision.DATETIME) != isinstance(value, datetime):
        raise ValueError(f"due does not match precision {precision.value!r}")


def check_product(name: str, stored: float, *factors: float) -> None:
    expected = 1.0
    for factor in factors:
        expected *= factor
    if abs(stored - expected) > PRODUCT_TOLERANCE:
        raise ValueError(f"{name} must equal the product of its components ({expected:.6f})")


def check_window(start: datetime, end: datetime, what: str = "window") -> None:
    if end <= start:
        raise ValueError(f"{what} must end after it starts")
