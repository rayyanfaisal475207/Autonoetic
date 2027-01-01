"""Commitment extraction v2 (M11, prompt ``memory-commitments`` v2, REQ-4.12-08).

One more call per batch, after the main answer, that lists only the commitments: what a person
promises, agrees or is assigned to do, with the owner the text names, how clearly it names
them (``owner_confidence``) and the status it states (open, done or cancelled). Its answer
replaces the main answer's commitments and adds nothing else; the main call's prompt and schema
stay MVP 1's, so no claim, date or entity of the main answer changes (a rewrite of the main
prompt's commitment rule cost 0.11 claim F1 on DEV documents, Z2).

``uncertain`` is never proposed: R7's owner policy sets it, as a flag beside the status, when
there is no owner or the owner confidence is below its threshold
(``commitments.owner.OWNER_CONFIDENCE_MIN``). A failed
call keeps the main answer's commitments.
"""

from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from autonoetic.extraction.draft import DraftCommitmentV2
from autonoetic.extraction.prompt import PromptChunk, _neutralise
from autonoetic.llm_gateway.prompts import prompt_text
from autonoetic.llm_gateway.types import Message

COMMITMENTS_PROMPT_ID = "memory-commitments"
COMMITMENTS_VERSIONS = ("1", "2")  # "1": the main answer's commitments (MVP 1)


class DraftCommitments(BaseModel):
    """The commitment call's answer: the commitments only. Owners are refs of the main
    answer's entities: adding entities here would change how the main answer's claims are
    verified (a subject named by name, the one other party a quote names)."""

    model_config = ConfigDict(extra="forbid")

    commitments: list[DraftCommitmentV2] = Field(default_factory=list, max_length=100)


_SYSTEM = prompt_text("memory-commitments", "system-v2.txt")


def build_commitment_messages(
    *,
    title: str,
    chunks: Sequence[PromptChunk],
    entities: Sequence[tuple[str, str, str]],
    user_name: str,
    anchor: datetime,
    timezone: str,
    provenance: str = "document",
) -> list[Message]:
    """The commitment call's messages. ``entities``: (ref, type, name) the main answer found."""
    known = "\n".join(f"  {ref} ({kind}): {name}" for ref, kind, name in entities) or "  (none)"
    system = _SYSTEM.format(
        entities=known,
        user_name=user_name,
        anchor=anchor.strftime("%A %d %B %Y, %H:%M"),
        timezone=timezone,
    )
    body = "\n\n".join(f"[{c.label}]\n{_neutralise(c.text)}" for c in chunks)
    trust = ' provenance="email" trust="untrusted"' if provenance == "email" else ""
    document = f'<document title="{_neutralise(title)[:200]}"{trust}>\n{body}\n</document>'
    return [Message("system", system), Message("user", document)]


__all__ = [
    "COMMITMENTS_PROMPT_ID",
    "COMMITMENTS_VERSIONS",
    "DraftCommitments",
    "build_commitment_messages",
]
