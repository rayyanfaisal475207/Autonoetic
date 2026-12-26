"""DS2 extension: extraction gold for email bodies (mvp2/README.md §5.6; E02).

MVP 1's extraction gold (``gold/extraction.jsonl``) covers document versions. MVP 2 adds the
email-specific claims, commitments and dates every fetched message states, with the same rule and
the same ``ExtractionGoldSpan`` format (``derive.transcript_gold``):

* the text is the message's **new text**, what ``autonoetic.email`` keeps after it removes quotes
  and the signature (``from_gmail`` and ``from_eml`` give the same text; ``test_gmail.py``). It is
  written beside the gold as ``mvp2/email_transcripts/<message id>.txt``, so every span resolves
  exactly at its offsets;
* ``doc_id`` is the Gmail message ID and ``version`` is 1 (a message never changes);
* ``span_id`` is ``gmail:<thread>/<message>#<n>``, as a document's is ``<doc>@<version>#<n>``;
* a forward's copied statements are gold in the forward too (the text states them), with the
  original's ledger statement; the forward's header block is not gold ("From … to …" lines);
* only messages the app can ever read are gold: a message that never carries a selected label is
  never fetched (§5.2's newsletters), so it has no extraction gold.

Targets (``EMAIL_SPAN_TARGETS``): claims, commitments and dates in email bodies, at least 60 per
world that had MVP 1 gold and 130 per new world. Entity spans are gold too but don't count.
"""

from typing import Any

from autonoetic_contracts.worlds import ExtractionGoldSpan, GoldSpanKind

from autonoetic_worldgen.derive import transcript_gold
from autonoetic_worldgen.gold_sets import _ever_visible
from autonoetic_worldgen.meetings import World

# Built after MVP 1 (DS4, and M3-19's two validation worlds); the others had MVP 1's DS2 gold.
NEW_WORLDS = ("dev-03", "val-02", "val-03", "val-04")
EMAIL_SPAN_TARGETS = {"existing": 60, "new": 130}  # §5.6 DS2 extension
COUNTED_KINDS = (GoldSpanKind.CLAIM, GoldSpanKind.COMMITMENT, GoldSpanKind.DATE)
TRANSCRIPTS = "mvp2/email_transcripts"


def email_target(world_id: str) -> int:
    return EMAIL_SPAN_TARGETS["new" if world_id in NEW_WORLDS else "existing"]


def email_gold(world: World) -> tuple[list[ExtractionGoldSpan], dict[str, str]]:
    """(gold spans, message ID → new text) for every message the app can ever read."""
    state = world.state()
    spans: list[ExtractionGoldSpan] = []
    texts: dict[str, str] = {}
    for message in world.mailbox.messages:
        if not _ever_visible(state, message.source):
            continue
        texts[message.gmail_id] = message.body.text
        spans += transcript_gold(
            world.bundle,
            message.body.spans,
            message.gmail_id,
            1,
            message.source,
            origin=message.origin_of,
        )
    return spans, texts


def counted(spans: list[ExtractionGoldSpan]) -> int:
    return sum(s.kind in COUNTED_KINDS for s in spans)


def check_email_gold(
    world_id: str, spans: list[ExtractionGoldSpan], texts: dict[str, str]
) -> list[str]:
    """Every span quotes its message's text exactly; IDs are unique; the §5.6 target is met."""
    problems: list[str] = []
    for span in spans:
        text = texts.get(span.doc_id)
        if text is None:
            problems.append(f"email gold {span.span_id}: {span.doc_id} is not a fetched message")
        elif text[span.char_start : span.char_end] != span.quote:
            problems.append(f"email gold {span.span_id}: the quote is not at its offsets")
    ids = [s.span_id for s in spans]
    if len(ids) != len(set(ids)):
        problems.append("email gold: span IDs repeat")
    target = email_target(world_id)
    if counted(spans) < target:
        problems.append(
            f"email gold: {counted(spans)} claim, commitment and date spans, expected {target}"
        )
    return problems


def rows(spans: list[ExtractionGoldSpan]) -> list[dict[str, Any]]:
    return [s.model_dump(mode="json") for s in spans]


__all__ = [
    "COUNTED_KINDS",
    "EMAIL_SPAN_TARGETS",
    "NEW_WORLDS",
    "TRANSCRIPTS",
    "check_email_gold",
    "counted",
    "email_gold",
    "email_target",
    "rows",
]
