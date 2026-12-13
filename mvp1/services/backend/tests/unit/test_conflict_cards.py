"""Conflict cards (MVP2 7): one offer per value, so two sources stating one value give one
"Choose" button, and the current value is never offered as another choice."""

from datetime import UTC, datetime
from uuid import UUID

from autonoetic.conflicts.cards import CardVersion, _choosable

AT = datetime(2026, 3, 7, 15, tzinfo=UTC)


def version(n: int, value: str, *, current: bool = False) -> CardVersion:
    return CardVersion(
        id=UUID(int=n),
        value_display=value,
        claim_status="current" if current else "superseded",
        verification="verified",
        source_authority="direct_participant",
        evidence_time=AT,
        created_by="extraction",
        selection_reason_code="FIRST_EVIDENCE",
        selection_reason_detail=None,
        is_current=current,
        sources=[],
    )


def test_one_offer_per_value_other_than_the_current_one() -> None:
    current = version(3, "Saturday 14 March 2026, 10:00", current=True)
    versions = [
        version(1, "Tuesday 10 March"),
        version(2, "Saturday 14 March 2026, 10:00"),  # the current value from another source
        current,
        version(4, "Saturday 14 March at 11:00"),
        version(5, "Tuesday 10 March"),  # a second source of an offered value
    ]
    assert _choosable(versions, current) == [UUID(int=1), UUID(int=4)]


def test_a_dispute_offers_every_value() -> None:
    versions = [version(1, "Dr. Kamran Aslam"), version(2, "Dr. Nadia Rauf")]
    assert _choosable(versions, None) == [UUID(int=1), UUID(int=2)]
