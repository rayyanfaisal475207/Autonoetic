"""World state (C11–C13): turn verified claims into facts and versions.

The only writer of ``facts`` and ``fact_versions``. Versions are never overwritten; a new value
is a new version, and the older one becomes ``superseded`` or ``disputed`` with a reason code.

The conflict algorithm (implementation plan, "Global conflict hierarchy"); MVP 1 built the
subset below, MVP2 2 the full order (``hierarchy``: authority map, authoritative tags, material
facts, corroboration) and everything after it:

1. Same value as the current (or a disputed) version → attach the evidence (``REINFORCED``).
   A value restated after being superseded, or newly confirmed by the user, is a new version.
2. Against the incumbent (the current version, or the disputed versions when there is none):
   * new one confirmed by the user → it wins (``USER_CONFIRMED``), also over an older decision;
   * incumbent confirmed by the user (a correction), new one not: newer authoritative evidence
     (rank ≤ system of record) reopens the question: the new version is ``pending_verification``,
     the fact ``disputed``, the correction stays current and the user is asked
     (``CORRECTION_CHALLENGED_BY_AUTHORITY``); anything else is ``disputed``
     (``BELOW_USER_CONFIRMED``);
   * all of the incumbent's evidence is an older version of the same document → the newer
     version wins (``SAME_SOURCE_NEWER_VERSION``), and the reverse is ``OLDER_SOURCE_VERSION``;
   * higher authority wins (``HIGHER_AUTHORITY``), lower is ``disputed`` (``LOWER_AUTHORITY``);
   * equal authority: for time-sensitive claims the newer evidence wins
     (``NEWER_EQUAL_AUTHORITY``, or ``OLDER_EQUAL_AUTHORITY`` for the older one); for stable
     claims both become ``disputed`` and the fact has no current version
     (``UNRESOLVED_CONFLICT``: ask the user).

Transitions (MVP1 5): ``apply_correction`` (the user's value, ``USER_CORRECTION``),
``supersede_missing`` (a fact not restated in a document's new version stops being current,
``MISSING_FROM_NEW_VERSION``), ``reselect_current`` (after a deletion or retirement, the best
version still stated becomes current) and ``delete_fact`` (content removed, claim-key
tombstone so the claim is not learned again).

Modules:

* ``versions``: the claim input, value identity, validity, evidence links and fact events;
* ``hierarchy``: authority ranks and the reason code for a new version against an incumbent;
* ``claims``: ``apply_claim``;
* ``transitions``: re-selection, retirement, correction and deletion;
* ``authority`` (MVP2 2): the versioned authority map and the authoritative tag;
* ``conflicts`` (MVP2 2): conflict groups, opened and resolved;
* ``corrections`` (MVP2 2): undo a correction within 10 minutes;
* ``dependents`` (MVP2 2): re-evaluators run on every change of a fact's current value.
"""

from autonoetic.world_state.claims import ClaimSuppressedError, apply_claim
from autonoetic.world_state.hierarchy import AUTHORITY_RANK, CHALLENGE_RANK
from autonoetic.world_state.transitions import (
    apply_correction,
    delete_fact,
    recompute_after_removal,
    reselect_current,
    reselect_for_item,
    supersede_missing,
)
from autonoetic.world_state.versions import (
    Applied,
    ClaimInput,
    support_count,
    validity,
    value_hash,
)

__all__ = [
    "AUTHORITY_RANK",
    "CHALLENGE_RANK",
    "Applied",
    "ClaimInput",
    "ClaimSuppressedError",
    "apply_claim",
    "apply_correction",
    "delete_fact",
    "recompute_after_removal",
    "reselect_current",
    "reselect_for_item",
    "supersede_missing",
    "support_count",
    "validity",
    "value_hash",
]
