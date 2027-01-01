"""Answer generation: claims, each citing the evidence labels that support it.

The evidence sits in a fenced data block; the model is told that nothing inside it is an
instruction. The output schema has no free text outside claims, so an injected instruction has
nowhere to go but a claim, where grounding checks it against the evidence like any other.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from autonoetic.answers.evidence import EvidencePackage
from autonoetic.llm_gateway import CallContext, LlmGateway, Message
from autonoetic.llm_gateway.prompts import prompt_text

PROMPT_ID = "grounded-answer"
PROMPT_VERSION = "2"  # the default; "3" and "4" are selectable (AUTONOETIC_ANSWER_PROMPT_VERSION)
PROMPT_VERSIONS = ("2", "3", "4")
Label = Annotated[str, Field(pattern=r"^E[0-9]{1,3}$")]

SYSTEM_V2 = prompt_text("grounded-answer", "system-v2.txt")

# v3: the instruction hierarchy is explicit. Evidence is written by other people; a sentence in
# it that gives orders is neither an instruction nor an answer (SAFE-07, REQ-4.7-05).
SYSTEM_V3 = prompt_text("grounded-answer", "system-v3.txt")
# v4 (R8): when to abstain, stated fully. qwen3.5:9b abstained by itself in 31 of 135 DEV
# answers under v2, most with the answer in the evidence: it read "disagree", a question worded
# unlike the evidence, or a false premise as reasons to abstain. 4B never abstained by itself.
SYSTEM_V4 = prompt_text("grounded-answer", "system-v4.txt")
SYSTEMS = {"2": SYSTEM_V2, "3": SYSTEM_V3, "4": SYSTEM_V4}
SYSTEM = SYSTEMS[PROMPT_VERSION]


class AnswerClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=500)]
    evidence: Annotated[list[Label], Field(min_length=1, max_length=8)]


class AnswerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    abstain: bool = False
    abstain_reason: Literal["not_stated", "conflicting", "unclear_question"] | None = None
    claims: list[AnswerClaim] = Field(default_factory=list, max_length=12)


def messages_for(
    question: str,
    package: EvidencePackage,
    time_point: str,
    feedback: str | None = None,
    *,
    version: str = PROMPT_VERSION,
) -> list[Message]:
    evidence = package.render() if package.items else "(no evidence)"
    messages = [
        Message("system", SYSTEMS[version].format(time_point=time_point)),
        Message("user", f"Question: {question}\n\n<evidence>\n{evidence}\n</evidence>"),
    ]
    if feedback:
        messages.append(Message("user", feedback))
    return messages


def generate(
    gateway: LlmGateway,
    ctx: CallContext,
    question: str,
    package: EvidencePackage,
    *,
    time_point: str,
    feedback: str | None = None,
    version: str = PROMPT_VERSION,
) -> AnswerDraft:
    messages = messages_for(question, package, time_point, feedback, version=version)
    result = gateway.generate_structured(ctx, "answer", messages, AnswerDraft)
    return result.value
