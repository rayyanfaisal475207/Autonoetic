"""R5 answer rules (REQ-4.9-02, -06, -07, -09): required slots, partial packages, the source
filter in the plan, and the email and proper-noun checks. Model-free."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from autonoetic.answers.evidence import build_package
from autonoetic.answers.generate import AnswerClaim
from autonoetic.answers.grounding import check_claim, proper_nouns, unstated_name
from autonoetic.evidence.package import disclosures
from autonoetic.retrieval.query import plan_query
from autonoetic.retrieval.retrievers import Candidate
from autonoetic.retrieval.slots import describe_missing, filled_by, required_slots

NOW = datetime(2026, 3, 2, 9, tzinfo=UTC)


def plan(question: str, **kw):  # type: ignore[no-untyped-def]
    return plan_query(question, now=NOW, timezone="UTC", **kw)


def chunk(n: int, body: str) -> Candidate:
    return Candidate("chunk", UUID(int=n), "keyword", 1, text=body, meta={"title": "Notes"})


# --- required slots come from how the question is asked (REQ-4.9-06) ------------------------


@pytest.mark.parametrize(
    ("question", "slots"),
    [
        ("When is the CS-401 midterm?", ("time",)),
        ("Where is the project review held?", ("place",)),
        ("Who is my dissertation supervisor?", ("person",)),
        ("How much is the conference fee?", ("amount",)),
        ("Is the lab induction still on?", ("status",)),
        ("What is Sara's email address?", ("contact",)),
        ("When and where is the viva?", ("time", "place")),
        ("CS-401 ka exam kab hai?", ("time",)),
        ("What is the late submission policy?", ()),
        (
            "Summarise the deadline in Sara's email",
            ("time",),
        ),  # an email it is about, not asked for
    ],
)
def test_required_slots_follow_the_question_form(question: str, slots: tuple[str, ...]) -> None:
    assert required_slots(question) == slots
    assert plan(question).slots == slots


def test_items_fill_slots_by_what_they_state() -> None:
    assert "time" in filled_by("chunk", "The viva is on 14 April at 10:30.", {})
    assert "place" in filled_by("chunk", "It is held in Room 2.14.", {})
    assert "place" not in filled_by("chunk", "It is on 14 April.", {})
    event = {"location": "Lab 3"}
    assert {"time", "place", "status"} <= filled_by("calendar_event", "Project meeting", event)
    assert "place" not in filled_by("calendar_event", "Project meeting", {"location": None})
    commitment = {"due": "Friday 6 March 2026"}
    assert {"person", "status", "time"} <= filled_by(
        "commitment", "Commitment: You to send", commitment
    )
    assert "place" in filled_by("fact_version", "Exam — room: hall", {"predicate": "exam_room"})


def test_a_package_missing_a_slot_is_partial_and_names_it() -> None:
    question = "When and where is the CS-401 midterm?"
    package = build_package([chunk(1, "The CS-401 midterm is on 14 April 2026.")], plan(question))
    assert package.status == "partial" and package.reason == "missing_slots"
    assert package.slots == {"time": "E1", "place": None} and package.missing_slots == ["place"]
    assert package.answerable  # a partial package still answers, from what is there
    assert describe_missing(package.missing_slots) == "the place"
    # The answer says what it lacks.
    assert "missing_place" in disclosures(package, ["E1"], [])


def test_a_package_filling_every_slot_is_sufficient() -> None:
    question = "When and where is the CS-401 midterm?"
    body = "The CS-401 midterm is on 14 April 2026 in Hall B."
    package = build_package([chunk(1, body)], plan(question))
    assert package.status == "sufficient" and package.missing_slots == []


def test_an_insufficient_package_keeps_its_missing_slots() -> None:
    package = build_package([chunk(1, "Unrelated text about lunch.")], plan("Where is the viva?"))
    assert package.status == "insufficient" and not package.answerable
    assert package.missing_slots == ["place"]  # what the abstention names


def test_an_unrelated_item_never_fills_a_slot() -> None:
    package = build_package(
        [chunk(1, "The CS-401 midterm is in Hall B."), chunk(2, "Lunch is on 14 April.")],
        plan("When is the CS-401 midterm?"),
    )
    assert package.slots == {"time": None}  # the date is in an item about something else


# --- the plan's purpose and source filter (REQ-4.9-02) ------------------------------------------


def test_the_plan_holds_purpose_and_sources() -> None:
    a, b = UUID(int=2), UUID(int=1)
    default = plan("When is the viva?")
    assert default.purpose == "chat" and default.sources == ()
    limited = plan("When is the viva?", sources=(a, b, a))
    assert limited.sources == (b, a)  # once each, in a stable order


# --- emails and proper nouns are checked against the cited evidence (REQ-4.9-09) ---------------


def _check(text: str, evidence: str, question: str = "Who is it with?"):  # type: ignore[no-untyped-def]
    package = build_package([chunk(1, evidence)], plan(question))
    return check_claim(
        AnswerClaim(text=text, evidence=["E1"]), package, include_history=False, question=question
    )


def test_a_name_the_evidence_does_not_state_is_unsupported() -> None:
    found = _check("The meeting is with Dr Khan.", "Project meeting with Dr Malik in Room 4.")
    assert not found.supported and found.reason == "name_not_in_evidence"
    assert _check(
        "The meeting is with Dr Malik.", "Project meeting with Dr Malik in Room 4."
    ).supported


def test_an_email_address_must_be_the_one_the_evidence_gives() -> None:
    evidence = "Contact Sara Ahmed at sara.ahmed@uni.example for the survey."
    question = "What is Sara's email address?"
    wrong = _check("Sara's address is sara@uni.example.", evidence, question)
    assert not wrong.supported and wrong.reason == "email_not_in_evidence"
    assert _check("Sara's address is Sara.Ahmed@uni.example.", evidence, question).supported


def test_names_from_the_question_and_spelled_out_acronyms_pass() -> None:
    # The question names the project; the evidence writes UAT out.
    found = _check(
        "For Atlas, UAT starts on Monday.",
        "User acceptance testing starts Monday 30 March.",
        "When does UAT start for Atlas?",
    )
    assert found.supported


def test_sentence_starts_calendar_names_and_common_words_are_not_names() -> None:
    assert proper_nouns("Your exam is on Monday. According to the plan, it is at 9 AM.") == {}
    assert proper_nouns("The exam is with Prof. Iqbal in CS-201.") == {"iqbal": False, "cs": False}
    claim = AnswerClaim(text="It starts in March.", evidence=["E1"])
    assert unstated_name(claim, "starts on 3 March", None) is None
