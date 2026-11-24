"""Identifier and hashing rules shared by every store.

* Canonical primary keys are **UUIDv7**, generated in the application. The same ID is used in
  PostgreSQL, as the Chroma document ID and as the Neo4j ``canonical_id`` property.
* Chunk IDs are **UUIDv5** so re-parsing the same document version yields the same IDs.
* Content hashes are ``sha256:<hex>`` strings.

Generators take the time as an argument (``clock.now()``) instead of reading the wall clock,
so IDs are reproducible in tests and timeline replay.
"""

import hashlib
import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

AUTONOETIC_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "urn:autonoetic")
CHUNK_NAMESPACE = uuid.uuid5(AUTONOETIC_NAMESPACE, "chunk")

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MAX_MS = 2**48


def uuid7(at: datetime, rand: Callable[[int], bytes] = os.urandom) -> uuid.UUID:
    """Return an RFC 9562 version 7 UUID whose timestamp is ``at`` (millisecond precision)."""
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("uuid7 needs a timezone-aware datetime")
    ms = (at - _EPOCH) // timedelta(milliseconds=1)
    if not 0 <= ms < _MAX_MS:
        raise ValueError("timestamp is outside the UUIDv7 range")
    random_bytes = rand(10)
    rand_a = int.from_bytes(random_bytes[:2], "big") & 0x0FFF
    rand_b = int.from_bytes(random_bytes[2:], "big") & ((1 << 62) - 1)
    value = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return uuid.UUID(int=value)


def uuid7_timestamp(value: uuid.UUID) -> datetime:
    """Return the millisecond timestamp embedded in a UUIDv7."""
    if value.version != 7:
        raise ValueError("not a version 7 UUID")
    return _EPOCH + timedelta(milliseconds=value.int >> 80)


def content_hash(data: bytes | str) -> str:
    """``sha256:<hex>`` of raw bytes, or of a string encoded as UTF-8."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def chunk_id(document_version_id: uuid.UUID, ordinal: int, text: str) -> uuid.UUID:
    """Deterministic chunk ID from the document version, chunk position and chunk text."""
    if ordinal < 0:
        raise ValueError("ordinal must be non-negative")
    return uuid.uuid5(CHUNK_NAMESPACE, f"{document_version_id}:{ordinal}:{content_hash(text)}")
