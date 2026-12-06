"""Suggestion delivery: detect → time → gate → score → show at most one in-app card.

The card is pulled when the app asks for it (``current``), so delivery is in-app only and
needs no worker. A card that was shown is **revalidated every time it is read**: the need is
derived again and the gates that protect correctness run again (authorization, freshness,
conflict, unresolved). A card that no longer holds is withdrawn and its text redacted.
Deleting a source item withdraws every card that cites it (``withdraw_item``).
"""

import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import Suggestion, SuggestionEvidence, User, UserProfile
from autonoetic.db.outbox import add_event
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunSpec, Steps, record_run
from autonoetic.suggestions.detector import HORIZON, LEAD, RULES, Need, detect
from autonoetic.suggestions.gates import (
    GATES,
    MINIMAL_WITHIN,
    PER_DAY,
    PER_SESSION,
    SAME_TOPIC,
    SILENT_BELOW,
    WEIGHTS,
    Delivery,
    Gate,
    eligible,
    first_failure,
    score,
)

WITHDRAWN_TEXT = {
    "evidence_deleted": "A source it cited was deleted.",
    "evidence_unavailable": "A source it cited can no longer be used.",
    "out_of_date": "Its evidence may be out of date.",
    "conflict": "Its sources now disagree.",
    "resolved": "What it was about is no longer open.",
    "changed": "What it was about has changed.",
}
REVALIDATE: tuple[Gate, ...] = ("authorization", "freshness", "conflict", "unresolved")
FAILURE_REASON = {
    "authorization": "evidence_unavailable",
    "freshness": "out_of_date",
    "conflict": "conflict",
    "unresolved": "resolved",
}
HISTORY_LIMIT = 50
LIMITS = {"per_session": PER_SESSION, "per_day": PER_DAY}


def suggestion_config() -> tuple[str, dict[str, Any]]:
    """The configuration version of a suggestion run (QUAL-06)."""
    return config_version(
        "suggestion",
        {
            "rules": sorted(RULES),
            "gates": list(GATES),
            "weights": WEIGHTS,
            "thresholds": {
                "silent_below": SILENT_BELOW,
                "same_topic_s": SAME_TOPIC.total_seconds(),
                "minimal_within_s": MINIMAL_WITHIN.total_seconds(),
            },
            "lead_s": {k: v.total_seconds() for k, v in sorted(LEAD.items())},
            "horizon_s": {k: v.total_seconds() for k, v in sorted(HORIZON.items())},
            "limits": LIMITS,
        },
    )


@dataclass(frozen=True)
class Decision:
    suggestion: Suggestion | None
    reason: str  # shown | off | budget | nothing_due | <gate> | low_score


def _settings(session: Session, user_id: UUID) -> tuple[str, str]:
    profile = session.get(UserProfile, user_id)
    user = session.get(User, user_id)
    mode = profile.notification_mode if profile else "balanced"
    return mode, (user.timezone if user else "UTC")


def _event(event_type: EventType, s: Suggestion, now: datetime) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=s.user_id,
        aggregate_type="suggestion",
        aggregate_id=s.id,
        aggregate_version=s.row_version,
        occurred_at=now,
        payload={"suggestion_id": str(s.id), "rule": s.rule, "status": s.status},
    )


def _set_status(
    session: Session, s: Suggestion, status: str, now: datetime, reason: str | None = None
) -> None:
    s.status = status
    s.status_reason = reason
    s.updated_at = now
    s.row_version += 1
    add_event(session, _event(EventType.SUGGESTION_OUTCOME, s, now), created_at=now)


def withdraw(session: Session, s: Suggestion, reason: str, now: datetime) -> None:
    """Withdraw a card and redact everything derived from its sources."""
    s.title = "Withdrawn suggestion"
    s.body = WITHDRAWN_TEXT.get(reason, WITHDRAWN_TEXT["changed"])
    s.why_now = "It is no longer shown."
    s.action_label = None
    s.action_href = None
    session.execute(delete(SuggestionEvidence).where(SuggestionEvidence.suggestion_id == s.id))
    _set_status(session, s, "withdrawn", now, reason)


def _find(session: Session, s: Suggestion, now: datetime, timezone: str) -> Need | None:
    for need in detect(session, now, timezone, requested=True):
        if need.topic_key == s.topic_key:
            return need
    return None


def revalidate(session: Session, s: Suggestion, now: datetime, timezone: str, mode: str) -> bool:
    """True if the shown card still holds; otherwise it is expired or withdrawn here."""
    if s.status != "shown":
        return False
    if s.due_at <= now:
        _set_status(session, s, "expired", now)
        return False
    need = _find(session, s, now, timezone)
    if need is None:
        withdraw(session, s, "resolved", now)
        return False
    gate = first_failure(session, need, Delivery(now, mode, s.auth_session_id), gates=REVALIDATE)
    if gate is not None:
        withdraw(session, s, FAILURE_REASON[gate], now)
        return False
    if need.state_hash != s.state_hash:
        withdraw(session, s, "changed", now)
        return False
    return True


def _deliver(
    session: Session, need: Need, *, user_id: UUID, d: Delivery, value: float
) -> Suggestion:
    s = Suggestion(
        id=uuid7(d.now),
        user_id=user_id,
        auth_session_id=d.auth_session_id,
        rule=need.rule,
        topic_key=need.topic_key,
        state_hash=need.state_hash,
        title=need.title[:300],
        body=need.body[:1000],
        why_now=need.why_now[:300],
        action_label=need.action_label,
        action_href=need.action_href,
        score=value,
        components={k: round(v, 4) for k, v in need.components.items()},
        requested=d.requested,
        status="shown",
        status_reason=None,
        due_at=need.due_at,
        snoozed_until=None,
        delivered_at=d.now,
        updated_at=d.now,
        row_version=1,
    )
    session.add(s)
    session.flush()
    for ordinal, item in enumerate(need.evidence):
        session.add(
            SuggestionEvidence(
                suggestion_id=s.id,
                ordinal=ordinal,
                evidence_kind=item.kind,
                evidence_ref=item.ref,
                source_item_id=item.source_item_id,
                label=item.label[:300],
                user_id=user_id,
            )
        )
    add_event(session, _event(EventType.SUGGESTION_DELIVERED, s, d.now), created_at=d.now)
    return s


def current(
    session: Session, *, user_id: UUID, auth_session_id: UUID, now: datetime, requested: bool
) -> Decision:
    """The card for this session: the one already shown (revalidated), or a new one."""
    mode, timezone = _settings(session, user_id)
    if mode == "off":
        return Decision(None, "off")
    shown = session.scalars(
        select(Suggestion)
        .where(Suggestion.auth_session_id == auth_session_id)
        .order_by(Suggestion.delivered_at.desc(), Suggestion.id)
    ).all()
    for s in shown:
        if s.status == "shown" and revalidate(session, s, now, timezone, mode):
            return Decision(s, "shown")
    if shown:
        return Decision(None, "budget")
    d = Delivery(now=now, mode=mode, auth_session_id=auth_session_id, requested=requested)
    started = time.perf_counter()
    steps = Steps()
    with steps.step("detect"):
        needs = detect(session, now, timezone, requested=requested)
    candidates: list[tuple[float, Need]] = []
    failures: list[str] = []
    with steps.step("gate"):
        for need in needs:
            gate = first_failure(session, need, d)
            if gate is not None:
                failures.append(gate)
                continue
            value = score(need)
            if value < SILENT_BELOW:
                failures.append("low_score")
                continue
            candidates.append((value, need))
    delivered: Suggestion | None = None
    if not needs:
        reason = "nothing_due"
    elif not candidates:
        reason = "budget" if "budget" in failures else failures[0]
    else:
        candidates.sort(key=lambda c: (-c[0], c[1].due_at, c[1].topic_key))
        value, need = candidates[0]
        with steps.step("deliver"):
            delivered = _deliver(session, need, user_id=user_id, d=d, value=value)
        reason = "shown"
    version, config = suggestion_config()
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="user" if requested else "system",
            config_version=version,
            config=config,
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason=reason,
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "requested": requested,
            "needs": dict(sorted(Counter(n.rule for n in needs).items())),
            "gate_failures": dict(sorted(Counter(failures).items())),
            "candidates": len(candidates),
            "suggestion_id": str(delivered.id) if delivered else None,
            "rule": delivered.rule if delivered else None,
        },
        started_at=now,
        now=now,
    )
    if delivered is not None:
        delivered.run_id = run.id
    return Decision(delivered, reason)


def history(session: Session, *, user_id: UUID, now: datetime) -> list[Suggestion]:
    """Every card shown, newest first. A card whose evidence is no longer eligible is
    withdrawn as it is listed, so history never shows text from a source that can't be used."""
    mode, timezone = _settings(session, user_id)
    rows = session.scalars(
        select(Suggestion)
        .order_by(Suggestion.delivered_at.desc(), Suggestion.id)
        .limit(HISTORY_LIMIT)
    ).all()
    for s in rows:
        if s.status == "shown":
            revalidate(session, s, now, timezone, mode)
        elif s.status != "withdrawn":
            refs = [(e.evidence_kind, e.evidence_ref) for e in evidence_of(session, s.id)]
            if not eligible(session, refs, now, include_history=True):
                withdraw(session, s, "evidence_unavailable", now)
    return list(rows)


def evidence_of(session: Session, suggestion_id: UUID) -> list[SuggestionEvidence]:
    return list(
        session.scalars(
            select(SuggestionEvidence)
            .where(SuggestionEvidence.suggestion_id == suggestion_id)
            .order_by(SuggestionEvidence.ordinal)
        )
    )


class SuggestionClosedError(Exception):
    """The card was withdrawn or expired; it can't be accepted, snoozed or dismissed."""


def record_outcome(
    session: Session,
    s: Suggestion,
    outcome: str,
    now: datetime,
    *,
    snooze_hours: int | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """accept, snooze (default 24 h) or dismiss ("Don't suggest this": the topic is blocked).
    Dismissing because there are too many suggestions also switches to Minimal mode."""
    if s.status in ("withdrawn", "expired"):
        raise SuggestionClosedError(str(s.id))
    result: dict[str, object] = {}
    if outcome == "accept":
        _set_status(session, s, "accepted", now)
    elif outcome == "snooze":
        s.snoozed_until = now + timedelta(hours=snooze_hours or 24)
        _set_status(session, s, "snoozed", now)
        result["snoozed_until"] = s.snoozed_until.isoformat()
    else:
        _set_status(session, s, "dismissed", now, reason)
        if reason == "too_many":
            result["notification_mode"] = fewer(session, s.user_id)
    result["status"] = s.status
    return result


def fewer(session: Session, user_id: UUID) -> str:
    """ "Fewer suggestions": Balanced or High becomes Minimal; Off and Minimal stay."""
    profile = session.get(UserProfile, user_id)
    if profile is None:
        return "minimal"
    if profile.notification_mode in ("balanced", "high"):
        profile.notification_mode = "minimal"
        profile.row_version += 1
    return profile.notification_mode


def withdraw_item(session: Session, *, item_id: UUID, now: datetime) -> int:
    """Deletion: every card citing the item is withdrawn and its evidence rows removed."""
    ids = set(
        session.scalars(
            select(SuggestionEvidence.suggestion_id).where(
                SuggestionEvidence.source_item_id == item_id
            )
        )
    )
    for suggestion_id in sorted(ids, key=str):
        s = session.get(Suggestion, suggestion_id)
        if s is not None:
            withdraw(session, s, "evidence_deleted", now)
    return len(ids)


def suggestion_residue(session: Session, item_id: UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(SuggestionEvidence)
            .where(SuggestionEvidence.source_item_id == item_id)
        )
        or 0
    )
