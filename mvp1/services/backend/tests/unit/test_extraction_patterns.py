"""R6 (REQ-4.7-01, REQ-4.7-02): deterministic URL, course-code and duration extractors merged
with the model's output like the stated email addresses, and typed preference proposals.
"""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from autonoetic_contracts.extraction import (
    AVOID_QUALIFIER,
    ClaimProposal,
    EvidenceSpan,
    ExtractionResult,
    Extractor,
    Predicate,
    PreferenceKind,
    PreferencePolarity,
    PreferenceProposal,
    preference_of,
)
from pydantic import ValidationError

from autonoetic.extraction.draft import DraftExtraction
from autonoetic.extraction.engine import ExtractionInput, finish_batch
from autonoetic.extraction.patterns import (
    add_stated_patterns,
    course_codes,
    durations,
    urls,
)
from autonoetic.extraction.preferences import avoids
from autonoetic.extraction.verify import ChunkText, verify_batch

ANCHOR = datetime(2026, 3, 1, tzinfo=UTC)


# --- the shapes ------------------------------------------------------------------------------


def values(found: list[tuple[int, int, str]]) -> list[str]:
    return [v for _, _, v in found]


def test_urls_without_trailing_punctuation_or_email_domains() -> None:
    text = (
        "See https://lms.example.edu/course/42. Slides (https://example.org/s?id=1) "
        "and www.example.net, or write to team@www.example.com."
    )
    assert values(urls(text)) == [
        "https://lms.example.edu/course/42",
        "https://example.org/s?id=1",
        "www.example.net",
    ]
    for start, end, value in urls(text):
        assert text[start:end] == value


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("CS-401 and MATH 1010, then EE305L.", ["CS-401", "MATH 1010", "EE305L"]),
        ("Spring 2026 term, FY 2025 budget", []),  # years after a space are not codes
        ("Room 101, ISO-9001-2 and COVID19", []),  # lowercase, longer codes, too few digits
        ("a CS401 lab", ["CS401"]),
    ],
)
def test_course_codes_by_shape(text: str, codes: list[str]) -> None:
    assert values(course_codes(text)) == codes


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("The exam lasts 90 minutes.", ["90 minutes"]),
        ("It takes three weeks to finish.", ["three weeks"]),
        ("The workshop is two hours long.", ["two hours"]),
        ("Book a 2-hour slot.", ["2-hour"]),
        ("Duration: 45 minutes", ["45 minutes"]),
        ("The review runs for about 8 working days.", ["8 working days"]),
        # A span that places a date is not how long something lasts.
        ("The report is due in one week.", []),
        ("Submit two days before the demo.", []),
        ("A week later we meet again.", []),
        ("We meet every two weeks.", []),
    ],
)
def test_durations_only_where_the_text_says_how_long(text: str, found: list[str]) -> None:
    assert values(durations(text)) == found


# --- merged with the model's output ----------------------------------------------------------

TEXT = (
    "Machine Learning (course code CS-401): https://lms.example.edu/ml\n"
    "DS-610 Data Science Capstone, course page www.example.edu/ds610\n"
    "The Midterm Exam lasts 90 minutes. Both courses meet weekly; the break takes two weeks.\n"
    "Links: https://example.org/shared"
)
CHUNK = ChunkText(UUID(int=9), "C1", TEXT, 0, 80)


def _draft(**extra: object) -> DraftExtraction:
    def entity(ref: str, name: str, kind: str, quote: str) -> dict[str, str]:
        return {"ref": ref, "name": name, "type": kind, "chunk": "C1", "quote": quote}

    entities = [
        entity("e1", "Machine Learning", "project", "Machine Learning (course code CS-401)"),
        entity("e2", "DS-610 Data Science Capstone", "project", "DS-610 Data Science Capstone"),
        entity("e3", "Midterm Exam", "event", "The Midterm Exam lasts 90 minutes."),
    ]
    return DraftExtraction.model_validate(
        {"document_kind": "official", "entities": entities, **extra}
    )


def test_adds_each_value_to_the_one_entity_named_with_it() -> None:
    out = add_stated_patterns(_draft(), [CHUNK])
    added = {(c.subject, c.predicate.value, c.value) for c in out.claims}
    assert added == {
        ("e1", "course_code", "CS-401"),
        ("e1", "url_of", "https://lms.example.edu/ml"),
        ("e2", "url_of", "www.example.edu/ds610"),
        ("e3", "duration_of", "90 minutes"),
    }
    # DS-610 is already in its project's name; "two weeks" and the shared link name no entity.
    assert all(c.origin == "deterministic" for c in out.claims)


def test_keeps_the_models_own_claims_and_adds_no_duplicate() -> None:
    own = {
        "subject": "e3",
        "predicate": "duration_of",
        "value": "90 minutes",
        "chunk": "C1",
        "quote": "The Midterm Exam lasts 90 minutes.",
        "confidence": 0.9,
    }
    out = add_stated_patterns(_draft(claims=[own]), [CHUNK])
    durations_ = [c for c in out.claims if c.predicate is Predicate.DURATION_OF]
    assert [(c.value, c.origin, c.confidence) for c in durations_] == [("90 minutes", "model", 0.9)]


def test_a_value_named_with_two_entities_is_left_alone() -> None:
    text = "Machine Learning and the Midterm Exam: https://example.edu/both"
    chunk = ChunkText(UUID(int=10), "C1", text, 0, 20)
    out = add_stated_patterns(_draft(), [chunk])
    assert [c for c in out.claims if c.predicate is Predicate.URL_OF] == []


def test_added_claims_pass_verification_and_keep_their_provenance() -> None:
    out = add_stated_patterns(_draft(), [CHUNK])
    verified = verify_batch(
        out, [CHUNK], anchor=ANCHOR, timezone="Asia/Karachi", self_name_key=None, self_email=None
    )
    got = {(c.predicate.value, c.value_display, c.origin) for c in verified.claims}
    assert got == {
        ("course_code", "CS-401", "deterministic"),
        ("url_of", "https://lms.example.edu/ml", "deterministic"),
        ("url_of", "www.example.edu/ds610", "deterministic"),
        ("duration_of", "90 minutes", "deterministic"),
    }


def test_the_model_is_not_told_about_provenance_and_cannot_set_it() -> None:
    assert "origin" not in str(DraftExtraction.model_json_schema())
    claimed = {
        "subject": "e3",
        "predicate": "event_location",
        "value": "Hall B",
        "chunk": "C1",
        "quote": "The Midterm Exam lasts 90 minutes.",
        "confidence": 0.9,
        "origin": "deterministic",
    }
    verification = finish_batch(_draft(claims=[claimed]), [CHUNK], DOCUMENT)
    assert {c.origin for c in verification.claims if c.predicate.value == "event_location"} <= {
        "model"
    }


DOCUMENT = ExtractionInput(
    title="Courses",
    chunks=[CHUNK],
    anchor=ANCHOR,
    timezone="Asia/Karachi",
    user_name="Test User",
    user_email=None,
)


# --- typed preferences (REQ-4.7-02) ----------------------------------------------------------

SPAN = EvidenceSpan(chunk_id=UUID(int=1), char_start=0, char_end=20, quote="x" * 20)


def test_a_preference_is_a_prefers_claim_and_back() -> None:
    preference = PreferenceProposal(
        subject_ref="e1",
        preference_kind=PreferenceKind.NOTIFICATION_STYLE,
        value_text="email after 9 pm",
        polarity=PreferencePolarity.AVOIDS,
        confidence=0.8,
        evidence=[SPAN],
    )
    claim = preference.as_claim()
    assert claim.predicate is Predicate.PREFERS_NOTIFICATION_STYLE
    assert claim.qualifier == AVOID_QUALIFIER
    assert preference_of(claim) == preference


def test_a_stored_prefers_claim_reads_as_a_preference() -> None:
    """Back-compatible: a ``prefers_*`` claim from before 1.12.0 has no qualifier and no
    extractor, and reads as a ``prefers`` preference by the model."""
    old = ClaimProposal.model_validate(
        {
            "kind": "claim",
            "subject_ref": "e1",
            "predicate": "prefers_format",
            "value_text": "bullet points",
            "confidence": 0.9,
            "evidence": [SPAN.model_dump(mode="json")],
        }
    )
    preference = preference_of(old)
    assert preference is not None
    assert preference.preference_kind is PreferenceKind.FORMAT
    assert preference.polarity is PreferencePolarity.PREFERS
    assert preference.extractor is Extractor.MODEL
    assert preference_of(old.model_copy(update={"predicate": Predicate.TOPIC_OF})) is None


def test_a_preference_is_validated() -> None:
    with pytest.raises(ValidationError):
        PreferenceProposal(
            subject_ref="e1",
            preference_kind="tone",  # type: ignore[arg-type]
            value_text="short",
            confidence=0.8,
            evidence=[SPAN],
        )
    with pytest.raises(ValidationError):
        PreferenceProposal(
            subject_ref="e1",
            preference_kind=PreferenceKind.FORMAT,
            value_text="",
            confidence=0.8,
            evidence=[SPAN],
        )
    with pytest.raises(ValidationError):  # no evidence, no proposal
        PreferenceProposal(
            subject_ref="e1",
            preference_kind=PreferenceKind.FORMAT,
            value_text="tables",
            confidence=0.8,
            evidence=[],
        )
    no_text = ClaimProposal(
        subject_ref="e1",
        predicate=Predicate.PREFERS_FORMAT,
        object_ref="e2",
        confidence=0.8,
        evidence=[SPAN],
    )
    with pytest.raises(ValueError, match="needs its value as text"):
        preference_of(no_text)


def test_an_extraction_result_carries_a_preference_about_a_known_entity() -> None:
    mention = {
        "kind": "entity_mention",
        "mention_ref": "e1",
        "entity_type": "person",
        "text": "Sara",
        "confidence": 0.9,
        "evidence": [SPAN.model_dump(mode="json")],
    }
    preference = {
        "kind": "preference",
        "subject_ref": "e1",
        "preference_kind": "format",
        "value_text": "bullet points",
        "confidence": 0.8,
        "evidence": [SPAN.model_dump(mode="json")],
    }
    base = {"task": "claims", "document_version_id": str(UUID(int=3))}
    result = ExtractionResult.model_validate({**base, "proposals": [mention, preference]})
    assert isinstance(result.proposals[1], PreferenceProposal)
    with pytest.raises(ValidationError, match="does not match any entity mention"):
        ExtractionResult.model_validate(
            {**base, "proposals": [mention, {**preference, "subject_ref": "e9"}]}
        )


@pytest.mark.parametrize(
    ("quote", "value", "avoid"),
    [
        ("Please send bullet points.", "bullet points", False),
        ("No emails after 9 pm, please.", "emails after 9 pm", True),
        ("I'd rather not get phone calls.", "phone calls", True),
        ("Don't send me long paragraphs.", "long paragraphs", True),
        ("Slides instead of long documents.", "Slides", False),
        ("Slides instead of long documents.", "long documents", True),
        ("Not urgent, but I like summaries.", "summaries", False),
    ],
)
def test_polarity_follows_a_negation_right_before_the_value(
    quote: str, value: str, avoid: bool
) -> None:
    assert avoids(quote, value) is avoid


def test_a_dot_inside_a_url_does_not_end_the_sentence() -> None:
    text = (
        "Thesis Workshop page: https://lms.example.edu/thesis "
        "The Thesis Workshop lasts 90 minutes. Bring notes."
    )
    chunk = ChunkText(UUID(int=11), "C1", text, 0, 30)
    draft = DraftExtraction.model_validate(
        {
            "document_kind": "personal",
            "entities": [
                {
                    "ref": "e1",
                    "name": "Thesis Workshop",
                    "type": "event",
                    "chunk": "C1",
                    "quote": "Thesis Workshop page",
                }
            ],
        }
    )
    out = add_stated_patterns(draft, [chunk])
    quotes = {c.predicate.value: c.quote for c in out.claims}
    assert quotes["duration_of"].startswith("Thesis Workshop page: https://lms.example.edu/thesis")
    assert quotes["duration_of"].endswith("lasts 90 minutes.")
    assert "Bring notes" not in quotes["url_of"]
