"""Normalized email: what Gmail messages and uploaded ``.eml`` files both become (MVP2 5).

One normalizer serves both inputs, so the same message gives the same text, the same chunks and
the same identity observations whichever way it arrived (A17, D-12).
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024  # REQ-4.5-07: optional attachments up to 10 MB
ATTACHMENT_TYPES = frozenset(
    {
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
    }
)


class AddressRole(StrEnum):
    FROM = "from"
    SENDER = "sender"
    REPLY_TO = "reply_to"
    TO = "to"
    CC = "cc"


@dataclass(frozen=True)
class IdentityObservation:
    """A raw header observation (REQ-4.5-08, REQ-4.5-11). Identity resolution decides what it
    means; the normalizer never merges, summarises or profiles anyone."""

    address: str  # lower-cased
    display_name: str | None
    role: AddressRole
    role_account: bool  # office@, noreply@ ...: never grounds an automatic merge (REQ-4.8-03)


@dataclass(frozen=True)
class AttachmentInfo:
    filename: str
    mime_type: str
    size: int | None
    provider_ref: str | None  # Gmail attachmentId or part id; None for .eml
    allowed: bool  # a supported type within the size limit (fetched only if the user opts in)


@dataclass(frozen=True)
class NormalizedEmail:
    message_id: str | None  # the Message-ID header, without angle brackets
    in_reply_to: str | None
    references: tuple[str, ...]
    subject: str
    sent_at: datetime | None  # UTC, from the Date header
    observations: tuple[IdentityObservation, ...]
    body: str  # the new text of this message: quoted replies and signature removed
    quoted: str  # the removed quoted text (kept for origin fingerprints, never indexed)
    forwarded: bool  # the body contains a forwarded message
    attachments: tuple[AttachmentInfo, ...]
    provider_id: str | None = None  # Gmail message id
    provider_thread_id: str | None = None  # Gmail threadId
    label_ids: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def thread_root(self) -> str | None:
        """The thread's first Message-ID by the headers: the first References entry, else
        In-Reply-To, else this message's own id."""
        if self.references:
            return self.references[0]
        return self.in_reply_to or self.message_id
