"""How a new fact version relates to an incumbent: the authority ranks and the reason codes
(implementation plan, "Global conflict hierarchy"; REQ-4.7-09).

The order, first level that decides wins, each decision recording its reason code:

1. the user's correction or confirmation (``USER_CONFIRMED``); a confirmed value is never
   replaced by evidence: lower evidence stays below it (``BELOW_USER_CONFIRMED``) and newer
   evidence from an issuer or system of record reopens the question for the user
   (``CORRECTION_CHALLENGED_BY_AUTHORITY``). Lower evidence against a material fact (pinned,
   an upcoming date, or a pending suggestion built on it) is ``BELOW_USER_CONFIRMED`` and is
   put to the user; against anything else it is ``BELOW_USER_CONFIRMED_MINOR``;
2. a newer version of the same source document (``SAME_SOURCE_NEWER_VERSION``); when the
   incumbent is also stated elsewhere, the document's older versions stop counting for it and
   level 3 compares with its other sources only;
3. authority rank from the authority map (``HIGHER_AUTHORITY`` / ``LOWER_AUTHORITY``);
4. at equal rank, a source the user tagged authoritative (``AUTHORITATIVE_TAG`` /
   ``BELOW_AUTHORITATIVE_TAG``);
5. at equal rank, newer evidence, for time-sensitive claims only (``NEWER_EQUAL_AUTHORITY`` /
   ``OLDER_EQUAL_AUTHORITY``);
6. at equal rank, independent corroboration: two or more independent origins, and more than
   every rival (``INDEPENDENT_CORROBORATION``; decided when versions are re-selected, because a
   single new claim has one origin);
7. otherwise the values stay disputed and the user resolves a conflict card
   (``UNRESOLVED_CONFLICT``). Older or derived evidence never silently overwrites.
"""

from uuid import UUID

from autonoetic_contracts.enums import ClaimStability, SourceAuthority
from sqlalchemy import text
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

WINS = {
    "USER_CONFIRMED",
    "SAME_SOURCE_NEWER_VERSION",
    "HIGHER_AUTHORITY",
    "AUTHORITATIVE_TAG",
    "NEWER_EQUAL_AUTHORITY",
}
LOSES_SUPERSEDED = {"OLDER_SOURCE_VERSION", "OLDER_EQUAL_AUTHORITY"}
LOSES_DISPUTED = {
    "BELOW_USER_CONFIRMED",
    "BELOW_USER_CONFIRMED_MINOR",
    "LOWER_AUTHORITY",
    "BELOW_AUTHORITATIVE_TAG",
}
CORROBORATION_MIN = 2  # independent origins needed before corroboration decides


def rank(version: FactVersion) -> int:
    return AUTHORITY_RANK.get(version.source_authority, AUTHORITY_RANK["unknown"])


def rank_besides(session: Session, version_id: UUID, newer: tuple[UUID, int]) -> int | None:
    """The best rank among a version's supporting evidence, leaving out older versions of the
    item ``newer`` is a later version of; None when nothing else supports it."""
    authorities = session.execute(
        text(
            "SELECT e.source_authority FROM fact_version_evidence fe"
            " JOIN evidence e ON e.id = fe.evidence_id"
            " JOIN document_versions d ON d.id = e.document_version_id"
            " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
            " AND NOT (e.source_item_id = :item AND d.version_no < :n)"
        ),
        {"v": version_id, "item": newer[0], "n": newer[1]},
    ).scalars()
    ranks = [AUTHORITY_RANK.get(a, AUTHORITY_RANK["unknown"]) for a in authorities]
    return min(ranks) if ranks else None


def tagged(session: Session, version_id: UUID) -> bool:
    """Stated by a source the user tagged authoritative: an upload tag or a Drive file tag
    (REQ-4.3-17)."""
    return bool(
        session.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM fact_version_evidence fe"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " LEFT JOIN drive_files d ON d.source_id = i.source_id"
                " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                " AND (i.authority_tag = 'authoritative' OR d.authority_tag = 'authoritative'))"
            ),
            {"v": version_id},
        ).scalar_one()
    )


def corroboration_leader(versions: list[FactVersion]) -> FactVersion | None:
    """The version that independent corroboration decides for among equal rivals: at least
    ``CORROBORATION_MIN`` independent origins and strictly more than every other value."""
    if len({v.value_hash for v in versions}) < 2:
        return None
    ordered = sorted(versions, key=lambda v: -v.independent_support_count)
    best = ordered[0]
    rivals = [v for v in ordered if v.value_hash != best.value_hash]
    if best.independent_support_count < CORROBORATION_MIN:
        return None
    if all(best.independent_support_count > v.independent_support_count for v in rivals):
        return best
    return None


def compare(
    session: Session,
    new: FactVersion,
    new_source: tuple[UUID, int],
    incumbent: FactVersion,
    *,
    new_tagged: bool = False,
) -> str:
    """The reason code for how ``new`` relates to ``incumbent`` (``new_tagged``: the new claim
    comes from a source tagged authoritative)."""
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
    held = rank(incumbent)
    if any(item == new_source[0] and number < new_source[1] for item, number in stated_in):
        # The new version of a document replaces what its older versions said: only the
        # incumbent's other sources still speak for it (a syllabus update beats the value an
        # email repeated from the old syllabus by authority, not by recency or a dispute).
        besides = rank_besides(session, incumbent.id, new_source)
        held = held if besides is None else besides
    if rank(new) < held:
        return "HIGHER_AUTHORITY"
    if rank(new) > held:
        return "LOWER_AUTHORITY"
    incumbent_tagged = tagged(session, incumbent.id)
    if new_tagged != incumbent_tagged:
        return "AUTHORITATIVE_TAG" if new_tagged else "BELOW_AUTHORITATIVE_TAG"
    if new.claim_stability == ClaimStability.TIME_SENSITIVE.value:
        return (
            "NEWER_EQUAL_AUTHORITY"
            if new.evidence_time > incumbent.evidence_time
            else "OLDER_EQUAL_AUTHORITY"
        )
    return "UNRESOLVED_CONFLICT"
