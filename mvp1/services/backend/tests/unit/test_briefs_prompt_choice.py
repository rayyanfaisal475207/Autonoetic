"""R8's brief prompt choice (MVP2 8, M13): AUTONOETIC_BRIEF_PROMPT_VERSION picks R8's own
``meeting-brief`` v1 or the brief prompts v1/v2 (``briefs.prompt``, wired into R8 2026-12-15);
v2 is the default (D-20). R8's slots become the prompts' evidence pack (``briefs.from_slots``),
and only the purpose, talking points and narrative go back to R8's grounding."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from autonoetic_contracts.briefs import (
    BriefChange,
    BriefCommitment,
    BriefDeadline,
    BriefParticipant,
    BriefQuestion,
    ChangeKind,
    CitedText,
    MeetingBriefDraft,
    QuestionReason,
)
from autonoetic_contracts.extraction import TemporalPrecision
from pydantic import ValidationError

from autonoetic.agents.limits import RunMode
from autonoetic.briefs.context import EvidenceIndex, EvidenceRef
from autonoetic.briefs.from_slots import Frame, model_sections, pack_from_slots, unknown_evidence
from autonoetic.briefs.generate import (
    DEFAULT_PROMPT,
    PROMPT_CHOICES,
    R8_PROMPT,
    generate,
    prompt_of,
)
from autonoetic.briefs.grounding import unsupported
from autonoetic.briefs.pipeline import brief_config
from autonoetic.briefs.prompt import AnswerText, BriefAnswer
from autonoetic.briefs.scripted import ScriptedBriefModel
from autonoetic.clock import SimulatedClock
from autonoetic.config.settings import Settings
from autonoetic.llm_gateway import DEFAULT_ROUTES, CallContext, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter

NOW = datetime(2026, 12, 13, 9, tzinfo=UTC)
SARA = UUID(int=101)
E = [UUID(int=i) for i in range(1, 9)]  # evidence IDs the slots found
BEFORE, AFTER = UUID(int=201), UUID(int=202)
FRAME = Frame("StudySync review", NOW, "Asia/Karachi", NOW, "StudySync")


def _slots() -> tuple[MeetingBriefDraft, EvidenceIndex]:
    index = EvidenceIndex()
    for ref in E:
        index.add(EvidenceRef("fact_version", ref, None, None))
    draft = MeetingBriefDraft(
        meeting_purpose=CitedText(text="StudySync review", evidence_ids=[E[0]]),
        participants=[
            BriefParticipant(
                entity_id=SARA,
                display_name="Sara Ahmed",
                role_context="works on StudySync",
                identity_confidence=0.95,
                evidence_ids=[E[1]],
            )
        ],
        changes_since_last=[
            BriefChange(
                change_kind=ChangeKind.FACT_VERSION,
                description="Go-live date changed: 5 March → 12 March",
                before_version_id=BEFORE,
                after_version_id=AFTER,
                changed_at=NOW,
                evidence_ids=[E[2], E[3]],
            )
        ],
        commitments=[
            BriefCommitment(
                owner_entity_id=SARA,
                action="send the test plan",
                evidence_ids=[E[4]],
            )
        ],
        deadlines=[
            BriefDeadline(
                subject="Go-live",
                due=datetime(2026, 3, 12, tzinfo=UTC).date(),
                precision=TemporalPrecision.DATE,
                evidence_ids=[E[3]],
            )
        ],
        questions=[
            BriefQuestion(
                text="Which demo room is current: “Lab 2” or “Room 4”?",
                reason=QuestionReason.CONFLICT,
                evidence_ids=[E[5], E[6]],
            )
        ],
    )
    return draft, index


def test_the_setting_chooses_each_brief_prompt_and_v2_is_the_default() -> None:
    assert Settings(_env_file=None).brief_prompt_version == "2"  # type: ignore[call-arg]
    assert DEFAULT_PROMPT == "2"
    assert PROMPT_CHOICES == ("meeting-brief-v1", "1", "2")
    for choice in PROMPT_CHOICES:
        chosen = Settings(_env_file=None, brief_prompt_version=choice)  # type: ignore[call-arg]
        assert chosen.brief_prompt_version == choice
    with pytest.raises(ValidationError):
        Settings(_env_file=None, brief_prompt_version="3")  # type: ignore[call-arg]
    assert prompt_of(R8_PROMPT) == ("meeting-brief", "1")
    assert prompt_of("1") == ("brief", "1") and prompt_of("2") == ("brief", "2")
    # The run's configuration records the prompt it called; R8's own is recorded as before.
    recorded = {c: brief_config(RunMode.INTERACTIVE, c)[1]["prompt"] for c in PROMPT_CHOICES}
    assert recorded["meeting-brief-v1"] == {"id": "meeting-brief", "version": "1", "route": "brief"}
    assert recorded["2"] == {"id": "brief", "version": "2", "route": "brief"}
    assert brief_config(RunMode.INTERACTIVE) == brief_config(RunMode.INTERACTIVE, R8_PROMPT)
    assert len({brief_config(RunMode.INTERACTIVE, c)[0] for c in PROMPT_CHOICES}) == 3


@pytest.mark.parametrize("choice", PROMPT_CHOICES)
def test_generate_sends_the_chosen_prompt_and_returns_only_what_grounding_takes(
    choice: str,
) -> None:
    structured, index = _slots()
    stub = StubAdapter(responder=ScriptedBriefModel())
    gateway = LlmGateway(adapters={"stub": stub}, routes=DEFAULT_ROUTES, clock=SimulatedClock(NOW))
    prompt_id, version = prompt_of(choice)
    ctx = CallContext.synthetic(purpose="brief", prompt_id=prompt_id, prompt_version=version)
    draft = generate(
        gateway, ctx, structured, time_point=NOW.isoformat(), prompt=choice, frame=FRAME
    )
    sent = stub.requests[0][1]
    system = "\n".join(m.content for m in sent if m.role == "system")
    user = next(m.content for m in sent if m.role == "user")
    if choice == R8_PROMPT:
        assert user.startswith("<slots>")
    else:
        assert user.startswith("<brief-input>") and "<slots>" not in user
        assert ("never write it anywhere in the brief" in system) is (choice == "2")
        # Only the sections a model writes: grounding keeps the slots' own for the rest.
        assert draft.participants == [] and draft.changes_since_last == []
        assert draft.commitments == [] and draft.deadlines == [] and draft.questions == []
    assert draft.meeting_purpose is not None and draft.talking_points
    assert unsupported(draft, structured, index) == []


def test_the_slots_give_brief_v2_the_replaced_value_and_v2_never_states_it() -> None:
    structured, index = _slots()
    pack = pack_from_slots(structured, FRAME)
    change = pack.changes[0]
    assert (change.label, change.before, change.after) == ("Go-live date", "5 March", "12 March")
    assert [f.value for f in pack.facts if not f.current] == ["5 March"]
    assert [v.value for v in pack.conflicts[0].values] == ["Lab 2", "Room 4"]
    assert pack.people[0].name == "Sara Ahmed" and pack.commitments[0].owner == pack.people[0]
    answer = BriefAnswer(
        talking_points=[
            AnswerText(text="Go-live moved from 5 March.", refs=[change.ref]),
            AnswerText(text="Go-live is now 12 March.", refs=[change.ref]),
        ]
    )
    v1, v2 = model_sections(answer, pack, "1"), model_sections(answer, pack, "2")
    assert [t.text for t in v1.talking_points] == [t.text for t in answer.talking_points]
    assert [t.text for t in v2.talking_points] == ["Go-live is now 12 March."]
    assert unsupported(v2, structured, index) == []


def test_a_ref_the_pack_lacks_reaches_r8s_grounding_and_a_person_ref_is_dropped() -> None:
    structured, index = _slots()
    pack = pack_from_slots(structured, FRAME)
    answer = BriefAnswer(
        talking_points=[
            AnswerText(text="Discuss the budget overrun", refs=["E999"]),
            AnswerText(text="Sara sends the test plan", refs=["P1", pack.commitments[0].ref]),
        ]
    )
    draft = model_sections(answer, pack, "2")
    assert draft.talking_points[0].evidence_ids == [unknown_evidence("E999")]
    assert draft.talking_points[1].evidence_ids == [E[4]]
    assert [u.code() for u in unsupported(draft, structured, index)] == ["talking_points:0"]
