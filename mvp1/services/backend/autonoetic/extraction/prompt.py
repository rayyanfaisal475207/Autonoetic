"""The extraction prompt (versioned: change ``PROMPT_VERSION`` whenever the wording changes).

Prompt-injection defence: the document sits in a delimited data block, the instructions say
that nothing inside it is an instruction, and the output schema has no field that could carry
an action. A document that contains the closing delimiter has it neutralised.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from autonoetic_contracts.extraction import Predicate

from autonoetic.llm_gateway.prompts import prompt_table, prompt_text
from autonoetic.llm_gateway.types import Message

PROMPT_ID = "memory-extraction"
PROMPT_VERSION = "2"  # the default; AUTONOETIC_EXTRACTION_PROMPT_VERSION selects "3", "4" or "5"
PROMPT_VERSIONS = ("2", "3", "4", "5")

PREDICATE_GUIDE: dict[Predicate, str] = {
    Predicate(k): v for k, v in prompt_table("memory-extraction", "predicates-v2.json").items()
}

# v3 (M9, recall): predicates defined by the cue words people write (the DS2 annotation rules,
# docs/evidence/ds2-coverage.md), what is not a claim, and the value span for each kind.
PREDICATE_GUIDE_V3: dict[Predicate, str] = {
    Predicate(k): v for k, v in prompt_table("memory-extraction", "predicates-v3.json").items()
}

_RULES_V3 = prompt_text("memory-extraction", "rules-v3.txt")

_SYSTEM = prompt_text("memory-extraction", "system.txt")

# v4 (M9): v3 lost what v2 found on DEV: dates next to a weight or a status (exam, milestone
# and work-order dates) and member_of (its "not claims" rule took member lists for attendance
# lists). The recurring-slot rule is narrowed, every stated date of an event, deadline or due
# item is asked for as its own claim, and member lists are named as claims.
_RULES_V4 = prompt_text("memory-extraction", "rules-v4.txt")

# v3: a second made-up example for roles, scope and amounts (it overlaps no evaluation world).
_EXAMPLE_V3 = prompt_text("memory-extraction", "example-v3.txt")


# A made-up example (it overlaps no evaluation world). Braces are literal: appended after format.
_EXAMPLE = prompt_text("memory-extraction", "example.txt")


# The email section (M11, AUTONOETIC_EXTRACTION_EMAIL_SECTION="1"): appended for an email only
# (provenance "email"). An email's document is its subject, a header paragraph (From, To, Cc,
# Date) and the new text of the body (autonoetic.email.document): quoted earlier messages are
# already removed, a forward keeps the copy it carries. The section says who "I" is, that the
# header and the sign-off are not facts, and that a forwarded copy is read once, as stated.
EMAIL_SECTION_ID = "memory-extraction-email"
EMAIL_SECTION_VERSIONS = ("off", "1")

_EMAIL_SECTION_V1 = prompt_text("memory-extraction", "email-section-v1.txt")


# v5 (G3, Gate 4): v2 and a section on changed values. 14 of 26 Z4 conflicts had only one
# source's value stored: a later document that moves a date, a room or a person was read as
# news about the move, not as the new value of the same fact. The section asks for the new value
# as a claim keyed like the old one would be: the course or project as subject, the event or the
# role as qualifier.
_CHANGES_V5 = prompt_text("memory-extraction", "changes-v5.txt")


GLEAN_REQUEST = prompt_text("memory-extraction", "glean-request.txt")


@dataclass(frozen=True)
class PromptChunk:
    label: str
    text: str


def _neutralise(text: str) -> str:
    return text.replace("</document>", "</ document>").replace("<document", "< document")


def build_messages(
    *,
    title: str,
    chunks: Sequence[PromptChunk],
    anchor: datetime,
    timezone: str,
    user_name: str,
    user_email: str | None,
    provenance: str = "document",
    version: str = PROMPT_VERSION,
    email_section: str = "off",
) -> list[Message]:
    """``email_section`` "1" adds the email section to an email's prompt (provenance
    "email"); every other document's prompt is unchanged."""
    guide = PREDICATE_GUIDE_V3 if version in ("3", "4") else PREDICATE_GUIDE
    predicates = "\n".join(f"  - {p.value}: {text}" for p, text in guide.items())
    system = _SYSTEM.format(
        user_name=user_name,
        user_email=f" <{user_email}>" if user_email else "",
        predicates=predicates,
        anchor=anchor.strftime("%A %d %B %Y, %H:%M"),
        timezone=timezone,
    )
    if version in ("3", "4"):
        rules = _RULES_V4 if version == "4" else _RULES_V3
        system += rules + _EXAMPLE + _EXAMPLE_V3
    else:
        system += _EXAMPLE
    if version == "5":
        system += _CHANGES_V5
    if provenance == "email" and email_section == "1":
        system += _EMAIL_SECTION_V1
    body = "\n\n".join(f"[{c.label}]\n{_neutralise(c.text)}" for c in chunks)
    # An email is the most hostile input class: its fence says so (SAFE-07). The template is
    # unchanged for every other document.
    trust = ' provenance="email" trust="untrusted"' if provenance == "email" else ""
    document = f'<document title="{_neutralise(title)[:200]}"{trust}>\n{body}\n</document>'
    return [Message("system", system), Message("user", document)]


# The value pass (M9, AUTONOETIC_EXTRACTION_VALUE_PASS): one more call per batch, after the
# main answer, that asks only for the value predicates small models skip most (topic_of above
# all). Its answer is merged into the main one and verified the same way.
VALUE_PROMPT_ID = "memory-extraction-values"
VALUE_PROMPT_VERSION = "1"
VALUE_PREDICATES = (
    Predicate.TOPIC_OF,
    Predicate.ASSESSMENT_WEIGHT,
    Predicate.EVENT_LOCATION,
    Predicate.PROJECT_STATUS,
    Predicate.MILESTONE_STATUS,
    Predicate.PROJECT_TITLE,
)

_VALUE_SYSTEM = prompt_text("memory-extraction-values", "system-v1.txt")


def build_value_messages(
    *,
    title: str,
    chunks: Sequence[PromptChunk],
    entities: Sequence[tuple[str, str, str]],
    provenance: str = "document",
) -> list[Message]:
    """The value pass's messages. ``entities``: (ref, type, name) the main answer found."""
    guide = PREDICATE_GUIDE_V3
    predicates = "\n".join(f"  - {p.value}: {guide[p]}" for p in VALUE_PREDICATES)
    known = "\n".join(f"  {ref} ({kind}): {name}" for ref, kind, name in entities) or "  (none)"
    system = _VALUE_SYSTEM.format(predicates=predicates, entities=known)
    body = "\n\n".join(f"[{c.label}]\n{_neutralise(c.text)}" for c in chunks)
    trust = ' provenance="email" trust="untrusted"' if provenance == "email" else ""
    document = f'<document title="{_neutralise(title)[:200]}"{trust}>\n{body}\n</document>'
    return [Message("system", system), Message("user", document)]
