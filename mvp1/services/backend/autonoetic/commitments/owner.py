"""The owner policy (REQ-4.12-08): an owner is never assigned silently.

``owner_confidence`` comes from extraction: how sure the text makes the owner (the verifier sets
it to 0 when the owner it named is not one of the chunk's entities). Below the threshold, or
with no owner at all, the commitment is ``uncertain`` until the user confirms an owner.

When two sources name different owners for the same commitment and the user has not confirmed
one, the first stays recorded and the commitment becomes uncertain: the disagreement is shown to
the user rather than decided by whichever came last.
"""

from uuid import UUID

# At or above this, the text states the owner clearly enough to show it as the owner. The
# contract leaves the threshold to world-state policy (CommitmentProposal docstring).
OWNER_CONFIDENCE_MIN = 0.7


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
