"""Mention → entity (MVP2 1; REQ-4.8-01 to -05; main plan *Identity resolution* steps 1-6).

``resolve_mention`` runs inside the caller's tenant transaction, holding the user's identity
lock (``identity.lock``) until it ends, so two workers never create the same new person twice:

1. **Same mention again** — an alias from the same item, origin and value already exists: the
   mention resolves where it did before (idempotent re-sync and re-extraction; several batches
   of one document naming "Ali Khan" are one mention).
2. **The user** — "I"/"me" in the user's notes, the user's name as extraction found it, or one
   of the user's addresses: the ``is_self`` entity (REQ-4.8-04).
2a. **The same GitHub login** (MVP3 M3-04) — a login already known links to the entity that
   holds it (``GITHUB_LOGIN_EXACT``): one login is one GitHub account. A login is never scored
   against names, so a login alone never joins a person known only by name or address.
3. **The same address** — an exact address already known links to the entity that holds it
   (``link``, ``EMAIL_EXACT``), when the source's policy row allows it; the same shared
   mailbox address links to that mailbox (``ROLE_MAILBOX_SAME_ADDRESS``), never to a person.
4. **Scored candidates** — blocked entities are scored (``features``, ``policy``). A rule that
   allows an automatic merge (only browser and contact rows have one beyond the exact address)
   links to the best of them; otherwise a new person is created and every pair in the review
   band becomes a ``needs_review`` candidate with an insight-feed item; the rest are recorded
   ``separate`` by the system. Every pair records ``policy_version``.

**One question per cluster** (M3-22b). The open review pairs that join, directly or through
one another, the same entities are one question for the user: "these may be one person". The
insight feed holds one item per question (:func:`announce`), not one per pair, so a first name
that may be any of three people asks once. The item moves to another open pair of its question
when the pair it named is answered, and closes with the question's last pair.

A pair the user already answered is never asked again ("Different people"), or not before its
suppression ends ("Not sure", 30 days). Aliases are never moved between entities: a merge is a
redirect, so unmerge restores them exactly.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid5

from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Entity,
    EntityAlias,
    IdentityCandidate,
    IdentityDecision,
    Notification,
    Tombstone,
)
from autonoetic.identity.features import (
    Context,
    Profile,
    block,
    canonical_id,
    context_of,
    identifiers_of,
    is_full_name,
    load_profile,
    member_ids,
    pair_features,
    profile_identifiers,
)
from autonoetic.identity.lock import lock_identity
from autonoetic.identity.mentions import Mention, Origin, observation_mentions
from autonoetic.identity.normalize import alias_hash, is_role_account, name_tokens
from autonoetic.identity.policy import Band, Policy, load_policy
from autonoetic.memory.entities import self_entity

FEED_NAMESPACE = UUID("3c0b6f4e-8d1a-4b52-9f0e-2a7d5c9e1b44")
REVIEW_TITLE = "Are these the same person?"
REVIEW_BODY = "Two people in your sources may be the same person. Decide in People → Review."
OPEN = ("candidate", "needs_review")


@dataclass
class Resolution:
    entity_id: UUID
    reason: str
    created: bool = False
    review: list[UUID] = field(default_factory=list)  # candidates sent to review


def _hashes(mention: Mention) -> list[tuple[str, str]]:
    found = []
    if mention.email:
        found.append(("email", alias_hash("email", mention.email)))
    if mention.name_key:
        found.append(("name", alias_hash("name", mention.name_key)))
    if mention.login:
        found.append(("github_login", alias_hash("github_login", mention.login)))
    return found


def tombstoned(session: Session, mention: Mention) -> bool:
    """A deleted person's addresses and names are not learned again (REQ-4.8-12)."""
    keys = [h for _, h in _hashes(mention)]
    if not keys:
        return False
    return bool(
        session.scalar(
            select(func.count())
            .select_from(Tombstone)
            .where(Tombstone.kind == "entity_alias", Tombstone.key_hash.in_(keys))
        )
    )


def add_aliases(
    session: Session,
    user_id: UUID,
    entity_id: UUID,
    mention: Mention,
    now: datetime,
    *,
    verified_emails: frozenset[str] = frozenset(),
) -> list[tuple[str, str]]:
    """The mention's name and address as aliases of the entity; returns the (type, hash) pairs
    the entity's cluster did not know before."""
    cluster = member_ids(session, entity_id)
    known = {
        (alias_type, digest)
        for alias_type, digest in session.execute(
            select(EntityAlias.alias_type, EntityAlias.value_hash).where(
                EntityAlias.entity_id.in_(cluster)
            )
        )
    }
    values = []
    if mention.name and mention.name_key:
        values.append(("name", mention.name, mention.name_key))
    if mention.email:
        values.append(("email", mention.email, mention.email))
    if mention.login:
        values.append(("github_login", mention.login, mention.login))
    new = []
    for alias_type, display, normalized in values:
        digest = alias_hash(alias_type, normalized)
        if (alias_type, digest) not in known:
            new.append((alias_type, digest))
        session.execute(
            insert(EntityAlias)
            .values(
                id=uuid7(now),
                user_id=user_id,
                entity_id=entity_id,
                alias_type=alias_type,
                value_display=display[:320],
                value_normalized=normalized[:320],
                value_hash=digest,
                tokens=name_tokens(normalized) if alias_type == "name" else [],
                source_type=mention.source_type.value,
                origin=mention.origin.value,
                source_item_id=mention.source_item_id,
                evidence_id=mention.evidence_id,
                role=mention.role,
                verified=alias_type == "email" and normalized in verified_emails,
                is_role_account=alias_type == "email" and is_role_account(normalized),
                observed_at=mention.observed_at,
                created_at=now,
            )
            .on_conflict_do_nothing()
        )
    return new


def decide(
    session: Session,
    user_id: UUID,
    kind: str,
    entity_ids: list[UUID],
    reason: str,
    now: datetime,
    *,
    actor: str = "system",
    policy_version: str | None = None,
    candidate_id: UUID | None = None,
    reverses: UUID | None = None,
) -> IdentityDecision:
    row = IdentityDecision(
        id=uuid7(now),
        user_id=user_id,
        decision=kind,
        entity_ids=entity_ids,
        candidate_id=candidate_id,
        reverses_decision_id=reverses,
        reason_code=reason,
        actor=actor,
        policy_version=policy_version,
        created_at=now,
    )
    session.add(row)
    session.flush()
    return row


def _same_mention(session: Session, mention: Mention) -> UUID | None:
    if mention.source_item_id is None:
        return None
    primary = _hashes(mention)[:1]
    if not primary:
        return None
    alias_type, digest = primary[0]
    found = session.scalar(
        select(EntityAlias.entity_id)
        .where(
            EntityAlias.source_item_id == mention.source_item_id,
            EntityAlias.origin == mention.origin.value,
            EntityAlias.alias_type == alias_type,
            EntityAlias.value_hash == digest,
        )
        .order_by(EntityAlias.created_at)
        .limit(1)
    )
    return found


def _by_address(session: Session, mention: Mention) -> UUID | None:
    """The entity (not following redirects) that holds the mention's exact address."""
    if not mention.email:
        return None
    rows = session.execute(
        select(EntityAlias.entity_id, Entity.status, Entity.entity_type)
        .join(Entity, Entity.id == EntityAlias.entity_id)
        .where(
            EntityAlias.alias_type == "email",
            EntityAlias.value_hash == alias_hash("email", mention.email),
            Entity.status != "deleted",
        )
        .order_by(EntityAlias.created_at)
    ).all()
    for entity_id, _, entity_type in rows:
        if entity_type == mention.entity_type:
            return UUID(str(entity_id))
    return None


def _by_login(session: Session, mention: Mention) -> UUID | None:
    """The entity (not following redirects) that holds the mention's GitHub login."""
    if not mention.login:
        return None
    found = session.scalar(
        select(EntityAlias.entity_id)
        .join(Entity, Entity.id == EntityAlias.entity_id)
        .where(
            EntityAlias.alias_type == "github_login",
            EntityAlias.value_hash == alias_hash("github_login", mention.login),
            Entity.status != "deleted",
            Entity.entity_type == mention.entity_type,
        )
        .order_by(EntityAlias.created_at)
        .limit(1)
    )
    return UUID(str(found)) if found is not None else None


def _new_entity(session: Session, user_id: UUID, mention: Mention, now: datetime) -> Entity:
    display = mention.name or mention.email or mention.login or "Unknown person"
    entity = Entity(
        id=uuid7(now),
        user_id=user_id,
        entity_type=mention.entity_type,
        display_name=display[:300],
        name_key=mention.name_key or (mention.email or mention.login or "unknown")[:300],
        email_key=mention.email,
        is_self=False,
        status="active",
        created_at=now,
        row_version=1,
    )
    session.add(entity)
    session.flush()
    return entity


def _self_identifiers(session: Session, user_id: UUID, now: datetime) -> set[str]:
    me = self_entity(session, user_id, now)
    profile = load_profile(session, me.id, now, timedelta(days=36500))
    found = profile_identifiers(profile)
    if me.email_key:
        found.add(f"email:{me.email_key.lower()}")
    return found


def _pair(session: Session, a: UUID, b: UUID) -> IdentityCandidate | None:
    low, high = sorted((a, b), key=str)
    return session.scalar(
        select(IdentityCandidate).where(
            func.least(IdentityCandidate.entity_id, IdentityCandidate.candidate_entity_id) == low,
            func.greatest(IdentityCandidate.entity_id, IdentityCandidate.candidate_entity_id)
            == high,
        )
    )


def feed_item(session: Session, candidate: IdentityCandidate, now: datetime) -> UUID:
    """The review item in the insight feed (REQ-4.8-05): it counts toward the insight budget.
    Its text names nobody, so nothing personal stays in the feed if a person is deleted."""
    nid = uuid5(FEED_NAMESPACE, f"identity:{candidate.id}:{candidate.row_version}")
    session.execute(
        insert(Notification)
        .values(
            id=nid,
            user_id=candidate.user_id,
            kind="identity_review",
            suggestion_id=None,
            need_type="identity_review",
            topic_key=f"identity:{candidate.id}",
            title=REVIEW_TITLE,
            body=REVIEW_BODY,
            channel="in_app",
            status="unread",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    return nid


def _open_edges(session: Session) -> list[tuple[UUID, UUID, UUID]]:
    """Every open review pair as (pair, side, side), sides followed through redirects, oldest
    first."""
    rows = session.execute(
        text(
            "SELECT id, entity_canonical_id(entity_id), entity_canonical_id(candidate_entity_id)"
            " FROM identity_candidates WHERE status = 'needs_review' ORDER BY created_at, id"
        )
    ).all()
    return [(UUID(str(i)), UUID(str(a)), UUID(str(b))) for i, a, b in rows]


def questions(session: Session) -> dict[UUID, UUID]:
    """Each open pair's question: the oldest open pair of its connected group (the pairs
    that join, directly or through one another, the same entities)."""
    edges = _open_edges(session)
    parent: dict[UUID, UUID] = {}

    def root(x: UUID) -> UUID:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _, a, b in edges:
        parent[root(a)] = root(b)
    first: dict[UUID, UUID] = {}
    out = {}
    for pair, a, _ in edges:
        out[pair] = first.setdefault(root(a), pair)
    return out


def question_pairs(session: Session, entity_ids: list[UUID]) -> list[UUID]:
    """The open pairs of the question these entities are in, oldest first."""
    edges = _open_edges(session)
    reached = {canonical_id(session, e) for e in entity_ids}
    found: list[UUID] = []
    grew = True
    while grew:
        grew = False
        for pair, a, b in edges:
            if pair not in found and (a in reached or b in reached):
                found.append(pair)
                reached |= {a, b}
                grew = True
    order = {pair: n for n, (pair, _, _) in enumerate(edges)}
    return sorted(found, key=order.__getitem__)


def _unread_items(session: Session, pair_ids: list[UUID]) -> list[Notification]:
    if not pair_ids:
        return []
    return list(
        session.scalars(
            select(Notification)
            .where(
                Notification.kind == "identity_review",
                Notification.topic_key.in_([f"identity:{p}" for p in pair_ids]),
                Notification.status == "unread",
            )
            .order_by(Notification.created_at, Notification.id)
        )
    )


def announce(session: Session, rows: list[IdentityCandidate], now: datetime) -> None:
    """Put new open pairs to the user: one feed item for their question. A question that
    already has an item asks nothing new; two questions that the new pairs join keep the older
    item, and the other is withdrawn."""
    if not rows:
        return
    sides = [e for r in rows for e in (r.entity_id, r.candidate_entity_id)]
    items = _unread_items(session, question_pairs(session, sides))
    if not items:
        feed_item(session, rows[0], now)
        return
    for extra in items[1:]:
        extra.status, extra.withdrawn_at = "withdrawn", now


def close_feed_items(
    session: Session, candidate_id: UUID, now: datetime, *, withdraw: bool
) -> None:
    """The pair is no longer open (its status already says so). Its feed item moves to
    another open pair of its question, or, when none is left, is marked read (answered) or
    withdrawn (moot)."""
    items = _unread_items(session, [candidate_id])
    if not items:
        return
    pair = session.get(IdentityCandidate, candidate_id)
    groups = []
    if pair is not None:
        for side in (pair.entity_id, pair.candidate_entity_id):
            group = question_pairs(session, [side])
            if group and group not in groups:
                groups.append(group)
    if groups:
        for n in items:
            n.topic_key = f"identity:{groups[0][0]}"  # the question goes on
        for group in groups[1:]:  # an answer split the question in two: each is asked
            if not _unread_items(session, group):
                rest = session.get(IdentityCandidate, group[0])
                if rest is not None:
                    feed_item(session, rest, now)
        return
    for n in items:
        if withdraw:
            n.status, n.withdrawn_at = "withdrawn", now
        else:
            n.status, n.read_at = "read", now


def record_pair(
    session: Session,
    user_id: UUID,
    entity_id: UUID,
    profile: Profile,
    mention: Mention,
    features: dict[str, object],
    score: float,
    band: Band,
    policy: Policy,
    now: datetime,
) -> IdentityCandidate | None:
    """Upsert the pair's candidate row; returns it when it now waits for review."""
    other = profile.entity_id
    existing = _pair(session, entity_id, other)
    asks = band is Band.ASK_USER
    if existing is not None:
        if existing.decided_by == "user":
            suppressed = existing.answer == "not_sure" and (
                existing.suppressed_until is None or existing.suppressed_until > now
            )
            if existing.answer != "not_sure" or suppressed or not asks:
                return None  # the user's answer stands (and "Not sure" until it expires)
            existing.answer, existing.suppressed_until = None, None
        elif existing.status == "needs_review" or (existing.status == "separate" and not asks):
            existing.features, existing.score = features, score
            existing.policy_version, existing.updated_at = policy.version, now
            return None
        elif existing.status in ("merged", "rejected"):
            return None
        existing.features, existing.score, existing.band = features, score, band.value
        existing.policy_version = policy.version
        existing.status = "needs_review" if asks else "separate"
        existing.decided_at = None if asks else now
        existing.decided_by = None if asks else "system"
        existing.source_type = mention.source_type.value
        existing.source_item_id = mention.source_item_id
        existing.updated_at = now
        existing.row_version += 1
        session.flush()
        return existing if asks else None
    row = IdentityCandidate(
        id=uuid7(now),
        user_id=user_id,
        entity_id=entity_id,
        candidate_entity_id=other,
        source_type=mention.source_type.value,
        source_item_id=mention.source_item_id,
        features=features,
        score=score,
        band=band.value,
        policy_version=policy.version,
        status="needs_review" if asks else "separate",
        decided_at=None if asks else now,
        decided_by=None if asks else "system",
        created_at=now,
        updated_at=now,
        row_version=1,
    )
    session.add(row)
    session.flush()
    return row if asks else None


def known_namesakes(session: Session, key: str, profiles: list[Profile]) -> bool:
    """Whether two people with this full name are already known to be different: two of the
    candidates have it and an address each, and their pair was kept separate, by the user's
    "different" or by the system (two addresses on one item, a verified address that differs).
    Then the name alone points at neither, and no same-full-name question is asked (M3-26).
    An open question between them, or "Not sure", is not knowing."""
    if not is_full_name(key):
        return False
    holders = [p for p in profiles if key in p.names and p.emails]
    if len(holders) < 2:
        return False
    for i, first in enumerate(holders):
        for second in holders[i + 1 :]:
            kept_apart = session.scalar(
                select(func.count())
                .select_from(IdentityCandidate)
                .where(
                    or_(
                        IdentityCandidate.entity_id.in_(first.member_ids)
                        & IdentityCandidate.candidate_entity_id.in_(second.member_ids),
                        IdentityCandidate.entity_id.in_(second.member_ids)
                        & IdentityCandidate.candidate_entity_id.in_(first.member_ids),
                    ),
                    IdentityCandidate.status == "separate",
                    or_(
                        (IdentityCandidate.decided_by == "user")
                        & (IdentityCandidate.answer == "different"),
                        IdentityCandidate.decided_by == "system",
                    ),
                )
            )
            if kept_apart:
                return True
    return False


def resolve_mention(
    session: Session,
    user_id: UUID,
    mention: Mention,
    now: datetime,
    *,
    policy: Policy | None = None,
    excluded: set[str] | None = None,
    co_mentions: frozenset[str] = frozenset(),
) -> Resolution | None:
    """Resolve one mention to an entity (creating one when needed). None when the mention
    names nobody or names a deleted person. ``co_mentions`` are the identifiers
    (``name:<key>``, ``email:<address>``) of the other people the same document names."""
    policy = policy or load_policy()
    if not mention.has_identifier:
        return None
    lock_identity(session, user_id)  # one resolution per user at a time (``identity.lock``)
    if tombstoned(session, mention):
        return None
    again = _same_mention(session, mention)
    if again is not None:
        add_aliases(session, user_id, again, mention, now)
        return Resolution(again, "SAME_MENTION")

    if mention.is_self:
        me = self_entity(session, user_id, now)
        mine = frozenset({mention.email}) if mention.email else frozenset()
        add_aliases(session, user_id, me.id, mention, now, verified_emails=mine)
        return Resolution(me.id, "IS_SELF")

    login_holder = _by_login(session, mention)
    if login_holder is not None:
        new = add_aliases(session, user_id, login_holder, mention, now)
        if new:
            decide(session, user_id, "link", [login_holder], "GITHUB_LOGIN_EXACT", now,
                   policy_version=policy.version)  # fmt: skip
        return Resolution(login_holder, "GITHUB_LOGIN_EXACT")

    _, rule = policy.rule_for(mention.source_type)
    holder = _by_address(session, mention)
    if holder is not None and (mention.is_role_account or "exact_email" in rule.auto_merge):
        reason = "ROLE_MAILBOX_SAME_ADDRESS" if mention.is_role_account else "EMAIL_EXACT"
        new = add_aliases(session, user_id, holder, mention, now)
        if new:
            decide(session, user_id, "link", [holder], reason, now, policy_version=policy.version)
        return Resolution(holder, reason)

    window = timedelta(days=policy.context_window_days)
    if excluded is None:
        excluded = _self_identifiers(session, user_id, now)
    own = identifiers_of(mention)
    found = context_of(
        session,
        [mention.source_item_id] if mention.source_item_id else [],
        own=own,
        excluded=excluded,
    )
    # People named beside this one in the same document but not resolved yet count too.
    mine_ctx = Context(found.keys, found.others | (co_mentions - own - excluded))
    profiles = []
    for candidate in block(session, mention):
        profile = load_profile(session, candidate, mention.observed_at, window)
        mailbox = mention.is_role_account or profile.is_role_mailbox
        if mailbox and not (mention.email and mention.email in profile.emails):
            continue  # a mailbox and a person (or two mailboxes) are never paired
        profiles.append(profile)
    namesakes = known_namesakes(session, mention.name_key, profiles)
    scored = []
    for profile in profiles:
        theirs = context_of(
            session, profile.item_ids, own=profile_identifiers(profile), excluded=excluded
        )
        features = pair_features(mention, mine_ctx, profile, theirs)
        score = policy.score(features)
        verified = bool(mention.email) and mention.email in profile.verified_emails
        decision = policy.decide(
            features, score, verified_email=verified, known_namesakes=namesakes
        )
        if (
            decision.band is Band.ASK_USER
            and mention.email
            and mention.source_item_id in profile.item_ids
            and profile.emails
            and mention.email not in profile.emails
        ):
            # Two different addresses on one invite or message are two people.
            decision = type(decision)(Band.KEEP_SEPARATE, "CO_OCCURRING_ADDRESSES")
        scored.append((score, features, profile, decision))
    scored.sort(key=lambda s: (-s[0], str(s[2].entity_id)))

    automatic = [s for s in scored if s[3].band is Band.AUTO_MERGE]
    if automatic:
        _, _, profile, decision = automatic[0]
        target = profile.entity_id
        new = add_aliases(session, user_id, target, mention, now)
        if new:
            decide(session, user_id, "link", [target], decision.reason_code, now,
                   policy_version=policy.version)  # fmt: skip
        return Resolution(target, decision.reason_code)

    entity = _new_entity(session, user_id, mention, now)
    add_aliases(session, user_id, entity.id, mention, now)
    reason = scored[0][3].reason_code if scored else "NO_CANDIDATE"
    decide(session, user_id, "create", [entity.id], reason, now, policy_version=policy.version)
    asked = []
    for score, features, profile, decision in scored:
        row = record_pair(
            session, user_id, entity.id, profile, mention, features.as_json(),
            score, decision.band, policy, now,
        )  # fmt: skip
        if row is not None:
            asked.append(row)
    announce(session, asked, now)  # one question for the new person and all they may be
    return Resolution(entity.id, reason, created=True, review=[r.id for r in asked])


def intake_item(session: Session, user_id: UUID, item_id: UUID, now: datetime) -> int:
    """Resolve the item's connector observations; aliases the item no longer states go.
    Returns how many mentions were resolved."""
    lock_identity(session, user_id)  # before the stale aliases are read (``identity.lock``)
    mentions = observation_mentions(session, item_id)
    keep = {pair for m in mentions for pair in _hashes(m)}
    stale = select(EntityAlias.id).where(
        EntityAlias.source_item_id == item_id,
        EntityAlias.origin == Origin.OBSERVATION.value,
    )
    if keep:
        stale = stale.where(tuple_(EntityAlias.alias_type, EntityAlias.value_hash).not_in(keep))
    stale_ids = list(session.scalars(stale))
    if stale_ids:
        session.execute(delete(EntityAlias).where(EntityAlias.id.in_(stale_ids)))
    policy = load_policy()
    excluded = _self_identifiers(session, user_id, now) if mentions else set()
    resolved = 0
    for mention in mentions:
        found = resolve_mention(session, user_id, mention, now, policy=policy, excluded=excluded)
        if found is not None:
            resolved += 1
    return resolved


def canonical(session: Session, entity_id: UUID) -> UUID:
    return canonical_id(session, entity_id)
