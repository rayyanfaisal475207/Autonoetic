"""Stated email addresses the model missed: a deterministic, precision-first complement.

Small models skip email addresses on documents with many facts. An address is unambiguous
text, and its owner is usually named right before it: "Dr. Imran Qureshi (imran.qureshi@...)"
or "the SE Office at se-office@...". When the model's answer has no ``email_of`` claim for an
address, and exactly one of the model's own person or organization entities is named
immediately before it, this adds that claim, quoting the text from the name to the address.

Nothing else is inferred: an address after "to", "contact" or "forward" is left alone (an
instruction is not a statement of ownership), and the added claim goes through the same
verification as the model's own claims.
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftExtraction
from autonoetic.extraction.verify import ChunkText

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# The owner's name ends right before the address: "Name (" or "Name at ".
_LEAD = re.compile(r"(?:\s*\(|\s+at\s+)$", re.I)
_OWNERS = (EntityType.PERSON, EntityType.ORGANIZATION)
CONFIDENCE = 0.85


def add_stated_emails(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    have = {
        (c.value or "").strip().lower()
        for c in draft.claims
        if c.predicate is Predicate.EMAIL_OF and c.value
    }
    owners = [e for e in draft.entities if e.type in _OWNERS and e.name.strip()]
    added: list[DraftClaim] = []
    for chunk in chunks:
        text = chunk.text
        for match in EMAIL.finditer(text):
            email = match.group(0).rstrip(".")
            if email.lower() in have:
                continue
            before = text[max(0, match.start() - 120) : match.start()]
            lead = _LEAD.search(before)
            if lead is None:
                continue
            named = before[: lead.start()]
            line = named[named.rfind("\n") + 1 :]
            candidates = [e for e in owners if line.lower().endswith(e.name.strip().lower())]
            if len(candidates) != 1:
                continue  # nobody, or more than one entity, could own it
            owner = candidates[0]
            name_start = match.start() - len(before) + len(named) - len(owner.name.strip())
            end = match.start() + len(email)
            if end < len(text) and text[end] == ")":
                end += 1
            added.append(
                DraftClaim(
                    origin="deterministic",
                    subject=owner.ref,
                    predicate=Predicate.EMAIL_OF,
                    value=email,
                    chunk=chunk.label,
                    quote=text[name_start:end],
                    confidence=CONFIDENCE,
                )
            )
            have.add(email.lower())
    if not added:
        return draft
    return draft.model_copy(update={"claims": [*draft.claims, *added][:200]})
