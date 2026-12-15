"""M11 email section of the extraction prompt (AUTONOETIC_EXTRACTION_EMAIL_SECTION)."""

from datetime import UTC, datetime
from uuid import UUID

from autonoetic_contracts.extraction import Predicate

from autonoetic.clock import SimulatedClock
from autonoetic.config.settings import Settings
from autonoetic.extraction.commitment_dates import add_commitment_dates
from autonoetic.extraction.draft import DraftClaim, DraftExtraction
from autonoetic.extraction.engine import ExtractionInput, extract, finish_batch
from autonoetic.extraction.prompt import EMAIL_SECTION_ID, PromptChunk, build_messages
from autonoetic.extraction.service import extraction_config
from autonoetic.extraction.verify import ChunkText
from autonoetic.llm_gateway import DEFAULT_ROUTES, CallContext, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter

ANCHOR = datetime(2026, 2, 27, 6, 0, tzinfo=UTC)
TZ = "Asia/Karachi"
EMAIL = (
    "Your internship paperwork\n\n"
    "From: Fatima Noor <fatima.noor@nexalabs.example.com>\n"
    "To: Hira Siddiqui <hira.siddiqui@student.example.edu>\n"
    "Date: 2026-02-27 06:00 UTC\n\n"
    "Hi Hira,\n\nI will email the internship contract by Friday 6 March.\n\nBest,\nF. Noor"
)
MARK = "This document is an email."


def _system(provenance: str, email_section: str) -> str:
    return build_messages(
        title="Your internship paperwork",
        chunks=[PromptChunk("C1", EMAIL)],
        anchor=ANCHOR,
        timezone=TZ,
        user_name="Hira Siddiqui",
        user_email="hira.siddiqui@student.example.edu",
        provenance=provenance,
        email_section=email_section,
    )[0].content


def test_the_email_section_is_added_for_an_email_only_and_off_is_unchanged() -> None:
    before = build_messages(
        title="Your internship paperwork",
        chunks=[PromptChunk("C1", EMAIL)],
        anchor=ANCHOR,
        timezone=TZ,
        user_name="Hira Siddiqui",
        user_email="hira.siddiqui@student.example.edu",
        provenance="email",
    )[0].content
    assert _system("email", "off") == before and MARK not in before
    on = _system("email", "1")
    assert on.startswith(before) and MARK in on
    assert '"I", "me" and "my" mean the sender on the From line' in on
    assert "Forwarded message" in on and 'starts with ">"' in on
    # A document's prompt never changes with the setting.
    assert _system("document", "1") == _system("document", "off")


def _input(provenance: str) -> ExtractionInput:
    chunk = ChunkText(UUID(int=1), "C1", EMAIL, 0, 60)
    return ExtractionInput(
        "Your internship paperwork",
        [chunk],
        ANCHOR,
        TZ,
        "Hira Siddiqui",
        "hira.siddiqui@student.example.edu",
        provenance=provenance,
    )


def test_extract_sends_the_email_section_when_it_is_on() -> None:
    stub = StubAdapter()
    gateway = LlmGateway(
        adapters={"stub": stub}, routes=DEFAULT_ROUTES, clock=SimulatedClock(ANCHOR)
    )
    ctx = CallContext.synthetic(
        purpose="extraction", prompt_id="memory-extraction", prompt_version="2"
    )
    extract(gateway, ctx, _input("email"), gleaning=0, email_section="1")
    extract(gateway, ctx, _input("email"), gleaning=0)
    extract(gateway, ctx, _input("document"), gleaning=0, email_section="1")
    systems = [msgs[1].content for _, msgs, _ in stub.requests]
    assert [MARK in s for s in systems] == [True, False, False]


def test_the_email_section_is_recorded_in_the_run_configuration_only_when_used() -> None:
    off_version, off = extraction_config("ollama/qwen3.5:4b")
    assert extraction_config("ollama/qwen3.5:4b", email_section="off")[0] == off_version
    on_version, on = extraction_config("ollama/qwen3.5:4b", email_section="1")
    assert EMAIL_SECTION_ID not in off["prompts"] and on["prompts"][EMAIL_SECTION_ID] == "1"
    assert on_version != off_version


def test_the_email_section_is_off_by_default() -> None:
    assert Settings(_env_file=None).extraction_email_section == "off"  # type: ignore[call-arg]


def _draft(**kw: object) -> DraftExtraction:
    return DraftExtraction.model_validate(
        {
            "document_kind": "participant",
            "entities": [
                {
                    "ref": "e1",
                    "name": "F. Noor",
                    "type": "person",
                    "chunk": "C1",
                    "quote": "F. Noor",
                }
            ],
            **kw,
        }
    )


COMMITMENT = {
    "description": "email the internship contract",
    "owner": "e1",
    "due_text": "Friday 6 March",
    "due_iso": "2026-03-06",
    "chunk": "C1",
    "quote": "I will email the internship contract by Friday 6 March.",
    "confidence": 0.9,
    "owner_confidence": 1.0,
}


def test_a_commitments_due_date_becomes_a_due_date_claim_once() -> None:
    added = add_commitment_dates(_draft(commitments=[COMMITMENT]))
    (claim,) = added.claims
    assert claim.predicate is Predicate.DUE_DATE and claim.subject == "e1"
    assert claim.date_text == "Friday 6 March" and claim.quote == COMMITMENT["quote"]
    # A claim that already gives the date there, no owner, or a date outside the quote: none.
    stated = {
        "subject": "e1",
        "predicate": "has_deadline",
        "date_text": "Friday 6 March",
        "chunk": "C1",
        "quote": "I will email the internship contract by Friday 6 March",
        "confidence": 0.9,
    }
    assert add_commitment_dates(_draft(commitments=[COMMITMENT], claims=[stated])).claims == [
        DraftClaim.model_validate(stated)
    ]
    assert add_commitment_dates(_draft(commitments=[{**COMMITMENT, "owner": None}])).claims == []
    elsewhere = {**COMMITMENT, "due_text": "Monday 9 March"}
    assert add_commitment_dates(_draft(commitments=[elsewhere])).claims == []


def test_the_due_date_claim_is_added_for_an_email_with_the_section_on_only() -> None:
    chunk = ChunkText(UUID(int=1), "C1", EMAIL, 0, 60)
    draft = _draft(commitments=[COMMITMENT])
    draft = draft.model_copy(
        update={
            "entities": [
                draft.entities[0].model_copy(update={"quote": "Best,\nF. Noor"}),
            ]
        }
    )

    def dates(provenance: str, section: str) -> list[str]:
        checked = finish_batch(draft, [chunk], _input(provenance), email_section=section)
        return [c.value_display for c in checked.claims]

    assert dates("email", "1") == ["Friday 6 March"]
    assert dates("email", "off") == [] and dates("document", "1") == []
