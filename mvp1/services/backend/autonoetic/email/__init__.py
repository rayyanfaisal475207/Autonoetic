"""Email normalization shared by the Gmail connector and ``.eml`` uploads (MVP2 5, A17)."""

from autonoetic.email.document import to_parsed_document
from autonoetic.email.mime import EmailParseError, from_eml, from_gmail, is_role_account
from autonoetic.email.model import (
    AddressRole,
    AttachmentInfo,
    IdentityObservation,
    NormalizedEmail,
)
from autonoetic.email.threads import group_threads

__all__ = [
    "AddressRole",
    "AttachmentInfo",
    "EmailParseError",
    "IdentityObservation",
    "NormalizedEmail",
    "from_eml",
    "from_gmail",
    "group_threads",
    "is_role_account",
    "to_parsed_document",
]
