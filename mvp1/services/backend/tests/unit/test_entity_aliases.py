"""G2 (R3): the course code a project's name holds, the key of its code alias."""

import pytest

from autonoetic.memory.entities import _begins_with, course_code


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("CS-401", "CS-401"),
        ("CS-401 Machine Learning", "CS-401"),
        ("CS401 Machine Learning", "CS-401"),
        ("DS 610 Applied Machine Learning", "DS-610"),
        ("MSc dissertation", None),
        ("Room 101 booking", None),
        ("Brightline portal rebuild", None),
        ("CS-4011", "CS-4011"),
        ("ECS-40123", None),
    ],
)
def test_a_course_code_is_two_to_five_capitals_and_three_or_four_digits(
    name: str, code: str | None
) -> None:
    assert course_code(name) == code


def test_a_short_name_of_two_words_or_more_is_an_alias_of_a_name_it_begins() -> None:
    assert _begins_with("brightline portal rebuild", "brightline portal")
    assert not _begins_with("msc dissertation", "dissertation")  # one word: too general
    assert not _begins_with("machine learning lab", "applied machine")
    assert not _begins_with("brightline portal", "brightline portal")  # equal: the exact rule
