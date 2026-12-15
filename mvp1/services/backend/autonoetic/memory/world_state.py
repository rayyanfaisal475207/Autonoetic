"""Moved to :mod:`autonoetic.world_state` (MVP2 2). This module re-exports its public names so
code written against the MVP 1 path keeps working; new code imports the package."""

from autonoetic.world_state import (
    AUTHORITY_RANK,
    CHALLENGE_RANK,
    Applied,
    ClaimInput,
    ClaimSuppressedError,
    apply_claim,
    apply_correction,
    delete_fact,
    recompute_after_removal,
    reselect_current,
    supersede_missing,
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
    "supersede_missing",
    "support_count",
    "validity",
    "value_hash",
]
