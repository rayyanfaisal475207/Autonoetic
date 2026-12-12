"""How a new fact version relates to an incumbent: the authority ranks and the reason codes
(implementation plan, "Global conflict hierarchy")."""

from uuid import UUID

from autonoetic_contracts.enums import ClaimStability, SourceAuthority
from sqlalchemy.orm import Session

from autonoetic.db.models import FactVersion
from autonoetic.world_state.versions import sources

AUTHORITY_RANK: dict[str, int] = {
    SourceAuthority.USER_CORRECTION.value: 0,
    SourceAuthority.USER_EXPLICIT.value: 1,
    SourceAuthority.AUTHORITATIVE_ISSUER.value: 2,
    SourceAuthority.SYSTEM_OF_RECORD.value: 2,
    SourceAuthority.DIRECT_PARTICIPANT.value: 3,
    SourceAuthority.INFORMAL_THIRD_PARTY.value: 4,
    SourceAuthority.DERIVED_INFERENCE.value: 5,
    SourceAuthority.UNKNOWN.value: 6,
}
CHALLENGE_RANK = AUTHORITY_RANK[SourceAuthority.SYSTEM_OF_RECORD.value]

WINS = {"USER_CONFIRMED", "SAME_SOURCE_NEWER_VERSION", "HIGHER_AUTHORITY", "NEWER_EQUAL_AUTHORITY"}
LOSES_SUPERSEDED = {"OLDER_SOURCE_VERSION", "OLDER_EQUAL_AUTHORITY"}
LOSES_DISPUTED = {"BELOW_USER_CONFIRMED", "LOWER_AUTHORITY"}


def rank(version: FactVersion) -> int:
    return AUTHORITY_RANK.get(version.source_authority, AUTHORITY_RANK["unknown"])


def compare(
    session: Session, new: FactVersion, new_source: tuple[UUID, int], incumbent: FactVersion
) -> str:
    """The reason code for how ``new`` relates to ``incumbent``."""
    new_confirmed = new.verification == "user_confirmed"
    old_confirmed = incumbent.verification == "user_confirmed"
    if new_confirmed:
        return "USER_CONFIRMED"  # the user's newest decision wins, also over an older one
    if old_confirmed:
        # A user correction outranks the evidence available when it was made. Later evidence
        # from an authoritative source reopens the question instead of overriding the user.
        challenged = rank(new) <= CHALLENGE_RANK and new.evidence_time > incumbent.created_at
        return "CORRECTION_CHALLENGED_BY_AUTHORITY" if challenged else "BELOW_USER_CONFIRMED"
    stated_in = sources(session, incumbent.id)
    if stated_in and all(item == new_source[0] for item, _ in stated_in):
        if all(number < new_source[1] for _, number in stated_in):
            return "SAME_SOURCE_NEWER_VERSION"
        if all(number > new_source[1] for _, number in stated_in):
            return "OLDER_SOURCE_VERSION"
    if rank(new) < rank(incumbent):
        return "HIGHER_AUTHORITY"
    if rank(new) > rank(incumbent):
        return "LOWER_AUTHORITY"
    if new.claim_stability == ClaimStability.TIME_SENSITIVE.value:
        return (
            "NEWER_EQUAL_AUTHORITY"
            if new.evidence_time > incumbent.evidence_time
            else "OLDER_EQUAL_AUTHORITY"
        )
    return "UNRESOLVED_CONFLICT"
