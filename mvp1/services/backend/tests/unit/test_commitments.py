"""MVP2 7: the owner policy and what a commitment's state allows (REQ-4.12-08, REQ-4.19-05)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN, merged_owner, owner_uncertain
from autonoetic.commitments.views import reminder_allowed, state
from autonoetic.db.models import Commitment

NOW = datetime(2026, 12, 13, 9, tzinfo=UTC)
SARA, ALI = UUID(int=1), UUID(int=2)


def commitment(**kw: object) -> Commitment:
    fields: dict[str, object] = {
        "id": UUID(int=99),
        "user_id": UUID(int=100),
        "description": "Send the vendor quote",
        "description_key": "send the vendor quote",
        "owner_entity_id": SARA,
        "due_precision": "date",
        "status": "open",
        "confirmation": "confirmed",
        "confidence": 0.9,
        "owner_confidence": 0.9,
        "uncertain": False,
        "responsibility": None,
        "owner_confirmed_at": None,
        "created_at": NOW,
        "updated_at": NOW,
        "row_version": 1,
    }
    fields.update(kw)
    return Commitment(**fields)


@pytest.mark.parametrize(
    ("owner", "confidence", "uncertain"),
    [
        (None, 1.0, True),  # no owner at all
        (SARA, 0.0, True),  # the verifier couldn't tie the owner to the text
        (SARA, OWNER_CONFIDENCE_MIN - 0.01, True),
        (SARA, OWNER_CONFIDENCE_MIN, False),
        (SARA, 0.95, False),
    ],
)
def test_an_owner_below_the_threshold_is_uncertain(
    owner: UUID | None, confidence: float, uncertain: bool
) -> None:
    assert owner_uncertain(owner, confidence) is uncertain


def test_seeing_a_commitment_again_never_assigns_an_owner_silently() -> None:
    def seen(current: UUID | None, conf: float, unc: bool, new: UUID | None, new_conf: float,
             confirmed: bool = False) -> tuple[UUID | None, float, bool]:  # fmt: skip
        return merged_owner(
            current_owner=current,
            current_confidence=conf,
            current_uncertain=unc,
            owner_confirmed=confirmed,
            proposed_owner=new,
            proposed_confidence=new_conf,
        )

    # A clear owner fills in an ownerless commitment; a vague one leaves it uncertain.
    assert seen(None, 0.0, True, SARA, 0.9) == (SARA, 0.9, False)
    assert seen(None, 0.0, True, SARA, 0.3) == (SARA, 0.3, True)
    # A restatement with a clearer owner settles a vague one.
    assert seen(SARA, 0.4, True, SARA, 0.9) == (SARA, 0.9, False)
    # Two sources name different owners: the first stays recorded, and the user is asked.
    assert seen(SARA, 0.9, False, ALI, 0.95) == (SARA, 0.9, True)
    # ...and restating either side doesn't settle the disagreement.
    assert seen(SARA, 0.9, True, SARA, 0.95) == (SARA, 0.95, True)
    # The user's confirmation is final; no owner in the text changes nothing.
    assert seen(SARA, 1.0, False, ALI, 0.99, confirmed=True) == (SARA, 1.0, False)
    assert seen(SARA, 0.9, False, None, 0.0) == (SARA, 0.9, False)


def test_states_in_order() -> None:
    assert state(commitment(owner_entity_id=None, uncertain=True), False) == "owner_unclear"
    assert state(commitment(uncertain=True), True) == "owner_unclear"
    assert state(commitment(responsibility="not_mine", uncertain=True), False) == "not_mine"
    assert state(commitment(), owner_is_self=False) == "awaiting_others"
    assert state(commitment(), owner_is_self=True) == "mine"
    assert state(commitment(responsibility="awaiting_others"), True) == "awaiting_others"


def test_no_reminder_unless_it_is_the_users_own_confirmed_open_commitment() -> None:
    assert reminder_allowed(commitment(), owner_is_self=True)
    # An unconfirmed owner (REQ-4.19-05), even after the commitment itself was confirmed.
    assert not reminder_allowed(commitment(uncertain=True), owner_is_self=True)
    assert not reminder_allowed(commitment(owner_entity_id=None, uncertain=True), False)
    # Someone else's commitment: tracked as awaiting others, never reminded or chased.
    assert not reminder_allowed(commitment(), owner_is_self=False)
    assert not reminder_allowed(commitment(responsibility="not_mine"), owner_is_self=True)
    # Not confirmed as a commitment, or no longer open.
    assert not reminder_allowed(commitment(confirmation="proposed"), owner_is_self=True)
    assert not reminder_allowed(commitment(status="done"), owner_is_self=True)


def test_an_owner_the_words_do_not_name_stays_a_proposal() -> None:
    """G4 (REQ-4.12-08): "Someone should...", "We'll..." and "The team will..." name nobody."""
    from autonoetic.commitments.owner import (
        OWNER_CONFIDENCE_MIN,
        UNNAMED_OWNER_CONFIDENCE,
        owner_named,
    )

    assert UNNAMED_OWNER_CONFIDENCE < OWNER_CONFIDENCE_MIN
    for quote in (
        "Someone should book Seminar Room B for the review.",
        "We'll update the README before the demo.",
        "The team will demo the billing flow on Friday.",
    ):
        assert not owner_named(quote, "Ayesha Malik")
    assert owner_named("Ayesha will book Seminar Room B.", "Dr. Ayesha Malik")
    assert owner_named("Ms Malik to send the minutes.", "Ayesha Malik")
    assert owner_named("I'll send the slides tonight.", "Ali Khan")  # the speaker
    assert owner_named("Could you book the room?", "Ali Khan")  # the addressee
    assert not owner_named("Dr. to confirm the room.", "Dr. Nadia Rauf")  # a title is no name


def test_a_report_a_need_or_a_state_is_not_a_commitment() -> None:
    """G4 (DEV-02): stored commitments that say what someone did, needs or is."""
    from autonoetic.extraction.verify import not_an_intention

    for text in (
        "asked the agency again",
        "need access",
        "Needs the test tenant details",
        "be off sick on Monday",
    ):
        assert not_an_intention(text), text
    for text in (
        "book the room",
        "send the export",
        "be at the venue by 9",
        "ask the office",
        "finish the booking endpoints",
        "Hassan will send it",
    ):
        assert not not_an_intention(text), text


def test_an_item_on_the_users_own_list_reads_as_theirs_unless_a_group_acts() -> None:
    from autonoetic.commitments.owner import own_list_item

    assert own_list_item("Book a library study room for the DS-630 project")
    assert own_list_item("Pair the new starter with Aisha Rahman for the first two weeks")
    for text in (
        "We need to tidy the lab",
        "The team will demo it",
        "Someone should book it",
        "They'll send the export",
    ):
        assert not own_list_item(text), text


def test_who_acts_on_a_list_item_and_in_an_email() -> None:
    from autonoetic.commitments.owner import begins_with, speaker_promise

    assert begins_with("Ali: finish the backend", "Ali Khan")
    assert begins_with("- Dr. Malik to sign the form", "Dr. Ayesha Malik")
    assert not begins_with("Send the charter to Dr. Ayesha Malik", "Dr. Ayesha Malik")
    assert speaker_promise("I will run the coverage report by Tuesday")
    assert speaker_promise("I'll send it tonight")
    assert not speaker_promise("Sara will send the quote, I think")
