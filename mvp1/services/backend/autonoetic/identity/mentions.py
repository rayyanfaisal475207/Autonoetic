"""Mention intake (MVP2 1; REQ-4.8-01): raw identity observations, nothing decided here.

A mention is what one source said about one person: a name, an address or both, where it was
seen (the source item, and for an extracted mention its evidence span), in which role, and
whether it is the user themself. Mentions come from:

* connector records, as their sinks stored them in ``identity_observations``: calendar
  organizers and attendees, email headers (Gmail and ``.eml`` alike) and Drive owners;
* extraction: a person the model named in a document, anchored to its evidence span;
* Google Contacts (MVP3 M3-03): a contact's names and addresses (``contact_mentions``), the
  user's own statement of who is who, which ``identity.contacts`` links authoritatively;
* GitHub (MVP3 M3-04): the login of an issue's, pull request's or release's author and its
  assignees, and a commit's git author (name, address and, when GitHub linked the commit to an
  account, the login). A login is alias evidence of its own (REQ-4.8-01, -02);
* later, extension observations and Jira accounts (``SourceType`` has them).

Only raw values are carried; identity resolution (``resolver``) decides what they mean.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import IdentityObservation, Source, SourceItem
from autonoetic.identity.normalize import (
    is_role_account,
    is_self_word,
    name_block_key,
    normalize_email,
)


class SourceType(StrEnum):
    CALENDAR = "calendar"
    GMAIL = "gmail"
    EML = "eml"
    DRIVE = "drive"
    EXTRACTION = "extraction"
    USER = "user"
    CONTACTS = "contacts"
    BROWSER = "browser"
    GITHUB = "github"
    JIRA = "jira"


class Origin(StrEnum):
    OBSERVATION = "observation"  # a connector record (header, attendee, owner)
    EXTRACTION = "extraction"  # a model-extracted name, anchored to evidence
    USER = "user"  # the user said so


# A source's type → where its observations come from.
_BY_SOURCE = {
    "gcal_calendar": SourceType.CALENDAR,
    "gdrive_file": SourceType.DRIVE,
    "gmail_label": SourceType.GMAIL,
    "contacts": SourceType.CONTACTS,
    "extension_device": SourceType.BROWSER,
    "github_repo": SourceType.GITHUB,
    "jira_project": SourceType.JIRA,
    "upload": SourceType.EML,  # an uploaded document has observations only if it is an email
}
# When one item names the same person in several roles, the first of these is kept.
_ROLE_ORDER = ("organizer", "sender", "owner", "author", "attendee", "recipient", "assignee")


@dataclass(frozen=True)
class Mention:
    source_type: SourceType
    origin: Origin
    name: str | None  # as written, trimmed
    email: str | None  # normalized
    observed_at: datetime
    source_item_id: UUID | None = None
    evidence_id: UUID | None = None
    role: str | None = None
    is_self: bool = False
    entity_type: str = "person"
    login: str | None = None  # a GitHub login, lower-cased (GitHub logins ignore case)

    @property
    def name_key(self) -> str:
        return name_block_key(self.name) if self.name else ""

    @property
    def is_role_account(self) -> bool:
        return is_role_account(self.email)

    @property
    def has_identifier(self) -> bool:
        return bool(self.email or self.name_key or self.login or self.is_self)


def make_mention(
    *,
    source_type: SourceType,
    origin: Origin,
    name: str | None,
    email: str | None,
    observed_at: datetime,
    source_item_id: UUID | None = None,
    evidence_id: UUID | None = None,
    role: str | None = None,
    is_self: bool = False,
    entity_type: str = "person",
    login: str | None = None,
) -> Mention:
    """A mention with its values normalized; "I"/"me" written by the user is the user."""
    clean = " ".join(name.split())[:300] if name else None
    if clean and origin is Origin.EXTRACTION and is_self_word(clean):
        is_self = True
    return Mention(
        source_type=source_type,
        origin=origin,
        name=clean or None,
        email=normalize_email(email),
        observed_at=observed_at,
        source_item_id=source_item_id,
        evidence_id=evidence_id,
        role=role,
        is_self=is_self,
        entity_type=entity_type,
        login=login.strip().lower() or None if login else None,
    )


def observation_mentions(session: Session, item_id: UUID) -> list[Mention]:
    """The item's connector observations as mentions, one per person (deduplicated by
    address, else by name), in a stable order."""
    rows = session.execute(
        select(IdentityObservation, Source.source_type)
        .join(SourceItem, SourceItem.id == IdentityObservation.source_item_id)
        .join(Source, Source.id == SourceItem.source_id)
        .where(IdentityObservation.source_item_id == item_id)
    ).all()
    found: dict[str, Mention] = {}
    for observation, source_type in sorted(
        rows,
        key=lambda r: (
            _ROLE_ORDER.index(r[0].role) if r[0].role in _ROLE_ORDER else len(_ROLE_ORDER),
            (r[0].email or "").lower(),
            r[0].display_name or "",
        ),
    ):
        mention = make_mention(
            source_type=_BY_SOURCE.get(source_type, SourceType.EML),
            origin=Origin.OBSERVATION,
            name=observation.display_name,
            email=observation.email,
            observed_at=observation.observed_at,
            source_item_id=item_id,
            role=observation.role,
            is_self=observation.is_self,
            login=observation.github_login,
        )
        if not mention.has_identifier:
            continue
        key = (
            mention.email
            or (f"login:{mention.login}" if mention.login else None)
            or (f"name:{mention.name_key}" if mention.name_key else "self")
        )
        found.setdefault(key, mention)
    return list(found.values())


def contact_mentions(
    *,
    names: Sequence[str],
    emails: Sequence[str],
    item_id: UUID,
    observed_at: datetime,
    self_addresses: Collection[str] = frozenset(),
) -> list[Mention]:
    """A Google contact's alias evidence (REQ-4.6-04, REQ-4.8-01), in the contact's order.

    Only a contact's names and email addresses are evidence (its organizations are not about
    identity). One mention per person address, each under the contact's primary name; then one
    name-only mention per further name; a contact without a person address is its primary name
    alone. A shared or automated mailbox in a contact (info@, jobs@ ...) is a mention of its
    own, without the person's name, so it is never taken for the person (REQ-4.8-03). An
    address that is one of the user's own makes the mention the user's (``is_self``)."""
    mine = {a.lower() for a in self_addresses}
    primary = names[0] if names else None

    def mention(name: str | None, email: str | None) -> Mention:
        address = normalize_email(email)
        return make_mention(
            source_type=SourceType.CONTACTS,
            origin=Origin.OBSERVATION,
            name=name,
            email=address,
            observed_at=observed_at,
            source_item_id=item_id,
            is_self=bool(address) and address in mine,
        )

    people, mailboxes = [], []
    for email in emails:
        if is_role_account(email):
            mailboxes.append(mention(None, email))
        else:
            people.append(mention(primary, email))
    if not people and primary:
        # A contact that is only a shared mailbox keeps its name on the mailbox; a contact
        # without any address is its name alone.
        if mailboxes:
            mailboxes[0] = mention(primary, mailboxes[0].email)
        else:
            people.append(mention(primary, None))
    if people:  # further names belong to the person, never to a mailbox
        people += [mention(name, None) for name in names[1:]]
    found: dict[tuple[str | None, str], Mention] = {}
    for m in people + mailboxes:
        if m.has_identifier:
            found.setdefault((m.email, m.name_key), m)
    return list(found.values())
