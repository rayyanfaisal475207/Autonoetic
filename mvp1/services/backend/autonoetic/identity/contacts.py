"""A Google contact as authoritative alias evidence (MVP3 M3-03; REQ-4.6-04, REQ-4.8-03).

A contact is the user's own statement that its names and addresses belong to one person, so
unlike a header or an extracted name it may join what other sources kept apart. The rules,
inside REQ-4.8-03's:

* **Addresses link; names never do.** The contact is resolved through its first address that
  a person already holds (``resolver.resolve_mention``: the ``contacts`` policy row links an
  exact address, ``EMAIL_EXACT``), or through its first mention when none is held. Every other
  address and name of the contact becomes an alias of that person. When another person already
  holds one of the contact's addresses, the two are merged as ``AUTHORITATIVE_CONTACT``: the
  "authoritative contact link" of REQ-4.8-03. A name alone, even the contact's own, never
  links or merges anything (the ``contacts`` row has no name rule and no review band).
* **Never a mailbox, never the user, never against the user's answer.** A shared or automated
  address in a contact is resolved on its own, as that mailbox, and never joins the person. A
  contact holding one of the user's own addresses is the user's card: it adds aliases to the
  user's entity but never merges anyone into it. A pair the user has answered (Different
  people, Not sure, or an unmerge) is not merged by a contact.
* **Verified.** The contact's person addresses become ``verified`` aliases, so a later header
  bringing a different address under the same name is not taken for this person
  (``features.conflicting_attribute``).
* **Retraction.** When the contact's names or addresses change, or the contact is deleted at
  Google or by the user, :func:`retract_contact` takes back what it said: its aliases go, and
  each merge it made is undone as a system unmerge (an unmerge restores everything exactly, see
  ``merge``). The changed contact is then read again. The user's own merges are never undone.

Every merge records an ``identity_candidates`` row (source ``contacts``, the contact's item)
and an append-only ``merge`` decision naming it (REQ-4.8-06). Identity is never decided by a
model.
"""

from dataclasses import replace
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Entity,
    EntityAlias,
    EntityRedirect,
    IdentityCandidate,
    IdentityDecision,
)
from autonoetic.identity.features import canonical_id, member_ids
from autonoetic.identity.lock import lock_identity
from autonoetic.identity.mentions import Mention, SourceType
from autonoetic.identity.merge import MergeError, _pairs_between, merge_entities, unmerge_entity
from autonoetic.identity.policy import Band, Policy, load_policy
from autonoetic.identity.resolver import (
    _by_address,
    _pair,
    _self_identifiers,
    add_aliases,
    decide,
    resolve_mention,
    tombstoned,
)

REASON = "AUTHORITATIVE_CONTACT"


def intake_contact(
    session: Session,
    user_id: UUID,
    item_id: UUID,
    mentions: list[Mention],
    now: datetime,
    *,
    policy: Policy | None = None,
) -> UUID | None:
    """Resolve one contact's mentions (``mentions.contact_mentions``) to one person. Returns
    the person's entity, or None when the contact names nobody resolvable (for instance only a
    deleted person). Run after :func:`retract_contact` when the contact was read before."""
    policy = policy or load_policy()
    lock_identity(session, user_id)
    excluded = _self_identifiers(session, user_id, now)
    # The user's own addresses, as the user's entity knows them, make a mention the user's.
    mentions = [
        replace(m, is_self=True) if m.email and f"email:{m.email}" in excluded else m
        for m in mentions
    ]
    mailboxes = [m for m in mentions if m.is_role_account]
    people = [m for m in mentions if not m.is_role_account]
    for mailbox in mailboxes:  # each shared mailbox is its own entity, never the person
        resolve_mention(session, user_id, mailbox, now, policy=policy, excluded=excluded)
    # The person is reached through an address someone already holds, if there is one.
    held = [m for m in people if m.email and _by_address(session, m) is not None]
    ordered = held + [m for m in people if m not in held]
    target: UUID | None = None
    rest: list[Mention] = []
    for position, mention in enumerate(ordered):
        found = resolve_mention(session, user_id, mention, now, policy=policy, excluded=excluded)
        if found is not None:
            target = canonical_id(session, found.entity_id)
            rest = ordered[position + 1 :]
            break
    if target is None:
        return None
    me = session.get(Entity, target)
    is_self = me is not None and me.is_self
    linked = False
    for mention in rest:
        if tombstoned(session, mention):
            continue  # a deleted person's address is not learned again (REQ-4.8-12)
        holder = _by_address(session, mention)
        if holder is not None and canonical_id(session, holder) != target:
            if is_self or not _merge(session, user_id, target, holder, item_id, now, policy):
                continue  # the address stays with the person who holds it
            target = canonical_id(session, target)
        if add_aliases(session, user_id, target, mention, now):
            linked = True
    if linked:
        decide(session, user_id, "link", [target], REASON, now, policy_version=policy.version)
    _verify(session, item_id)
    return target


def _verify(session: Session, item_id: UUID) -> None:
    """The contact's person addresses are verified aliases: the user's own statement."""
    session.execute(
        update(EntityAlias)
        .where(
            EntityAlias.source_item_id == item_id,
            EntityAlias.source_type == SourceType.CONTACTS.value,
            EntityAlias.alias_type == "email",
            EntityAlias.is_role_account.is_(False),
        )
        .values(verified=True)
    )


def _answered(session: Session, a: UUID, b: UUID) -> bool:
    """The user has answered this pair (or a pair between the two clusters), or a merge of
    theirs was undone: a contact does not overrule them."""
    pairs = _pairs_between(session, member_ids(session, a), member_ids(session, b))
    return any(p.decided_by == "user" for p in pairs)


def _merge(
    session: Session,
    user_id: UUID,
    keep: UUID,
    other: UUID,
    item_id: UUID,
    now: datetime,
    policy: Policy,
) -> bool:
    """Merge ``other``'s person into ``keep``'s on the contact's word. False when it may not
    be done (the user's entity, the user's answer, another kind of entity)."""
    keep_c, other_c = canonical_id(session, keep), canonical_id(session, other)
    a, b = session.get(Entity, keep_c), session.get(Entity, other_c)
    if a is None or b is None or a.is_self or b.is_self or a.entity_type != b.entity_type:
        return False
    if a.status != "active" or b.status != "active" or _answered(session, keep_c, other_c):
        return False
    row = _pair(session, keep_c, other_c)
    features: dict[str, object] = {"authoritative_contact": True, "source_type": "contacts"}
    if row is None:
        row = IdentityCandidate(
            id=uuid7(now),
            user_id=user_id,
            entity_id=other_c,
            candidate_entity_id=keep_c,
            source_type=SourceType.CONTACTS.value,
            source_item_id=item_id,
            features=features,
            score=1.0,
            band=Band.AUTO_MERGE.value,
            policy_version=policy.version,
            status="candidate",
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(row)
    else:
        row.source_type, row.source_item_id = SourceType.CONTACTS.value, item_id
        row.features, row.score, row.band = features, 1.0, Band.AUTO_MERGE.value
        row.policy_version, row.status = policy.version, "candidate"
        row.decided_at, row.decided_by, row.answer, row.suppressed_until = None, None, None, None
        row.updated_at, row.row_version = now, row.row_version + 1
    session.flush()
    try:
        merge_entities(
            session, user_id, keep_c, other_c, now, actor="system", reason=REASON,
            candidate_id=row.id,
        )  # fmt: skip
    except MergeError:
        return False
    return True


def retract_contact(session: Session, user_id: UUID, item_id: UUID, now: datetime) -> int:
    """Take back what the contact said: undo the merges it made (system unmerges) and remove
    its aliases. Returns how many rows were undone or removed. The entities stay; one nothing
    refers to any more is removed by the caller's orphan sweep."""
    lock_identity(session, user_id)
    undone = 0
    merged = session.scalars(
        select(IdentityCandidate)
        .where(
            IdentityCandidate.source_item_id == item_id,
            IdentityCandidate.source_type == SourceType.CONTACTS.value,
            IdentityCandidate.status == "merged",
            IdentityCandidate.decided_by == "system",
        )
        .order_by(IdentityCandidate.updated_at.desc(), IdentityCandidate.id.desc())
    ).all()
    for pair in merged:  # newest first, so a later merge onto an earlier one comes apart first
        redirect = session.scalar(
            select(EntityRedirect)
            .join(IdentityDecision, IdentityDecision.id == EntityRedirect.decision_id)
            .where(IdentityDecision.candidate_id == pair.id, IdentityDecision.decision == "merge")
        )
        if redirect is None:
            continue  # already undone (by the user, or by a person's deletion)
        try:
            unmerge_entity(session, user_id, redirect.from_entity_id, now, actor="system")
        except MergeError:
            continue
        undone += 1
    removed = session.execute(
        delete(EntityAlias).where(
            EntityAlias.source_item_id == item_id,
            EntityAlias.source_type == SourceType.CONTACTS.value,
        )
    )
    return undone + int(removed.rowcount or 0)  # type: ignore[attr-defined]
