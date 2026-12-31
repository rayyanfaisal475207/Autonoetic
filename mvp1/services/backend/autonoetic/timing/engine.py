"""The Timing Engine (C24): when and where a candidate is delivered (REQ-4.15-09).

:func:`decide` is pure: it reads only its arguments and returns a ``TimingDecision`` v1
contract. The service gathers the inputs (``timing/inputs.py``) and stores the result
(``timing/store.py``).

Rule order (main plan, *Timing Engine (C24)*):

1. **"Suggest now"** bypasses this stage only (REQ-4.15-14): the card is shown in the app at
   once (``in_app_only`` with ``SUGGEST_NOW``), whatever the timing rules say. The gates, the
   budget gate included, ran before it.
2. **Hard constraint: mode Off** → ``in_app_only``. Off never interrupts. A type whose
   channel is ``record`` (``catchup_due`` in MVP 3) → ``suppress(RECORDED_ONLY)``.
3. **Latest useful time.** ``t_latest`` = due − the type's ``latest_before``; past it →
   ``suppress(EXPIRED)``.
4. **Stale goals** (REQ-4.15-11): an item that may only be a check-in and is not one →
   ``suppress(CHECK_IN_ONLY)``; a check-in itself never interrupts.
5. **Weak need, low band, in-app channels** (REQ-4.15-03, -08, -10): a need below
   ``suppress_below`` or a score below the insight band is suppressed ("good timing with weak
   need is suppressed"); an uncertain need, an insight-band score, an evidence package that is
   not sufficient, Minimal mode and in-app-only types → ``in_app_only``.
6. **Target time**: now, or due − the type's default lead time when that is later.
7. **Hard constraints: quiet hours and busy events.** A target in quiet hours moves to their
   end (or, for meeting briefs, to the previous evening); a target in a busy event moves to its
   end. Only a critical item interrupts a busy event, and only a critical item whose user opted
   in interrupts quiet hours (REQ-4.16-03, ``critical_opt_in``). No slot before ``t_latest`` →
   ``in_app_only`` (converted to a feed item).
8. **Poor timing is delayed**: below ``delay_below`` the slot moves clear of busy blocks when
   that is still before ``t_latest``.
9. **Receptiveness** (MVP 4): the hook is called only when enabled; it is off.
10. **Budget**: the mode's interruptions for the slot's local day are used up →
    ``bundle_into`` the next digest when there is one, otherwise ``in_app_only``.
11. The slot is now → ``deliver_now``; later → ``schedule_at``.

``timing_confidence = window_fit × receptiveness_prior × (1 − conflict_penalty)`` at the
decided moment: the slot for ``schedule_at``, now otherwise.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.notifications import DeliveryLevel, NotificationMode
from autonoetic_contracts.proactive import (
    CHECK_IN_NEED_TYPES,
    TimingComponents,
    TimingDecision,
    TimingKind,
)

from autonoetic.timing.config import TimingConfig
from autonoetic.timing.windows import Busy, QuietHours

# Reason codes (ReasonCode: upper snake case).
SUGGEST_NOW = "SUGGEST_NOW"
MODE_OFF = "MODE_OFF"
MODE_MINIMAL = "MODE_MINIMAL"
EXPIRED = "EXPIRED"
CHECK_IN_ONLY = "CHECK_IN_ONLY"
CHECK_IN = "GOAL_CHECK_IN"
WEAK_NEED = "WEAK_NEED"
BELOW_INSIGHT_BAND = "BELOW_INSIGHT_BAND"
UNCERTAIN_NEED = "UNCERTAIN_NEED"
INSIGHT_BAND = "INSIGHT_BAND"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
IN_APP_TYPE = "IN_APP_TYPE"
RECORDED_ONLY = "RECORDED_ONLY"
LEAD_TIME = "LEAD_TIME"
QUIET_HOURS = "QUIET_HOURS"
PREVIOUS_EVENING = "PREVIOUS_EVENING"
BUSY_EVENT = "BUSY_EVENT"
CRITICAL_OVERRIDE = "CRITICAL_OVERRIDE"
NO_ALLOWED_SLOT = "NO_ALLOWED_SLOT"
POOR_TIMING_DELAYED = "POOR_TIMING_DELAYED"
RECEPTIVE_WINDOW = "RECEPTIVE_WINDOW"
BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
ALLOWED_NOW = "ALLOWED_NOW"
SNOOZE_ENDED = "SNOOZE_ENDED"


@dataclass(frozen=True)
class TimingItem:
    """One candidate, as the timing stage sees it."""

    candidate_id: UUID
    need_type: str
    due_at: datetime  # the event start, deadline or due time the need is about
    p_score: float
    urgency: float = 0.0
    impact: float = 0.0
    need_confidence: float = 1.0  # v0's needs have no confidence: detected
    evidence_sufficient: bool = True  # the evidence package (M3-11); v0: sufficient
    check_in_only: bool = False  # the goal is changed, abandoned or awaiting a decision
    requested: bool = False  # "Suggest now"
    extra_reasons: tuple[str, ...] = ()  # e.g. SNOOZE_ENDED on re-entry


class Receptiveness(Protocol):
    """The MVP 4 adjustment (REQ-4.15-09): a receptive moment in [earliest, latest] and its
    prior, or None to keep the target."""

    def adjust(
        self, earliest: datetime, latest: datetime
    ) -> tuple[datetime, float] | None: ...  # pragma: no cover - a protocol


@dataclass(frozen=True)
class TimingContext:
    """The user's state the decision reads."""

    now: datetime
    timezone: str
    mode: NotificationMode
    quiet: QuietHours | None = None
    critical_opt_in: bool = False
    busy: Busy = field(default_factory=Busy)
    interruptions: Sequence[datetime] = ()  # delivered interruptions, for the daily budget
    digest_id: UUID | None = None  # the next email digest, when the user has one (M3-14)
    preferred: Sequence[tuple[datetime, datetime]] = ()  # active preferred_work_window (M3-07)
    receptiveness: Receptiveness | None = None
    # Timing feedback (M3-15): per (need type, local three-hour bin), how many suggestions the
    # user snoozed or put off there lately. Read only when receptiveness is enabled (MVP 4),
    # for the receptiveness adjustment; empty otherwise, and no v1 rule reads it yet.
    deferrals: Mapping[tuple[str, int], int] = field(default_factory=dict)


def level_of(item: TimingItem, ctx: TimingContext, config: TimingConfig) -> DeliveryLevel:
    """The delivery band of REQ-4.15-08. Critical also needs urgency, impact and opt-in."""
    p = item.p_score
    if p < config.band_insight:
        return DeliveryLevel.SILENT
    if p < config.band_normal:
        return DeliveryLevel.INSIGHT
    if p < config.band_high:
        return DeliveryLevel.NORMAL
    if (
        item.urgency >= config.critical_urgency
        and item.impact >= config.critical_impact
        and ctx.critical_opt_in
    ):
        return DeliveryLevel.CRITICAL
    return DeliveryLevel.HIGH


class _Decider:
    def __init__(self, item: TimingItem, ctx: TimingContext, config: TimingConfig) -> None:
        self.item, self.ctx, self.config = item, ctx, config
        self.reasons: list[str] = list(item.extra_reasons)
        self.prior = config.prior_unknown
        self.receptive = False
        need = config.need(item.need_type)
        self.need = need
        self.t_latest = item.due_at - need.latest_before

    # --- timing confidence --------------------------------------------------------------------

    def components(self, at: datetime) -> TimingComponents:
        c = self.config
        if any(s <= at < e for s, e in self.ctx.preferred):
            fit = c.fit_preferred
        elif self.ctx.quiet is not None and self.ctx.quiet.contains(at):
            fit = c.fit_outside
        else:
            fit = c.fit_allowed
        penalty = c.conflict_penalty if self.ctx.busy.near(at, c.busy_adjacent) else 0.0
        return TimingComponents(
            window_fit=fit, receptiveness_prior=self.prior, conflict_penalty=penalty
        )

    def make(
        self,
        kind: TimingKind,
        *,
        at: datetime | None = None,
        reason: str | None = None,
        digest_id: UUID | None = None,
    ) -> TimingDecision:
        now = self.ctx.now
        if reason is not None:
            self.reasons.append(reason)
        reasons = list(dict.fromkeys(self.reasons)) or [ALLOWED_NOW]
        comps = self.components(at or now)
        return TimingDecision(
            decision_id=uuid7(now),
            candidate_id=self.item.candidate_id,
            kind=kind,
            scheduled_for=at if kind is TimingKind.SCHEDULE_AT else None,
            digest_id=digest_id,
            suppress_reason=reason if kind is TimingKind.SUPPRESS else None,
            latest_useful_at=self.t_latest,
            timing_confidence=comps.window_fit
            * comps.receptiveness_prior
            * (1.0 - comps.conflict_penalty),
            components=comps,
            reason_codes=reasons[:20],
            receptiveness_applied=self.receptive,
            decided_at=now,
            config_version=self.config.version,
        )

    # --- the slot search ----------------------------------------------------------------------

    def slot(self, target: datetime, *, quiet_ok: bool, busy_ok: bool) -> datetime | None:
        """The first moment at or after ``target`` outside quiet hours and busy blocks (each
        unless allowed), before ``t_latest``; None if there is none."""
        quiet, busy = self.ctx.quiet, self.ctx.busy
        moment = target
        for _ in range(self.config.max_steps):
            if moment > self.t_latest:
                return None
            if not quiet_ok and quiet is not None and quiet.contains(moment):
                self.reasons.append(QUIET_HOURS)
                moment = quiet.end_after(moment)
                continue
            if not busy_ok and busy.at(moment):
                self.reasons.append(BUSY_EVENT)
                moment = busy.end_after(moment)
                continue
            return moment
        return None

    def previous_evening(self, target: datetime) -> datetime | None:
        """Meeting briefs: when the target falls in quiet hours, the evening before them."""
        quiet = self.ctx.quiet
        if quiet is None or not quiet.contains(target):
            return None
        evening = quiet.start_before(target) - self.config.previous_evening
        if evening < self.ctx.now or quiet.contains(evening):
            return None
        return evening

    def decide(self) -> TimingDecision:
        item, ctx, config, now = self.item, self.ctx, self.config, self.ctx.now
        if item.requested:
            # The user asked in the app: shown there now, outside every timing rule, and never
            # an interruption, so it uses no interruption budget and ignores quiet hours.
            return self.make(TimingKind.IN_APP_ONLY, reason=SUGGEST_NOW)
        if ctx.mode is NotificationMode.OFF:
            return self.make(TimingKind.IN_APP_ONLY, reason=MODE_OFF)
        if self.need.channel == "record":
            return self.make(TimingKind.SUPPRESS, reason=RECORDED_ONLY)
        if now >= self.t_latest:
            return self.make(TimingKind.SUPPRESS, reason=EXPIRED)
        check_in = item.need_type in {t.value for t in CHECK_IN_NEED_TYPES}
        if item.check_in_only and not check_in:
            return self.make(TimingKind.SUPPRESS, reason=CHECK_IN_ONLY)
        if item.need_confidence < config.suppress_below:
            return self.make(TimingKind.SUPPRESS, reason=WEAK_NEED)
        level = level_of(item, ctx, config)
        if level is DeliveryLevel.SILENT:
            return self.make(TimingKind.SUPPRESS, reason=BELOW_INSIGHT_BAND)

        in_app = [
            code
            for code, applies in (
                (MODE_MINIMAL, ctx.mode is NotificationMode.MINIMAL),
                (CHECK_IN, check_in),
                (UNCERTAIN_NEED, item.need_confidence < config.in_app_only_below),
                (INSUFFICIENT_EVIDENCE, not item.evidence_sufficient),
                (INSIGHT_BAND, level is DeliveryLevel.INSIGHT),
                (IN_APP_TYPE, self.need.channel == "in_app"),
            )
            if applies
        ]
        if in_app:
            self.reasons.extend(in_app)
            return self.make(TimingKind.IN_APP_ONLY)

        critical = level is DeliveryLevel.CRITICAL  # urgency, impact and the opt-in
        target = now
        if self.need.lead is not None and item.due_at - self.need.lead > now:
            target = item.due_at - self.need.lead
            self.reasons.append(LEAD_TIME)
        if not critical and self.need.quiet_fallback == "previous_evening":
            evening = self.previous_evening(target)
            if evening is not None:
                target = evening
                self.reasons.extend((QUIET_HOURS, PREVIOUS_EVENING))
        at = self.slot(target, quiet_ok=critical, busy_ok=critical)
        if critical and ((ctx.quiet and ctx.quiet.contains(target)) or ctx.busy.at(target)):
            self.reasons.append(CRITICAL_OVERRIDE)
        if at is None:
            return self.make(TimingKind.IN_APP_ONLY, reason=NO_ALLOWED_SLOT)

        if not critical and self._confidence(at) < config.delay_below:
            later = self.slot(
                ctx.busy.clear_after(at, config.busy_adjacent), quiet_ok=False, busy_ok=False
            )
            if later is not None and self._confidence(later) > self._confidence(at):
                at = later
                self.reasons.append(POOR_TIMING_DELAYED)

        if config.receptiveness_enabled and ctx.receptiveness is not None:
            moved = ctx.receptiveness.adjust(at, self.t_latest - config.receptiveness_buffer)
            if moved is not None:
                when, prior = moved
                if self._allowed(when, critical) and at <= when <= self.t_latest:
                    at, self.prior, self.receptive = when, prior, True
                    self.reasons.append(RECEPTIVE_WINDOW)

        budget = config.interruptions_per_day[ctx.mode]
        if self._used_on(at) >= budget:
            if ctx.digest_id is not None:
                return self.make(
                    TimingKind.BUNDLE_INTO, reason=BUDGET_EXHAUSTED, digest_id=ctx.digest_id
                )
            return self.make(TimingKind.IN_APP_ONLY, reason=BUDGET_EXHAUSTED)
        if at <= now:
            return self.make(TimingKind.DELIVER_NOW)
        return self.make(TimingKind.SCHEDULE_AT, at=at)

    def _confidence(self, at: datetime) -> float:
        c = self.components(at)
        return c.window_fit * c.receptiveness_prior * (1.0 - c.conflict_penalty)

    def _allowed(self, at: datetime, critical: bool) -> bool:
        quiet = self.ctx.quiet
        if not critical and quiet is not None and quiet.contains(at):
            return False
        return critical or not self.ctx.busy.at(at)

    def _used_on(self, at: datetime) -> int:
        zone = ZoneInfo(self.ctx.timezone)
        day = at.astimezone(zone).date()
        return sum(1 for t in self.ctx.interruptions if t.astimezone(zone).date() == day)


def decide(item: TimingItem, ctx: TimingContext, config: TimingConfig) -> TimingDecision:
    """The timing decision for one candidate."""
    return _Decider(item, ctx, config).decide()


def suppressed(
    item: TimingItem, ctx: TimingContext, config: TimingConfig, reason: str
) -> TimingDecision:
    """A candidate stopped before timing (a failed gate, a low score, a lower rank): recorded
    as ``suppress`` with that reason, so every candidate has its timing record."""
    return _Decider(item, ctx, config).make(TimingKind.SUPPRESS, reason=reason)


def interrupts_at(decision: TimingDecision) -> datetime | None:
    """When the decision would interrupt the user: now for ``deliver_now``, the slot for
    ``schedule_at``; None for the kinds that never interrupt."""
    if decision.kind is TimingKind.DELIVER_NOW:
        return decision.decided_at
    if decision.kind is TimingKind.SCHEDULE_AT:
        return decision.scheduled_for
    return None


SHOWN_NOW = frozenset({TimingKind.DELIVER_NOW, TimingKind.IN_APP_ONLY})
"""The kinds whose card the app shows when it asks now (the in-app channel)."""

__all__ = [
    "SHOWN_NOW",
    "Receptiveness",
    "TimingContext",
    "TimingItem",
    "decide",
    "interrupts_at",
    "level_of",
    "suppressed",
]
