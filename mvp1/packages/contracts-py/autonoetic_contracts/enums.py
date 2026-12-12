"""Shared enums (implementation plan, "Shared enums").

These dimensions are independent and must not be collapsed into one status or confidence field.
"""

from enum import StrEnum


class ClaimStatus(StrEnum):
    PENDING_VERIFICATION = "pending_verification"
    CURRENT = "current"
    DISPUTED = "disputed"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


class ClaimStability(StrEnum):
    BEHAVIOURAL = "behavioural"
    TIME_SENSITIVE = "time_sensitive"
    STABLE = "stable"


class Verification(StrEnum):
    UNVERIFIED = "unverified"
    SOURCE_VERIFIED = "source_verified"
    USER_CONFIRMED = "user_confirmed"


class RetentionTier(StrEnum):
    TEMPORARY = "temporary"
    POSSIBLE_INTEREST = "possible_interest"
    DURABLE = "durable"


class InfoType(StrEnum):
    OBSERVATION = "observation"
    ASSERTED_FACT = "asserted_fact"
    INFERENCE = "inference"
    PREFERENCE = "preference"
    PREDICTION = "prediction"


class SourceAuthority(StrEnum):
    USER_CORRECTION = "user_correction"
    USER_EXPLICIT = "user_explicit"
    AUTHORITATIVE_ISSUER = "authoritative_issuer"
    SYSTEM_OF_RECORD = "system_of_record"
    DIRECT_PARTICIPANT = "direct_participant"
    INFORMAL_THIRD_PARTY = "informal_third_party"
    DERIVED_INFERENCE = "derived_inference"
    UNKNOWN = "unknown"


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    PAUSED = "paused"
    REAUTH_REQUIRED = "reauth_required"
    DISCONNECTED = "disconnected"


class RetainedDataPolicy(StrEnum):
    USABLE = "usable"
    EXCLUDED = "excluded"
    DELETE_REQUESTED = "delete_requested"
    DELETED = "deleted"


class RetrievalBlockedReason(StrEnum):
    NONE = "none"
    PERMISSION_LOST = "permission_lost"
    EXCLUDED = "excluded"
    DELETING = "deleting"
    CONSENT_WITHDRAWN = "consent_withdrawn"
    SENSITIVITY = "sensitivity"


class IdentityResolutionStatus(StrEnum):
    CANDIDATE = "candidate"
    NEEDS_REVIEW = "needs_review"
    MERGED = "merged"
    SEPARATE = "separate"
    REJECTED = "rejected"


class RelationStatus(StrEnum):
    """Status of one relationship version (REQ-4.8-07, ``relationships.rel_status``).

    ``former`` keeps an ended relationship when a new one is established; ``possible`` is a
    relationship the evidence suggests but does not establish (for example, disputed).
    """

    CURRENT = "current"
    FORMER = "former"
    POSSIBLE = "possible"


class CommitmentStatus(StrEnum):
    """Status of a commitment (``commitments.status``, REQ-4.12-08).

    ``uncertain`` is set by the world-state service when the owner is not established; an
    extraction proposal never claims it (it carries ``owner_confidence`` instead).
    """

    OPEN = "open"
    DONE = "done"
    CANCELLED = "cancelled"
    UNCERTAIN = "uncertain"


class Sensitivity(StrEnum):
    NORMAL = "normal"
    PERSONAL = "personal"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


class PrivacyLevel(StrEnum):
    """``private`` never reaches the backend; it exists only in local extension rules."""

    PRIVATE = "private"
    METADATA_ONLY = "metadata_only"
    FULL = "full"


class DataClass(StrEnum):
    SYNTHETIC = "synthetic"
    REAL = "real"


class SourcePurpose(StrEnum):
    """Backend-enforced purposes a source's data may be used for (``source_permissions``)."""

    CHAT = "chat"
    PROACTIVE = "proactive"
    PLANNING = "planning"
    ACTIONS = "actions"
    RESEARCH_EXPORT = "research_export"
