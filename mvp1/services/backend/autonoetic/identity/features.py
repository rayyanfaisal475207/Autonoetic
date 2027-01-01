"""Blocking and pair features (MVP2 1; REQ-4.8-02; main plan *Identity resolution* steps 2-3).

**Blocking.** A mention is compared only with the user's person entities that share a blocking
key with it: the normalized address, the token-sorted name key, or a name word of at least
three letters (so "Usman" meets "Usman Tariq"). Keys are read from ``entity_aliases`` and
mapped to the entity each alias's entity now redirects to; RLS keeps every lookup inside the
user's own rows, so candidates never cross users. The user's own entity is never a candidate:
it is reached only through the user's addresses, "I"/"me" and the user's name in their notes.

**Features** of a (mention, entity) pair:

* ``email_exact`` — the mention's address is one of the entity's;
* ``email_domain_match`` — the address's domain is one of the entity's domains;
* ``name_jw`` — the best Jaro-Winkler similarity between the mention's name key and the
  entity's names;
* ``token_overlap`` — Jaccard overlap of name words;
* ``context_overlap`` — within 60 days (configurable) of the mention, the entity appears in the
  same item, the same email thread or the same recurring event, or the two share another
  participant (someone other than the user and other than a shared mailbox);
* ``role_account`` — either side is a shared or automated mailbox;
* ``source_type`` — where the mention came from;
* ``conflicting_attribute`` — the mention brings an address and the entity has a *verified*
  address (the user's confirmation or an authoritative contact) that differs;
* ``same_name_new_address`` — the mention brings an address the entity does not have, the
  entity has an address of its own, and the mention's full name (two words or more) is one of
  the entity's names: one person writing from a second address, or a namesake;
* ``short_name`` — neither side brings an exact shared address and one side's name is a
  shorter form of a name of the other (:func:`short_form`): "Usman" or "U. Tariq" beside
  "Usman Tariq". A short name is a question at most, never a merge (REQ-4.8-03).
* ``same_full_name`` — neither side brings an exact shared address and the mention's name is a
  full name (:func:`is_full_name`: two words or more, none of them an initial) that is one of
  the entity's names, titles such as "Dr." aside: "Zara Hussain" in a document beside the
  Zara Hussain of an email header. A question at most, never a merge (M3-26).
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    CalendarEvent,
    Entity,
    EntityAlias,
    GmailMessage,
    IdentityObservation,
)
from autonoetic.identity.mentions import Mention
from autonoetic.identity.normalize import (
    alias_hash,
    email_domain,
    is_role_account,
    jaro_winkler,
    name_block_key,
    name_tokens,
    normalize_email,
    token_overlap,
)

MIN_BLOCK_TOKEN = 3
MAX_CANDIDATES = 25


@dataclass(frozen=True)
class Features:
    email_exact: bool
    email_domain_match: bool
    name_jw: float
    token_overlap: float
    context_overlap: bool
    role_account: bool
    source_type: str
    conflicting_attribute: bool
    same_name_new_address: bool = False
    short_name: bool = False
    same_full_name: bool = False

    def as_json(self) -> dict[str, Any]:
        out = asdict(self)
        out["name_jw"] = round(self.name_jw, 4)
        out["token_overlap"] = round(self.token_overlap, 4)
        return out


@dataclass(frozen=True)
class Profile:
    """What is known about one entity and every entity redirected into it."""

    entity_id: UUID
    member_ids: frozenset[UUID]
    names: frozenset[str]
    emails: frozenset[str]
    verified_emails: frozenset[str]
    item_ids: frozenset[UUID]

    @property
    def tokens(self) -> frozenset[str]:
        return frozenset(t for n in self.names for t in name_tokens(n))

    @property
    def domains(self) -> frozenset[str]:
        return frozenset(d for d in (email_domain(e) for e in self.emails) if d)

    @property
    def is_role_mailbox(self) -> bool:
        return bool(self.emails) and all(is_role_account(e) for e in self.emails)


@dataclass(frozen=True)
class Context:
    """Where something was seen: item, thread and series keys, and the other people there."""

    keys: frozenset[str]
    others: frozenset[str]


def pair_features(
    mention: Mention, mention_context: Context, profile: Profile, profile_context: Context
) -> Features:
    """The features of one (mention, entity) pair. Pure: unit-tested without a database."""
    key = mention.name_key
    words = set(name_tokens(key))
    domain = email_domain(mention.email)
    return Features(
        email_exact=bool(mention.email) and mention.email in profile.emails,
        email_domain_match=bool(domain) and domain in profile.domains,
        name_jw=max((jaro_winkler(key, n) for n in profile.names), default=0.0) if key else 0.0,
        token_overlap=token_overlap(words, set(profile.tokens)),
        context_overlap=bool(mention_context.keys & profile_context.keys)
        or bool(mention_context.others & profile_context.others),
        role_account=mention.is_role_account or profile.is_role_mailbox,
        source_type=mention.source_type.value,
        conflicting_attribute=bool(mention.email)
        and bool(profile.verified_emails)
        and mention.email not in profile.emails,
        same_name_new_address=bool(mention.email)
        and bool(profile.emails)
        and mention.email not in profile.emails
        and len(words) >= 2
        and key in profile.names,
        short_name=bool(key)
        and not (bool(mention.email) and mention.email in profile.emails)
        and any(short_form(key, n) or short_form(n, key) for n in profile.names),
        same_full_name=is_full_name(key)
        and not (bool(mention.email) and mention.email in profile.emails)
        and key in profile.names,
    )


def is_full_name(key: str) -> bool:
    """A name key that can stand for one person across sources: two words or more, each of two
    letters or more and none an initial ("f. noor" is not; "hussain zara" is)."""
    words = name_tokens(key)
    return len(words) >= 2 and all(len(w.rstrip(".")) >= 2 and not w.endswith(".") for w in words)


def short_form(short: str, full: str) -> bool:
    """``short`` (a name key) is a shorter form of ``full``: each of its words is a word of
    ``full`` or the initial of one ("b." or "b" for "bilal"), at least one is a whole word of
    three letters or more, and it has fewer words or uses an initial ("Usman", "U. Tariq" for
    "Usman Tariq"). No nickname or per-name table: "Mimi" is not a form of "Maryam"."""
    words = [w.rstrip(".") for w in name_tokens(short)]
    whole = name_tokens(full)
    if not words or len(words) > len(whole) or "" in words:
        return False
    if not any(len(w) >= MIN_BLOCK_TOKEN and w in whole for w in words):
        return False
    left = list(whole)
    initials = 0
    for w in words:
        match = next((t for t in left if t == w), None)
        if match is None and len(w) == 1:
            match = next((t for t in left if t.startswith(w) and len(t) > 1), None)
            initials += match is not None
        if match is None:
            return False
        left.remove(match)
    return len(words) < len(whole) or initials > 0


# --- database side -------------------------------------------------------------------------------


def canonical_id(session: Session, entity_id: UUID) -> UUID:
    found = session.execute(text("SELECT entity_canonical_id(:e)"), {"e": entity_id}).scalar_one()
    return UUID(str(found))


def member_ids(session: Session, entity_id: UUID) -> list[UUID]:
    """The entity and every entity whose redirects lead to it."""
    rows = session.execute(
        text(
            "WITH RECURSIVE m(id, depth) AS (SELECT CAST(:c AS uuid), 0 UNION"
            " SELECT r.from_entity_id, m.depth + 1 FROM entity_redirects r"
            " JOIN m ON r.to_entity_id = m.id WHERE m.depth < 32) SELECT DISTINCT id FROM m"
        ),
        {"c": entity_id},
    ).all()
    return sorted((UUID(str(r[0])) for r in rows), key=str)


def block(session: Session, mention: Mention) -> list[UUID]:
    """Active person entities (after redirects) sharing a blocking key with the mention."""
    conditions = []
    if mention.email:
        conditions.append(
            (EntityAlias.alias_type == "email")
            & (EntityAlias.value_hash == alias_hash("email", mention.email))
        )
    key = mention.name_key
    if key:
        conditions.append(
            (EntityAlias.alias_type == "name") & (EntityAlias.value_hash == alias_hash("name", key))
        )
        words = [t for t in name_tokens(key) if len(t) >= MIN_BLOCK_TOKEN]
        if words:
            conditions.append(
                (EntityAlias.alias_type == "name") & EntityAlias.tokens.overlap(words)
            )
    if not conditions:
        return []
    raw = set(
        session.scalars(select(EntityAlias.entity_id).where(or_(*conditions)).distinct()).all()
    )
    found: set[UUID] = {canonical_id(session, e) for e in raw}
    entities = session.scalars(
        select(Entity).where(
            Entity.id.in_(found),
            Entity.status == "active",
            Entity.entity_type == mention.entity_type,
            Entity.is_self.is_(False),
        )
    ).all()
    return sorted((e.id for e in entities), key=str)[:MAX_CANDIDATES]


def load_profile(session: Session, entity_id: UUID, around: datetime, window: timedelta) -> Profile:
    members = member_ids(session, entity_id)
    aliases = session.scalars(select(EntityAlias).where(EntityAlias.entity_id.in_(members))).all()
    names = {a.value_normalized for a in aliases if a.alias_type == "name"}
    emails = {a.value_normalized for a in aliases if a.alias_type == "email"}
    verified = {a.value_normalized for a in aliases if a.alias_type == "email" and a.verified}
    items = {
        a.source_item_id
        for a in aliases
        if a.source_item_id is not None and abs(a.observed_at - around) <= window
    }
    return Profile(
        entity_id=entity_id,
        member_ids=frozenset(members),
        names=frozenset(names),
        emails=frozenset(emails),
        verified_emails=frozenset(verified),
        item_ids=frozenset(items),
    )


def _identifiers(session: Session, item_ids: Iterable[UUID]) -> dict[UUID, set[str]]:
    """Per item: the people it names, as ``email:<address>`` or ``name:<key>``."""
    ids = list(item_ids)
    out: dict[UUID, set[str]] = {i: set() for i in ids}
    if not ids:
        return out
    for item_id, email, name in session.execute(
        select(
            IdentityObservation.source_item_id,
            IdentityObservation.email,
            IdentityObservation.display_name,
        ).where(IdentityObservation.source_item_id.in_(ids))
    ):
        address = normalize_email(email)
        if address:
            out[item_id].add(f"email:{address}")
        elif name and name_block_key(name):
            out[item_id].add(f"name:{name_block_key(name)}")
    for alias_item, alias_type, value in session.execute(
        select(
            EntityAlias.source_item_id, EntityAlias.alias_type, EntityAlias.value_normalized
        ).where(EntityAlias.source_item_id.in_(ids))
    ):
        if alias_item is not None:
            out[alias_item].add(f"{alias_type}:{value}")
    return out


def context_of(
    session: Session, item_ids: Iterable[UUID], *, own: set[str], excluded: set[str]
) -> Context:
    """Keys and co-participants of the items; ``own`` (the person's identifiers) and
    ``excluded`` (the user's, and shared mailboxes) are not co-participants."""
    ids = sorted(set(item_ids), key=str)
    keys = {f"item:{i}" for i in ids}
    if ids:
        keys |= {
            f"thread:{t}"
            for t in session.scalars(
                select(GmailMessage.thread_id).where(GmailMessage.source_item_id.in_(ids))
            )
        }
        for uid, recurring in session.execute(
            select(CalendarEvent.ical_uid, CalendarEvent.recurring_event_id).where(
                CalendarEvent.source_item_id.in_(ids)
            )
        ):
            if recurring or uid:
                keys.add(f"series:{recurring or uid}")
    others: set[str] = set()
    for found in _identifiers(session, ids).values():
        others |= found
    others = {
        o
        for o in others - own - excluded
        if not (o.startswith("email:") and is_role_account(o.removeprefix("email:")))
    }
    return Context(frozenset(keys), frozenset(others))


def identifiers_of(mention: Mention) -> set[str]:
    own = set()
    if mention.email:
        own.add(f"email:{mention.email}")
    if mention.name_key:
        own.add(f"name:{mention.name_key}")
    return own


def profile_identifiers(profile: Profile) -> set[str]:
    return {f"email:{e}" for e in profile.emails} | {f"name:{n}" for n in profile.names}
