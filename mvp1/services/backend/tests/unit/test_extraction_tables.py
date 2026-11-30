from datetime import UTC, datetime
from uuid import UUID

from autonoetic.extraction.draft import DraftExtraction
from autonoetic.extraction.tables import add_table_dates
from autonoetic.extraction.verify import ChunkText, verify_batch

PLAN = (
    "Harbour portal rebuild: Project Plan\n\n"
    "Project manager: Jo Park.\n\n"
    "Milestone | Date\n\n"
    "Design freeze | Friday 13 March 2026, 12:00\n\n"
    "Go-live | Monday 27 April 2026, 09:00\n\n"
    "Item | Owner\n\n"
    "Budget review | Jo Park\n\n"
    "All changes need sign-off."
)
TRIP = (
    "Travel itinerary\n"
    "Item | When | Where\n"
    "Flight out | Tuesday 24 March 2026, 07:15 | London Heathrow\n"
    "Hotel | Two nights | Harbour View Hotel, Leith"
)


def _draft(
    *entities: dict[str, str], claims: list[dict[str, object]] | None = None
) -> DraftExtraction:
    return DraftExtraction.model_validate(
        {"document_kind": "official", "entities": list(entities), "claims": claims or []}
    )


PROJECT = {
    "ref": "e1",
    "name": "Harbour portal rebuild",
    "type": "project",
    "chunk": "C1",
    "quote": "Harbour portal rebuild: Project Plan",
}


def test_adds_the_rows_of_a_date_table_for_the_documents_project() -> None:
    out = add_table_dates(_draft(PROJECT), [ChunkText(UUID(int=1), "C1", PLAN, 0, 60)])
    rows = [(c.subject, c.qualifier, c.date_text, c.quote) for c in out.claims]
    assert rows == [
        (
            "e1",
            "design freeze",
            "Friday 13 March 2026, 12:00",
            "Design freeze | Friday 13 March 2026, 12:00",
        ),
        ("e1", "go-live", "Monday 27 April 2026, 09:00", "Go-live | Monday 27 April 2026, 09:00"),
    ]  # the "Item | Owner" table has no date column


def test_skips_rows_already_covered_and_tables_without_a_subject() -> None:
    covered = {
        "subject": "e1",
        "predicate": "has_deadline",
        "qualifier": "design freeze",
        "date_text": "Friday 13 March 2026, 12:00",
        "chunk": "C1",
        "quote": "Design freeze | Friday 13 March 2026, 12:00",
        "confidence": 0.9,
    }
    chunk = ChunkText(UUID(int=1), "C1", PLAN, 0, 60)
    out = add_table_dates(_draft(PROJECT, claims=[covered]), [chunk])
    assert [c.date_text for c in out.claims] == [
        "Friday 13 March 2026, 12:00",
        "Monday 27 April 2026, 09:00",
    ]
    assert add_table_dates(_draft(), [chunk]).claims == []  # nobody to attach the rows to


def test_a_row_with_its_own_entity_gets_its_time_and_place() -> None:
    flight = {
        "ref": "e2",
        "name": "Flight out",
        "type": "event",
        "chunk": "C1",
        "quote": "Flight out | Tuesday 24 March 2026, 07:15 | London Heathrow",
    }
    chunk = ChunkText(UUID(int=2), "C1", TRIP, 0, 40)
    out = add_table_dates(_draft(flight), [chunk])
    assert [(c.subject, c.predicate.value, c.date_text or c.value) for c in out.claims] == [
        ("e2", "event_time", "Tuesday 24 March 2026, 07:15"),
        ("e2", "event_location", "London Heathrow"),
    ]  # "Hotel" has no entity and the document names no project: left alone
    verified = verify_batch(
        out,
        [chunk],
        anchor=datetime(2026, 3, 1, tzinfo=UTC),
        timezone="Europe/London",
        self_name_key=None,
        self_email=None,
    )
    assert len(verified.claims) == 2 and verified.claims[0].temporal is not None


def test_a_shorter_name_inside_the_projects_name_is_the_same_subject() -> None:
    short = {**PROJECT, "ref": "e3", "name": "Harbour", "type": "organization"}
    out = add_table_dates(_draft(short, PROJECT), [ChunkText(UUID(int=1), "C1", PLAN, 0, 60)])
    assert {c.subject for c in out.claims} == {"e1"}
