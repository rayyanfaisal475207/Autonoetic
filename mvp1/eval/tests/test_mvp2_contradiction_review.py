"""MVP2 7 contradiction review and commitments on DEV-01, model-free: planted conflicts shown
as cards with every value, answers that keep the history, and commitments that are never
assigned silently nor reminded about unless they are the user's and confirmed."""

from pathlib import Path

import pytest

from autonoetic_eval.harness.database import Database
from autonoetic_eval.mvp2 import contradiction_review as review
from autonoetic_eval.mvp2.world import Mvp2World


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


def test_the_ledger_gives_every_state_the_screen_shows(world: Mvp2World) -> None:
    me = review.self_id(world)
    rows = review.ledger_commitments(world)
    states = {review.gold_state(r, me) for r in rows}
    assert states == {"mine", "awaiting_others", "owner_unclear"}
    # An owner the text is unsure of stays unclear even when the ledger knows who it is.
    unsure = [r for r in rows if r.get("owner_uncertain") and r.get("owner")]
    assert unsure
    assert all(review.gold_state(r, me) == "owner_unclear" for r in unsure)


def test_gold_state() -> None:
    assert review.gold_state({"owner": "hira"}, "hira") == "mine"
    assert review.gold_state({"owner": "sara"}, "hira") == "awaiting_others"
    assert review.gold_state({"owner": None}, "hira") == "owner_unclear"
    assert review.gold_state({"owner": "hira", "owner_uncertain": True}, "hira") == "owner_unclear"


@pytest.mark.integration
def test_planted_conflicts_become_cards_and_commitments_wait_for_the_user(
    database: Database, world: Mvp2World
) -> None:
    result = review.review_world(world, database.app)
    cards = result["cards"]
    assert cards["card_recall"] >= review.CARD_RECALL_TARGET, cards["misses"]
    assert cards["with_card"] == cards["planted"]  # every planted conflict has a card

    answers = result["answers"]
    assert answers["open_cards"] >= 1  # the stable dispute waits for the user
    assert answers["answered"] == answers["open_cards"]
    assert answers["history_kept"] == answers["answered"], answers["failures"]

    commitments = result["commitments"]
    assert commitments["state_accuracy"] == 1.0, commitments["misses"]
    assert commitments["silent_assignments"] == 0
    assert commitments["reminders_before_confirmation"] == 0
    assert commitments["reminders_not_mine"] == 0
    assert commitments["reminders_for_confirmed_mine"] == commitments["by_state"]["mine"]
