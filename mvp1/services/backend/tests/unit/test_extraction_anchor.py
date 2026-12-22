"""G2 (R4): an event's date or place is keyed under the document's one project."""

from uuid import UUID

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.anchor import anchored, event_key

CS401, CS403 = UUID(int=1), UUID(int=2)


def test_a_date_on_a_hall_or_a_student_moves_to_the_project_with_the_event_as_qualifier() -> None:
    # DEV-03 x002: "Hall C-101 | event_time | final exam"
    assert anchored(
        Predicate.EVENT_TIME, EntityType.ORGANIZATION, "Hall C-101", "final exam", {CS401}
    ) == (CS401, "final")
    # DEV-01 x002: "Ali Khan | has_deadline | midterm examination"
    assert anchored(
        Predicate.HAS_DEADLINE, EntityType.PERSON, "Ali Khan", "midterm examination", {CS401}
    ) == (CS401, "midterm")


def test_an_event_subject_names_the_event() -> None:
    # DEV-01 x001: "Midterm examination | event_time | (none)"
    assert anchored(
        Predicate.EVENT_TIME, EntityType.EVENT, "Midterm examination", None, {CS401}
    ) == (CS401, "midterm")


def test_nothing_moves_without_one_project_an_event_name_or_an_event_predicate() -> None:
    hall = (EntityType.ORGANIZATION, "Hall B", "midterm")
    assert anchored(Predicate.EVENT_TIME, *hall, set()) is None
    assert anchored(Predicate.EVENT_TIME, *hall, {CS401, CS403}) is None
    assert anchored(Predicate.EVENT_TIME, EntityType.PERSON, "Ali Khan", None, {CS401}) is None
    assert anchored(Predicate.SUPERVISED_BY, *hall, {CS401}) is None
    assert anchored(Predicate.EVENT_TIME, EntityType.PROJECT, "CS-403", "quiz", {CS401}) is None


def test_midterm_midterm_exam_and_midterm_examination_are_one_event() -> None:
    assert {event_key(q) for q in ("midterm", "midterm exam", "midterm examination")} == {"midterm"}
    assert event_key("exam") == "exam" and event_key(None) is None
    assert event_key("midterm evaluation") == "midterm evaluation"


def test_an_event_named_with_a_course_code_goes_to_that_course() -> None:
    """DEV-01 x005: "CS-401 midterm exam" in a document that names no project entity."""
    assert anchored(
        Predicate.EVENT_LOCATION, EntityType.EVENT, "CS-401 midterm exam", None, set(), CS401
    ) == (CS401, "midterm")
    assert (
        anchored(Predicate.EVENT_LOCATION, EntityType.EVENT, "Midterm exam", None, set(), None)
        is None
    )
