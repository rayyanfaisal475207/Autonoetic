from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.connectors import (
    ItemKind,
    ParticipantObservation,
    ParticipantRole,
    Provider,
    SourceItemEnvelope,
)
from autonoetic_contracts.enums import PrivacyLevel
from autonoetic_contracts.ids import (
    AUTONOETIC_NAMESPACE,
    CHUNK_NAMESPACE,
    chunk_id,
    content_hash,
    uuid7,
    uuid7_timestamp,
)

AT = datetime(2026, 11, 24, 10, 30, 15, 123000, tzinfo=UTC)
DOC_VERSION = UUID("0190f5c9-0000-7000-8000-0000000000aa")


def _fixed_rand(n: int) -> bytes:
    return bytes(range(n))


# --- ids ------------------------------------------------------------------------------------


def test_namespaces_never_change() -> None:
    # Changing these would change every chunk ID ever produced.
    assert str(AUTONOETIC_NAMESPACE) == "c9b8fd0c-1b26-591c-b38b-2e69fd09a3a6"
    assert str(CHUNK_NAMESPACE) == "eed8d131-8b1d-5975-b5b1-4277e310f5e9"


def test_uuid7_layout_and_timestamp() -> None:
    value = uuid7(AT, rand=_fixed_rand)
    assert value.version == 7
    assert value.variant == "specified in RFC 4122"
    assert uuid7_timestamp(value) == AT
    assert uuid7(AT, rand=_fixed_rand) == value


def test_uuid7_sorts_by_time() -> None:
    earlier = uuid7(AT)
    later = uuid7(AT + timedelta(milliseconds=1))
    assert earlier < later


def test_uuid7_rejects_naive_time() -> None:
    with pytest.raises(ValueError):
        uuid7(datetime(2026, 11, 24, 10, 30))  # noqa: DTZ001 - deliberately naive


def test_chunk_id_is_deterministic() -> None:
    first = chunk_id(DOC_VERSION, 0, "Final exam: 12 May 2026")
    assert first == chunk_id(DOC_VERSION, 0, "Final exam: 12 May 2026")
    assert first.version == 5
    assert first != chunk_id(DOC_VERSION, 1, "Final exam: 12 May 2026")
    assert first != chunk_id(DOC_VERSION, 0, "Final exam: 19 May 2026")
    with pytest.raises(ValueError):
        chunk_id(DOC_VERSION, -1, "x")


def test_content_hash() -> None:
    assert content_hash("abc") == content_hash(b"abc")
    assert content_hash("abc") == (
        "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


# --- connectors -----------------------------------------------------------------------------


def _item(**overrides: object) -> SourceItemEnvelope:
    fields: dict[str, object] = {
        "provider": Provider.GOOGLE_CALENDAR,
        "provider_item_id": "evt_123",
        "item_kind": ItemKind.CALENDAR_EVENT,
        "provider_version": '"3346578901234000"',
        "provider_modified_at": AT,
        "structured": {"summary": "FYP supervisor meeting"},
        "participants": [
            ParticipantObservation(role=ParticipantRole.ORGANIZER, email="supervisor@example.edu"),
            ParticipantObservation(role=ParticipantRole.ATTENDEE, is_self=True),
        ],
        "origin_fingerprint": "google_calendar:primary:evt_123",
    }
    fields.update(overrides)
    return SourceItemEnvelope(**fields)  # type: ignore[arg-type]


def test_source_item_with_structured_content() -> None:
    item = _item()
    assert item.privacy_level is PrivacyLevel.FULL
    assert len(item.participants) == 2


def test_source_item_needs_exactly_one_content_form() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        _item(content_ref="objects/u1/abc")
    with pytest.raises(ValidationError, match="exactly one"):
        _item(structured=None)


def test_deleted_item_carries_no_content() -> None:
    deleted = _item(structured=None, deleted=True)
    assert deleted.deleted is True
    with pytest.raises(ValidationError, match="no content"):
        _item(deleted=True)


def test_private_items_never_reach_the_backend() -> None:
    with pytest.raises(ValidationError, match="private"):
        _item(privacy_level=PrivacyLevel.PRIVATE)


def test_participant_needs_identity() -> None:
    with pytest.raises(ValidationError):
        ParticipantObservation(role=ParticipantRole.ATTENDEE)
