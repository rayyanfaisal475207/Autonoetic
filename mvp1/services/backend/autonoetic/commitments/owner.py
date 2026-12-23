"""The owner policy (REQ-4.12-08): an owner is never assigned silently.

``owner_confidence`` comes from extraction: how sure the text makes the owner (the verifier sets
it to 0 when the owner it named is not one of the chunk's entities). Below the threshold, or
with no owner at all, the commitment is ``uncertain`` until the user confirms an owner.

When two sources name different owners for the same commitment and the user has not confirmed
one, the first stays recorded and the commitment becomes uncertain: the disagreement is shown to
the user rather than decided by whichever came last.
"""

import re
from uuid import UUID

# At or above this, the text states the owner clearly enough to show it as the owner. The
# contract leaves the threshold to world-state policy (CommitmentProposal docstring).
OWNER_CONFIDENCE_MIN = 0.7

# The owner confidence kept when the commitment's own words name nobody (G4): below the
# threshold, so the commitment is uncertain until the user confirms an owner.
UNNAMED_OWNER_CONFIDENCE = 0.5

# An item on the user's own list (a ``personal`` document: their notes, plans or to-do list) that
# names no owner is the user's: "Book a library study room" on their to-do list (G4; DEV-01..03
# todo-list). At the threshold, so it shows as theirs; like every commitment it waits for the
# user's confirmation.
OWN_LIST_CONFIDENCE = 0.75
_GROUP = re.compile(
    r"\b(we|we'll|we're|us|our|team|group|everyone|everybody|someone|somebody|anyone|they|"
    r"they'll|he|she|he'll|she'll)\b",
    re.I,
)


def own_list_item(quote: str) -> bool:
    """Whether an ownerless commitment in the user's own document reads as the user's own: it
    names no group, nobody else as the one who acts, and no indefinite someone."""
    return not _GROUP.search(quote)


def begins_with(quote: str, name: str) -> bool:
    """Whether the item begins with the person ("Ali: finish the backend", "Dr. Malik to sign"),
    titles and list markers aside: then they are the one who acts."""
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]*", quote)]
    names = _words(name) - _TITLES
    while words and words[0] in _TITLES:
        words.pop(0)
    return bool(words) and words[0] in names


# In an email, "I will …" is the sender's promise (G4: DEV-01 "I will run the coverage report",
# sent by Maryam, was stored as the user's).
_SPEAKER_FIRST = re.compile(r"^\W*(i|i'll|i'm|i've|i'd)\b", re.I)


def speaker_promise(quote: str) -> bool:
    """Whether the commitment's own words begin with the speaker: "I will send it"."""
    return bool(_SPEAKER_FIRST.match(quote))


_TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "professor", "sir", "madam", "engr"}
# A first-person singular speaker or an addressee: the text names who acts, though not by name
# (the sender of "I'll send it", the reader of "Could you book it?").
_PERSONAL = re.compile(r"\b(i|i'm|i'll|i've|i'd|me|my|mine|myself|you|your|you'll)\b", re.I)


def _words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]*", text)}


def owner_named(quote: str, owner_name: str) -> bool:
    """Whether the commitment's own words say who acts (REQ-4.12-08: never silently).

    True when a word of the owner's name (not a title) is in the quote, or the quote speaks in
    the first person singular or to an addressee. "Someone should book the room", "We'll update
    the README" and "The team will demo it" name nobody, however sure the model is."""
    if _PERSONAL.search(quote):
        return True
    name = {w for w in _words(owner_name) if w not in _TITLES and len(w) > 1}
    return bool(name & _words(quote))


def owner_uncertain(owner_entity_id: UUID | None, owner_confidence: float) -> bool:
    return owner_entity_id is None or owner_confidence < OWNER_CONFIDENCE_MIN


def merged_owner(
    *,
    current_owner: UUID | None,
    current_confidence: float,
    current_uncertain: bool,
    owner_confirmed: bool,
    proposed_owner: UUID | None,
    proposed_confidence: float,
) -> tuple[UUID | None, float, bool]:
    """The owner, its confidence and ``uncertain`` after the same commitment is seen again."""
    if owner_confirmed or proposed_owner is None:
        return current_owner, current_confidence, current_uncertain
    if current_owner is None:
        return (
            proposed_owner,
            proposed_confidence,
            owner_uncertain(proposed_owner, proposed_confidence),
        )
    if proposed_owner != current_owner:
        return current_owner, current_confidence, True  # the sources disagree: ask the user
    confidence = max(current_confidence, proposed_confidence)
    # Uncertain with a confident owner means another source named someone else: a restatement
    # of either side does not settle that.
    disputed = current_uncertain and current_confidence >= OWNER_CONFIDENCE_MIN
    return current_owner, confidence, disputed or owner_uncertain(current_owner, confidence)
