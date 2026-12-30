"""Connector record envelope: what every connector's ``normalize()`` returns.

Participants are raw identity observations. Canonical identity is resolved later by the
backend identity service; connectors never merge people.
"""

from enum import StrEnum
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import PrivacyLevel, SourceAuthority


class Provider(StrEnum):
    UPLOAD = "upload"
    GOOGLE_CALENDAR = "google_calendar"
    GMAIL = "gmail"
    GOOGLE_DRIVE = "google_drive"
    GOOGLE_TASKS = "google_tasks"
    GOOGLE_CONTACTS = "google_contacts"
    GITHUB = "github"
    JIRA = "jira"
    BROWSER_EXTENSION = "browser_extension"


class ItemKind(StrEnum):
    FILE = "file"
    UPLOAD = "upload"
    EMAIL_MESSAGE = "email_message"
    CALENDAR_EVENT = "calendar_event"
    TASK = "task"
    ISSUE = "issue"
    PULL_REQUEST = "pull_request"
    COMMIT = "commit"
    RELEASE = "release"  # a GitHub release (MVP3 M3-04)
    CONTACT = "contact"
    BROWSER_VISIT = "browser_visit"


class ParticipantRole(StrEnum):
    ORGANIZER = "organizer"
    ATTENDEE = "attendee"
    SENDER = "sender"
    RECIPIENT = "recipient"
    AUTHOR = "author"
    ASSIGNEE = "assignee"
    OWNER = "owner"
    MENTIONED = "mentioned"


class ParticipantObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: ParticipantRole
    email: Annotated[str, Field(max_length=320)] | None = None
    display_name: Annotated[str, Field(max_length=200)] | None = None
    handle: Annotated[str, Field(max_length=200)] | None = None
    response_status: Annotated[str, Field(max_length=32)] | None = None
    is_self: bool = False

    @model_validator(mode="after")
    def _has_some_identity(self) -> "ParticipantObservation":
        if not (self.email or self.display_name or self.handle or self.is_self):
            raise ValueError("a participant needs an email, display name, handle or is_self")
        return self


class SourceItemEnvelope(BaseModel):
    """Provider record normalized for canonical ingestion.

    Exactly one of ``content_ref`` (where to fetch the bytes or text, e.g. an object-store key)
    or ``structured`` (provider fields) is set, unless the item is a provider deletion.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Provider
    provider_item_id: Annotated[str, Field(min_length=1, max_length=512)]
    item_kind: ItemKind
    provider_version: Annotated[str, Field(max_length=256)] | None = None
    provider_modified_at: AwareDatetime | None = None
    content_ref: Annotated[str, Field(min_length=1, max_length=1024)] | None = None
    structured: dict[str, Any] | None = None
    participants: list[ParticipantObservation] = Field(default_factory=list)
    deleted: bool = False
    privacy_level: PrivacyLevel = PrivacyLevel.FULL
    default_authority: SourceAuthority = SourceAuthority.UNKNOWN
    origin_fingerprint: Annotated[str, Field(min_length=1, max_length=256)]

    @model_validator(mode="after")
    def _content_rules(self) -> "SourceItemEnvelope":
        if self.privacy_level is PrivacyLevel.PRIVATE:
            raise ValueError("private items never reach the backend")
        has_ref, has_structured = self.content_ref is not None, self.structured is not None
        if self.deleted:
            if has_ref or has_structured:
                raise ValueError("a deleted item carries no content")
        elif has_ref == has_structured:
            raise ValueError("set exactly one of content_ref or structured")
        return self
