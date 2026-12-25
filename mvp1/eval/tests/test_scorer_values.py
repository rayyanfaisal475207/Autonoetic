"""The scorers read a gold value as a value: the same date or words written another way count,
a different value, a time in another sentence or a reversed history do not."""

import pytest

from autonoetic_eval.scorers.values import same, states, states_in_order


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        ("Friday 27 March 2026, 17:00", "It was set for Friday 27 March 2026 at 17:00.", True),
        ("Friday 27 March 2026, 17:00", "It is due on March 27 at 5 pm.", True),
        (
            "Friday 27 March 2026, 17:00",
            "It is due on Friday 27 March. The call is at 17:00.",
            False,
        ),
        ("Friday 27 March 2026, 17:00", "It is due on Friday 27 March 2027 at 17:00.", False),
        ("Friday 24 April", "The checklist is due by Thursday 23 April.", False),
        ("Thursday 9 April 2026, 15:00", "The progress review on 9 April is confirmed.", False),
        ("15:00", "It moved to 3 pm.", True),
        (
            "green: critical defects fixed, UAT on track",
            "It is green. Critical defects are fixed and UAT is on track.",
            True,
        ),
        ("red: two critical defects open", "The status is green.", False),
        ("24", "There were 24 teams.", True),
        ("Dr. Yousef Darwish", "The contact is Dr. Yousef Darwish.", True),
    ],
)
def test_states_reads_the_gold_as_a_value(value: str, text: str, expected: bool) -> None:
    assert states(text, value) is expected


def test_a_history_needs_every_value_oldest_first_or_the_current_first_and_the_rest_as_past() -> (
    None
):
    history = ["Saturday 18 April 2026", "Saturday 25 April 2026"]
    assert states_in_order("It moved from 18 April 2026 to 25 April 2026.", history)
    assert states_in_order(
        "It is on Saturday 25 April 2026. It was previously on Saturday 18 April 2026.", history
    )
    assert not states_in_order("Saturday 25 April 2026, then Saturday 18 April 2026.", history)
    assert not states_in_order("It is on Saturday 25 April 2026.", history)


def test_same_wants_the_value_and_nothing_else() -> None:
    assert same("27 March 2026 at 17:00", "Friday 27 March 2026, 17:00")
    assert not same("10:00 or 15:00", "15:00")
    assert not same("Friday 27 March 2026, 18:00", "Friday 27 March 2026, 17:00")
    assert same("Hall C", "hall c")
    assert not same("Hall C or Hall B", "Hall C")
