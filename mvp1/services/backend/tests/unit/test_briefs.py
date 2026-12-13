"""MVP2 8: the brief pipeline's pure parts (REQ-4.12-04 to REQ-4.12-14)."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from autonoetic_contracts.briefs import (
    BriefChange,
    BriefCommitment,
    BriefQuestion,
    ChangeKind,
    MissingReason,
    MissingSource,
    QuestionReason,
)
from autonoetic_contracts.enums import CommitmentStatus
from autonoetic_contracts.extraction import TemporalPrecision

from autonoetic.briefs.changes import (
    MAX_TALKING_POINTS,
    UNKNOWN_PROJECT,
    owner_questions,
    project_question,
    talking_points,
)
from autonoetic.briefs.resolve import (
    CONFIDENCE,
    Event,
    Meeting,
    Project,
    choose_project,
    distinctive_terms,
    keyword_matches,
    works_on_matches,
)
from autonoetic.briefs.slots import SourceState, due_of, label, missing_access, why_unused
from autonoetic.briefs.window import DEFAULT, LOOKBACK, EarlierMeeting, choose_window

NOW = datetime(2026, 12, 13, 9, tzinfo=UTC)
SARA, ALI, NOOR, ME = UUID(int=1), UUID(int=2), UUID(int=3), UUID(int=4)
STUDYSYNC, CAPSTONE = UUID(int=10), UUID(int=11)


# --- step 2: the meeting's project ---------------------------------------------------------------


def test_distinctive_terms_drop_generic_meeting_words_and_years() -> None:
    assert distinctive_terms("StudySync weekly sync 2026") == {"studysync"}
    assert distinctive_terms("Meeting") == set()


def test_keyword_match_needs_every_distinctive_word_of_the_name() -> None:
    projects = [(STUDYSYNC, "StudySync"), (CAPSTONE, "Capstone Robotics")]
    assert [p.entity_id for p in keyword_matches("StudySync review", projects)] == [STUDYSYNC]
    # "Capstone" alone is not "Capstone Robotics".
    assert keyword_matches("Capstone check-in", projects) == []


def test_works_on_needs_two_participants_on_the_project() -> None:
    pairs = [(SARA, STUDYSYNC, "StudySync"), (ALI, STUDYSYNC, "StudySync"), (SARA, CAPSTONE, "C")]
    found = works_on_matches(pairs, {SARA, ALI})
    assert [(p.entity_id, p.method) for p in found] == [(STUDYSYNC, "works_on")]
    assert works_on_matches(pairs, {SARA}) == []


def test_project_choice_is_most_confident_then_deterministic() -> None:
    keyword = Project(CAPSTONE, "Capstone", "keyword", CONFIDENCE["keyword"])
    works_on = Project(STUDYSYNC, "StudySync", "works_on", CONFIDENCE["works_on"])
    explicit = Project(CAPSTONE, "Capstone", "explicit", CONFIDENCE["explicit"])
    assert choose_project([keyword, works_on]) == works_on
    assert choose_project([works_on, explicit]) == explicit
    tie_a = Project(UUID(int=21), "Alpha", "keyword", 0.6)
    tie_b = Project(UUID(int=20), "Beta", "keyword", 0.6)
    assert choose_project([tie_b, tie_a]) == tie_a
    assert choose_project([]) is None


# --- step 3: the window --------------------------------------------------------------------------


def test_window_starts_at_the_series_previous_occurrence() -> None:
    anchor = NOW + timedelta(days=1)
    previous = UUID(int=50)
    window = choose_window(
        anchor,
        NOW,
        series_start=(previous, NOW - timedelta(days=6)),
        earlier=[],
        participants=frozenset({SARA}),
        project_id=STUDYSYNC,
    )
    assert (window.reason, window.start, window.end) == ("series", NOW - timedelta(days=6), NOW)
    assert window.previous_event_id == previous


def test_window_uses_the_latest_overlapping_meeting_on_the_same_project() -> None:
    anchor = NOW + timedelta(days=1)
    earlier = [
        EarlierMeeting(UUID(int=60), NOW - timedelta(days=20), frozenset({SARA, ALI}), STUDYSYNC),
        EarlierMeeting(UUID(int=61), NOW - timedelta(days=9), frozenset({SARA, ALI}), STUDYSYNC),
        # Later but another project, or too few of the same people: not the previous meeting.
        EarlierMeeting(UUID(int=62), NOW - timedelta(days=3), frozenset({SARA, ALI}), CAPSTONE),
        EarlierMeeting(UUID(int=63), NOW - timedelta(days=2), frozenset({NOOR}), STUDYSYNC),
    ]
    window = choose_window(
        anchor,
        NOW,
        series_start=None,
        earlier=earlier,
        participants=frozenset({SARA, ALI}),
        project_id=STUDYSYNC,
    )
    assert (window.reason, window.previous_event_id) == ("overlap", UUID(int=61))


def test_window_falls_back_to_thirty_days() -> None:
    anchor = NOW + timedelta(days=1)
    too_old = EarlierMeeting(
        UUID(int=70), anchor - LOOKBACK - timedelta(days=1), frozenset({SARA}), STUDYSYNC
    )
    window = choose_window(
        anchor,
        NOW,
        series_start=None,
        earlier=[too_old],
        participants=frozenset({SARA}),
        project_id=STUDYSYNC,
    )
    assert (window.reason, window.start) == ("default", anchor - DEFAULT)


# --- step 4: slots -------------------------------------------------------------------------------


def test_temporal_values_keep_their_precision() -> None:
    assert due_of(
        {"type": "temporal", "precision": "date", "value": "2026-12-20"}, "Asia/Karachi"
    ) == (date(2026, 12, 20), "date")
    moment, precision = due_of(
        {"type": "temporal", "precision": "datetime", "value": "2026-12-20T10:00:00"},
        "Asia/Karachi",
    )
    assert precision == "datetime"
    assert isinstance(moment, datetime) and moment.utcoffset() == timedelta(hours=5)
    assert due_of({"type": "text", "value": "soon"}, "UTC") == (None, "none")
    assert label("has_deadline", "go-live") == "go-live deadline"
    assert label("project_status", None) == "status"


def state(kind: str, name: str = "x", **kw: object) -> SourceState:
    values: dict[str, object] = {
        "source_type": kind,
        "display_name": name,
        "connection_status": "connected",
        "retained_data_policy": "usable",
        "retrieval_blocked_reason": "none",
        "eligible": False,
        **kw,
    }
    return SourceState(**values)  # type: ignore[arg-type]


def test_why_a_source_was_not_used() -> None:
    assert why_unused(state("upload", eligible=True)) is None
    assert why_unused(state("upload", retrieval_blocked_reason="excluded")) is (
        MissingReason.EXCLUDED
    )
    assert why_unused(state("gdrive_file", connection_status="disconnected")) is (
        MissingReason.DISCONNECTED
    )
    assert why_unused(state("gmail_mailbox", connection_status="reauth_required")) is (
        MissingReason.UNAVAILABLE
    )
    assert why_unused(state("upload")) is MissingReason.NOT_ALLOWED
    # Being deleted on request: gone, not "missing".
    assert why_unused(state("upload", retained_data_policy="delete_requested")) is None


def test_missing_access_lists_every_unused_source_type() -> None:
    found = missing_access(
        [
            state("gcal_calendar", "Primary", eligible=True),
            state("upload", "notes.pdf", eligible=True),
            state("upload", "old.pdf", retrieval_blocked_reason="excluded"),
        ],
        unselected_labels=["Receipts"],
    )
    pairs = {(m.source_type, m.reason, m.detail) for m in found}
    assert pairs == {
        (MissingSource.UPLOAD, MissingReason.EXCLUDED, "old.pdf"),
        (MissingSource.GOOGLE_DRIVE, MissingReason.NOT_CONNECTED, None),
        (MissingSource.GMAIL, MissingReason.NOT_CONNECTED, None),
    }
    assert all(m.effect for m in found)


def test_unselected_gmail_labels_are_named_when_gmail_is_in_use() -> None:
    labels = [f"Label {i}" for i in range(7)]
    found = missing_access([state("gmail_mailbox", "me", eligible=True)], labels)
    selected = [m for m in found if m.reason is MissingReason.NOT_SELECTED]
    assert [m.detail for m in selected][:5] == [f'Gmail label "Label {i}"' for i in range(5)]
    assert selected[-1].detail == "2 more Gmail labels"
    assert len(selected) == 6


# --- steps 5–7: changes, commitments and questions -----------------------------------------------

E1, E2, E3 = UUID(int=101), UUID(int=102), UUID(int=103)


def test_uncertain_owners_become_questions_never_assignments() -> None:
    owned = BriefCommitment(
        commitment_id=UUID(int=201),
        owner_entity_id=SARA,
        action="Send the test report",
        due_precision=TemporalPrecision.NONE,
        status=CommitmentStatus.OPEN,
        evidence_ids=[E1],
    )
    unowned = BriefCommitment(
        commitment_id=UUID(int=202),
        action="Book the lab",
        due_precision=TemporalPrecision.NONE,
        status=CommitmentStatus.OPEN,
        uncertain=True,
        evidence_ids=[E2],
    )
    questions = owner_questions([owned, unowned])
    assert [(q.text, q.reason, q.evidence_ids) for q in questions] == [
        ("Who owns “Book the lab”?", QuestionReason.UNCERTAIN_OWNER, [E2])
    ]


def test_no_project_is_the_one_question_that_cites_nothing() -> None:
    event = Event(UUID(int=1), UUID(int=2), UUID(int=3), "Coffee", NOW, None, False, None)
    found = project_question(Meeting(event, [], None))
    assert [(q.text, q.evidence_ids) for q in found] == [(UNKNOWN_PROJECT, [])]
    project = Project(STUDYSYNC, "StudySync", "keyword", 0.6)
    assert project_question(Meeting(event, [], project)) == []


def test_template_talking_points_come_from_cited_items() -> None:
    change = BriefChange(
        change_kind=ChangeKind.FACT_VERSION,
        description="Go-live deadline changed: 9 Jan → 12 Jan",
        before_version_id=E1,
        after_version_id=E2,
        changed_at=NOW,
        evidence_ids=[E1, E2],
    )
    conflict = BriefQuestion(
        text="Which room is current: “A” or “B”?", reason=QuestionReason.CONFLICT,
        evidence_ids=[E3],
    )  # fmt: skip
    gap = BriefQuestion(text="Which project?", reason=QuestionReason.MISSING_EVIDENCE)
    points = talking_points([change] * 10, [conflict, gap], [])
    assert len(points) == MAX_TALKING_POINTS
    assert all(p.evidence_ids for p in points)
    first = talking_points([change], [conflict, gap], [])
    assert [p.text for p in first] == [
        "Go over the change: Go-live deadline changed: 9 Jan → 12 Jan",
        "Settle: Which room is current: “A” or “B”?",
    ]
