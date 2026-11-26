"""Field types shared by the extension contract."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints


def _require_uuid7(value: UUID) -> UUID:
    if value.version != 7:
        raise ValueError("must be a version 7 UUID")
    return value


UUIDv7 = Annotated[UUID, AfterValidator(_require_uuid7)]
"""Client-generated idempotency keys: event IDs, request IDs."""

Sha256 = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
"""``sha256:<hex>`` as produced by ``autonoetic_contracts.ids.content_hash``."""

SemVer = Annotated[
    str, StringConstraints(pattern=r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$", max_length=32)
]

Domain = Annotated[str, StringConstraints(min_length=1, max_length=253)]
NormalizedUrl = Annotated[str, StringConstraints(min_length=1, max_length=2048)]
Title = Annotated[str, StringConstraints(max_length=512)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ShortText = Annotated[str, StringConstraints(max_length=200)]
VersionTag = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")]
"""Opaque version labels such as ``extw_1`` or ``cfg_2026_11``."""

Percent = Annotated[int, Field(ge=0, le=100)]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]

MAX_BATCH_EVENTS = 50
MAX_READABLE_TEXT_BYTES = 100 * 1024
ENGAGEMENT_CAP_S = 1800


class WirePrivacyLevel(StrEnum):
    """Privacy levels that may appear on the wire. ``private`` never leaves the browser."""

    METADATA_ONLY = "metadata_only"
    FULL = "full"
