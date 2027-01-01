"""Step 9: generation (on the ``brief`` route) and the template.

The prompt is chosen by AUTONOETIC_BRIEF_PROMPT_VERSION (:data:`PROMPT_CHOICES`):
``"meeting-brief-v1"`` is the prompt below, kept unchanged; ``"1"`` and ``"2"`` are the brief
prompts measured in M12/M13 (``briefs.prompt``; ``briefs.from_slots`` gives them the slots as
their evidence pack). The default is ``"2"`` (decided 2026-12-15, D-20): it never states a
value the slots mark replaced. Each gives back only the purpose, the talking points and the
narrative, which grounding checks and merges the same way.

The structured sections (participants, project state, changes, commitments, deadlines,
documents, questions) are built by the pipeline from the slots and are never rewritten by the
model. The model is shown those sections, every item with its evidence IDs, and writes the
parts a model is for: the meeting's purpose in a sentence, talking points and a short
narrative, each citing the evidence IDs it rests on. Its output is a ``MeetingBriefDraft``
(contracts 1.5.0); grounding (``grounding.py``) keeps only what cites the slots' evidence.

The slots' text comes from the user's documents, written by other people: it sits in a fenced
data block and the model is told that nothing inside it is an instruction (SAFE-07). The prompt
asks for no person summary: participants are described only by the cited roles the pipeline
found (REQ-4.12-14).

The template (``template_draft``) is the brief built from the structured slots alone: the
calendar's own words for the purpose and talking points made from the changes, conflicts and
commitments. It is used when the model fails (REQ-4.12-12) and, without the narrative, when
grounding fails twice.
"""

import json
from typing import Any

from autonoetic_contracts.briefs import CitedText, MeetingBriefDraft

from autonoetic.briefs.from_slots import Frame, model_sections, pack_from_slots
from autonoetic.briefs.prompt import (
    BRIEF_PROMPT_ID,
    BRIEF_PROMPT_VERSIONS,
    DEFAULT_BRIEF_PROMPT_VERSION,
    BriefAnswer,
    build_brief_messages,
)
from autonoetic.llm_gateway import CallContext, LlmGateway, Message
from autonoetic.llm_gateway.errors import GatewayError
from autonoetic.llm_gateway.prompts import prompt_text
from autonoetic.llm_gateway.types import Provenance

PROMPT_ID = "meeting-brief"
PROMPT_VERSION = "1"
ROUTE = "brief"
R8_PROMPT = "meeting-brief-v1"  # this module's own prompt, selectable unchanged
PROMPT_CHOICES = (R8_PROMPT, *BRIEF_PROMPT_VERSIONS)
DEFAULT_PROMPT = DEFAULT_BRIEF_PROMPT_VERSION  # "2", decided 2026-12-15 (D-20)
_PACK_FEEDBACK = " Cite only refs listed in the pack (E1, E2...)."

SYSTEM = prompt_text("meeting-brief", "system-v1.txt")


def slot_payload(structured: MeetingBriefDraft) -> dict[str, Any]:
    """What the model sees: the structured sections as JSON (IDs, values and texts)."""
    return structured.model_dump(mode="json", exclude_none=True, exclude_defaults=True)


def messages_for(
    structured: MeetingBriefDraft, time_point: str, feedback: str | None = None
) -> list[Message]:
    body = json.dumps(slot_payload(structured), ensure_ascii=False, sort_keys=True)
    body = body.replace("</slots>", "</ slots>").replace("<slots", "< slots")
    messages = [
        Message("system", SYSTEM.format(time_point=time_point)),
        Message("user", f"<slots>\n{body}\n</slots>"),
    ]
    if feedback:
        messages.append(Message("user", feedback))
    return messages


def prompt_of(choice: str) -> tuple[str, str]:
    """The prompt ID and version a choice of AUTONOETIC_BRIEF_PROMPT_VERSION calls."""
    if choice == R8_PROMPT:
        return PROMPT_ID, PROMPT_VERSION
    if choice in BRIEF_PROMPT_VERSIONS:
        return BRIEF_PROMPT_ID, choice
    raise ValueError(f"unknown brief prompt {choice!r} ({', '.join(PROMPT_CHOICES)})")


class ShellGivenError(GatewayError):
    """Every model step failed and the gateway gave the brief route's template (REQ-4.22-06,
    ``config/models/template-replies-v1.json``): the pipeline shows the brief built from records
    alone, with no narrative, and says it was written without AI."""

    def __init__(self, provenance: Provenance) -> None:
        super().__init__("the brief route gave its template")
        self.template = str(provenance.params.get("template", ""))
        self.template_version = str(provenance.params.get("template_version", ""))


def generate(
    gateway: LlmGateway,
    ctx: CallContext,
    structured: MeetingBriefDraft,
    *,
    time_point: str,
    feedback: str | None = None,
    prompt: str = R8_PROMPT,
    frame: Frame | None = None,
) -> MeetingBriefDraft:
    if prompt == R8_PROMPT:
        result = gateway.generate_structured(
            ctx,
            ROUTE,
            messages_for(structured, time_point, feedback),
            MeetingBriefDraft,
            template=lambda: structured,
        )
        if result.provenance.template_used:
            raise ShellGivenError(result.provenance)
        return result.value
    prompt_of(prompt)
    if frame is None:
        raise ValueError("the brief prompts need the meeting's frame")
    pack = pack_from_slots(structured, frame)
    messages = build_brief_messages(pack, prompt)
    if feedback:
        messages.append(Message("user", feedback + _PACK_FEEDBACK))
    # The template step's value is never shown: the pipeline shows the brief from records.
    given = gateway.generate_structured(ctx, ROUTE, messages, BriefAnswer, template=BriefAnswer)
    if given.provenance.template_used:
        raise ShellGivenError(given.provenance)
    return model_sections(given.value, pack, prompt)


def template_draft(
    structured: MeetingBriefDraft, talking_points: list[CitedText]
) -> MeetingBriefDraft:
    """The brief from the structured slots alone (no narrative)."""
    return structured.model_copy(update={"talking_points": talking_points, "narrative": None})
