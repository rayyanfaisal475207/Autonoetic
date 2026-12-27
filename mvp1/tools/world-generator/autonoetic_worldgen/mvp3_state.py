"""A world at a moment, with its MVP 3 parts: goals, tasks, contacts, repositories, the user's
activity, quiet hours and free time (M3-19).

:class:`Mvp3State` wraps MVP 2's state (documents, calendar, Gmail, Drive) and adds what the
proactive and planning gold needs. A counterfactual variant is the same world with one
:class:`Override`.

**Free time.** Three measures, so a planning case never depends on how a scheduler rounds:

* ``loose``: hours outside quiet hours and busy events, the "available time" of REQ-4.13-07;
* ``capped``: the same, with at most four hours a day for one goal (two sessions of 120
  minutes, REQ-4.13-08);
* ``strict``: the user's own planning hours, clear of busy events with 15-minute buffers, in
  stretches of at least 45 minutes, with the same daily cap.
"""

import copy
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import cached_property
from typing import Any
from zoneinfo import ZoneInfo

from autonoetic_contracts.goals import CheckpointReport, GoalStatus
from autonoetic_contracts.notifications import NotificationMode
from autonoetic_contracts.worlds import StepKind

from autonoetic_worldgen.meetings import World
from autonoetic_worldgen.mvp2_state import Known, Resolution
from autonoetic_worldgen.mvp3_sources import Fixtures
from autonoetic_worldgen.mvp3_spec import DAYS, GoalSpec, MilestoneSpec, Mvp3Spec

Interval = tuple[datetime, datetime]
DAILY_CAP_HOURS = 4.0  # two sessions of 120 minutes for one goal (REQ-4.13-08, P)
SESSION_MINUTES = (45, 120)
BUFFER = timedelta(minutes=15)
FIXTURE_PREFIXES = ("tasks:", "contacts:", "github:")


def subtract(intervals: list[Interval], holes: list[Interval]) -> list[Interval]:
    out = list(intervals)
    for hole_start, hole_end in holes:
        cut: list[Interval] = []
        for start, end in out:
            if hole_end <= start or hole_start >= end:
                cut.append((start, end))
                continue
            if start < hole_start:
                cut.append((start, hole_start))
            if hole_end < end:
                cut.append((hole_end, end))
        out = cut
    return sorted(out)


def intersect(intervals: list[Interval], others: list[Interval]) -> list[Interval]:
    found = [(max(a, c), min(b, d)) for a, b in intervals for c, d in others]
    return sorted((a, b) for a, b in found if a < b)


def hours(intervals: list[Interval]) -> float:
    return sum((b - a).total_seconds() for a, b in intervals) / 3600


@dataclass(frozen=True)
class Instance:
    """One event (or one occurrence of a recurring one) as the calendar shows it."""

    event_id: str
    series_id: str
    calendar_id: str
    start: datetime
    end: datetime
    since: datetime  # the calendar shows it like this from here on
    resource: dict[str, Any]
    changed: bool = False  # by a counterfactual change, so no built file shows it

    @property
    def cancelled(self) -> bool:
        return self.resource.get("status") == "cancelled"


@dataclass(frozen=True)
class Activity:
    """One normalized activity of the user (contracts ``ActivityEvent``)."""

    at: datetime
    type: str
    source_type: str
    source: str
    goals: tuple[str, ...] = ()
    project: str | None = None
    until: datetime | None = None
    duration_s: int | None = None
    duration_kind: str = "none"
    attributes: tuple[tuple[str, Any], ...] = ()
    changed: bool = False  # by a counterfactual change, so no built file shows it


@dataclass(frozen=True)
class Override:
    """What a counterfactual variant changes, from ``since`` on."""

    since: datetime | None = None
    mode: NotificationMode | None = None
    mute: str | None = None
    brief_viewed: str | None = None
    cancelled: str | None = None
    commitment_done: str | None = None
    goal_status: tuple[str, GoalStatus] | None = None
    milestone_done: str | None = None
    goal_activity: str | None = None
    suggested: str | None = None
    lost: frozenset[str] = frozenset()
    remaining: tuple[str, float] | None = None


@dataclass
class Mvp3State:
    world: World
    spec: Mvp3Spec
    fixtures: Fixtures
    override: Override = field(default_factory=Override)

    def __post_init__(self) -> None:
        self.mvp2 = self.world.state()
        self.bundle = self.world.bundle
        self.zone = ZoneInfo(self.bundle.world.timezone)
        self.goals = {g.goal_id: g for g in self.spec.profile.goals}
        self.milestones = {
            m.milestone_id: (g, m) for g in self.spec.profile.goals for m in g.milestones
        }
        self.me = next(p for p in self.bundle.persona.people if p.is_self)
        self.tasks = {t.key: t for t in self.spec.tasks.tasks}
        self._history: dict[str, list[tuple[datetime, Resolution]]] = {}
        self._instances: dict[datetime, list[Instance]] = {}

    def with_override(self, override: Override) -> "Mvp3State":
        return replace(self, override=override)

    # --- time ---------------------------------------------------------------------------------

    def local(self, moment: datetime) -> datetime:
        return moment.astimezone(self.zone)

    def at_local(self, day: date, clock: time) -> datetime:
        return datetime.combine(day, clock, tzinfo=self.zone).astimezone(UTC)

    def day_end(self, day: date) -> datetime:
        return self.at_local(day + timedelta(days=1), time(0))

    def _days(self, start: datetime, end: datetime) -> list[date]:
        first, last = self.local(start).date(), self.local(end).date()
        return [first + timedelta(days=i) for i in range((last - first).days + 1)]

    def quiet(self, start: datetime, end: datetime) -> list[Interval]:
        q = self.spec.profile.quiet_hours
        crosses = q.end <= q.start
        found = []
        for day in [self.local(start).date() - timedelta(days=1), *self._days(start, end)]:
            close = day + timedelta(days=1) if crosses else day
            found.append((self.at_local(day, q.start), self.at_local(close, q.end)))
        return intersect(found, [(start, end)])

    def in_quiet(self, at: datetime) -> bool:
        return bool(self.quiet(at, at + timedelta(seconds=1)))

    def busy(self, at: datetime, start: datetime, end: datetime) -> list[Interval]:
        """Busy time as known at ``at``: timed events of the selected calendars and the work
        sessions of accepted plans."""
        found = [(i.start, i.end) for i in self.instances(at) if not i.cancelled]
        found += [
            (s.start, s.end) for s in self.spec.activity.planned_sessions if s.accepted_at <= at
        ]
        return intersect(sorted(found), [(start, end)])

    def free(self, at: datetime, end: datetime) -> list[Interval]:
        """Outside quiet hours and busy events, from ``at`` to ``end``."""
        if end <= at:
            return []
        return subtract([(at, end)], [*self.quiet(at, end), *self.busy(at, at, end)])

    def _capped(self, intervals: list[Interval]) -> float:
        per_day: dict[date, float] = {}
        for start, end in intervals:
            for day in self._days(start, end):
                window = [(self.at_local(day, time(0)), self.day_end(day))]
                part = hours(intersect([(start, end)], window))
                per_day[day] = per_day.get(day, 0.0) + part
        return sum(min(DAILY_CAP_HOURS, h) for h in per_day.values())

    def strict_windows(self, at: datetime, end: datetime) -> list[Interval]:
        if end <= at:
            return []
        planned: list[Interval] = []
        for day in self._days(at, end):
            planned += [
                (self.at_local(day, w.start), self.at_local(day, w.end))
                for w in self.spec.profile.planning_hours
                if DAYS[day.weekday()] in w.days
            ]
        busy = [(a - BUFFER, b + BUFFER) for a, b in self.busy(at, at, end)]
        clear = subtract(intersect(planned, [(at, end)]), [*busy, *self.quiet(at, end)])
        return [(a, b) for a, b in clear if b - a >= timedelta(minutes=SESSION_MINUTES[0])]

    def placeable(self, at: datetime, end: datetime, *, goals: int = 1) -> float:
        """The most hours a valid plan can place in the strict windows: sessions of
        ``SESSION_MINUTES``, ``BUFFER`` between two sessions in one window (the windows already
        keep it from busy time), at most two sessions per goal per day and ``DAILY_CAP_HOURS``
        per goal per day (REQ-4.13-08). ``strict`` counts every free minute, which no plan can
        fill once a window holds two sessions; this is the planner's best, so a gold shortfall
        measured against it is one an optimal plan reaches."""
        low, high = SESSION_MINUTES
        gap = BUFFER.total_seconds() / 60
        gains: dict[date, list[float]] = {}
        for start, stop in self.strict_windows(at, end):
            width = (stop - start).total_seconds() / 60
            filled, n = 0.0, 1
            while n * low + (n - 1) * gap <= width:
                reach = min(n * high, width - (n - 1) * gap)
                if reach <= filled:
                    break
                gains.setdefault(self.local(start).date(), []).append(reach - filled)
                filled, n = reach, n + 1
        cap = DAILY_CAP_HOURS * 60 * goals
        per_day = 2 * goals  # two sessions per goal per day (REQ-4.13-08)
        total = sum(min(cap, sum(sorted(g, reverse=True)[:per_day])) for g in gains.values())
        return round(total / 60, 2)

    def availability(self, at: datetime, end: datetime) -> dict[str, float]:
        free = self.free(at, end)
        return {
            "strict": round(self._capped(self.strict_windows(at, end)), 2),
            "capped": round(self._capped(free), 2),
            "loose": round(hours(free), 2),
        }

    # --- calendar -----------------------------------------------------------------------------

    @cached_property
    def _selected(self) -> set[str]:
        return {c.id for c in self.bundle.calendar.calendars if c.selected_in_world}

    @cached_property
    def _connected(self) -> datetime:
        return next(s.at for s in self.bundle.timeline.steps if s.kind is StepKind.CONNECT_CALENDAR)

    def _raw_events(self, at: datetime) -> dict[str, tuple[str, dict[str, Any], datetime]]:
        """Event ID -> (calendar, resource, since) with the changes up to ``at`` applied."""
        if at < self._connected:
            return {}
        found = {
            e["id"]: (calendar, copy.deepcopy(e), self._connected)
            for calendar, events in self.bundle.calendar.events.items()
            if calendar in self._selected
            for e in events
        }
        changes = {c.change_id: c for c in self.bundle.calendar.changes}
        for step in self.bundle.timeline.steps:
            if step.calendar_change is None or step.at > at:
                continue
            change = changes[step.calendar_change]
            if change.calendar_id not in self._selected:
                continue
            _, old, _ = found.get(change.event["id"], ("", {}, self._connected))
            merged = {**old, **copy.deepcopy(change.event)}
            found[change.event["id"]] = (change.calendar_id, merged, step.at)
        return found

    def instances(self, at: datetime) -> list[Instance]:
        """Every timed event the app knows at ``at``, recurring ones expanded."""
        if at not in self._instances:
            self._instances[at] = self._expand(at)
        return self._instances[at]

    def _expand(self, at: datetime) -> list[Instance]:
        raw = self._raw_events(at)
        moved = {
            (e["recurringEventId"], _moment(e["originalStartTime"])): key
            for key, (_, e, _) in raw.items()
            if e.get("recurringEventId") and e.get("originalStartTime")
        }
        out: list[Instance] = []
        for key, (calendar, event, since) in raw.items():
            if event.get("recurrence"):
                out += [
                    Instance(
                        f"{key}_{start.astimezone(UTC):%Y%m%dT%H%M%SZ}", key, calendar,
                        start, end, since, event,
                    )
                    for start, end in self._occurrences(event)
                    if (key, start) not in moved
                ]  # fmt: skip
                continue
            start, end = _moment(event.get("start")), _moment(event.get("end"))
            if start is None and event.get("originalStartTime"):
                start = end = _moment(event["originalStartTime"])  # a cancelled occurrence
            if start is None or end is None:
                continue  # an all-day event is not busy time
            series = event.get("recurringEventId", key)
            if series != key and series in raw:
                parent = {k: v for k, v in raw[series][1].items() if k != "recurrence"}
                event = {**parent, **event}
            out.append(Instance(key, series, calendar, start, end, since, event))
        gone = self.override.cancelled
        if gone and at >= (self.override.since or at):
            out = [
                replace(i, resource={**i.resource, "status": "cancelled"}, changed=True)
                if i.event_id == gone
                else i
                for i in out
            ]
        return sorted(out, key=lambda i: (i.start, i.event_id))

    def _occurrences(self, event: dict[str, Any]) -> list[Interval]:
        rule = dict(
            part.split("=") for part in event["recurrence"][0].removeprefix("RRULE:").split(";")
        )
        start, end = _moment(event["start"]), _moment(event["end"])
        if rule["FREQ"] != "WEEKLY" or start is None or end is None:
            raise ValueError(f"{event['id']}: only weekly recurrence is supported")
        first, length = self.local(start), end - start
        found = []
        for week in range(int(rule["COUNT"])):
            day = first.date() + timedelta(weeks=week * int(rule.get("INTERVAL", 1)))
            begin = self.at_local(day, first.time())  # the wall-clock time stays over DST
            found.append((begin, begin + length))
        return found

    def instance(self, event_id: str, at: datetime) -> Instance | None:
        return next((i for i in self.instances(at) if i.event_id == event_id), None)

    def others(self, instance: Instance) -> list[str]:
        """The other participants' addresses."""
        return [
            a["email"]
            for a in instance.resource.get("attendees", [])
            if a.get("email") != self.me.email and not a.get("self")
        ]

    # --- sources and facts --------------------------------------------------------------------

    def known(self, source: str, at: datetime) -> Known:
        if source in self.override.lost and at >= (self.override.since or at):
            return Known("absent", why="permission_lost")
        if source.startswith(FIXTURE_PREFIXES):
            revision = self.fixtures.at(source, at)
            if revision is None:
                return Known("absent", why="not_yet")
            return Known("current", revision.at)
        return self.mvp2.known(source, at)

    def history(self, fact_id: str) -> list[tuple[datetime, Resolution]]:
        if fact_id not in self._history:
            self._history[fact_id] = self.mvp2.history(fact_id)
        return self._history[fact_id]

    def resolution(self, fact_id: str, at: datetime) -> Resolution:
        if self.override.lost and at >= (self.override.since or at):
            fact = self.bundle.fact(fact_id)
            if all(s in self.override.lost for st in fact.statements for s in st.stated_in):
                return Resolution("unknown", [], [], [])
        return self.mvp2.resolve(fact_id, at)

    # --- goals --------------------------------------------------------------------------------

    def goal_status(self, goal_id: str, at: datetime) -> GoalStatus | None:
        goal = self.goals[goal_id]
        if at < goal.created_at:
            return None
        changed = self.override.goal_status
        if changed and changed[0] == goal_id and at >= (self.override.since or at):
            return changed[1]
        status = GoalStatus.ACTIVE if at >= goal.confirmed_at else GoalStatus.DRAFT
        for change in goal.changes:
            if change.at <= at:
                status = change.status
        return status

    def active_goals(self, at: datetime) -> list[GoalSpec]:
        return [
            g for g in self.goals.values() if self.goal_status(g.goal_id, at) is GoalStatus.ACTIVE
        ]

    def project_goals(self, project: str | None) -> list[GoalSpec]:
        return [g for g in self.goals.values() if project and g.project == project]

    def milestone_due(self, milestone: MilestoneSpec, at: datetime) -> date | None:
        due = milestone.due
        for change in milestone.due_changes:
            if change.at <= at:
                due = change.due
        return due

    def milestone_done(self, milestone: MilestoneSpec, at: datetime) -> bool:
        if self.override.milestone_done == milestone.milestone_id and at >= (
            self.override.since or at
        ):
            return True
        if milestone.done_at is not None and milestone.done_at <= at:
            return True
        return any(r.report is CheckpointReport.DONE and r.at <= at for r in milestone.reports)

    def remaining(self, milestone: MilestoneSpec, at: datetime) -> float | None:
        """Hours left; None without an estimate."""
        if self.milestone_done(milestone, at):
            return 0.0
        changed = self.override.remaining
        if changed and changed[0] == milestone.milestone_id and at >= (self.override.since or at):
            return changed[1]
        left = milestone.estimate_hours
        for report in milestone.reports:
            if report.at <= at and report.remaining_hours is not None:
                left = report.remaining_hours
        return left

    def open_milestones(self, goal: GoalSpec, at: datetime) -> list[MilestoneSpec]:
        return [m for m in goal.milestones if not self.milestone_done(m, at)]

    def next_milestone(self, goal: GoalSpec, at: datetime) -> MilestoneSpec | None:
        """The earliest open milestone whose day has not passed."""
        dated = [
            (due, m)
            for m in self.open_milestones(goal, at)
            if (due := self.milestone_due(m, at)) is not None and self.day_end(due) > at
        ]
        return min(dated, key=lambda x: (x[0], x[1].milestone_id))[1] if dated else None

    # --- profile and app records --------------------------------------------------------------

    def mode(self, at: datetime) -> NotificationMode:
        if self.override.mode is not None and at >= (self.override.since or at):
            return self.override.mode
        found = [m.mode for m in self.spec.profile.modes if m.at <= at]
        return found[-1] if found else NotificationMode.BALANCED

    def muted(self, topics: set[str], at: datetime) -> bool:
        if self.override.mute in topics and at >= (self.override.since or at):
            return True
        return any(
            m.topic in topics and m.at <= at and (m.until is None or at < m.until)
            for m in self.spec.profile.mutes
        )

    def brief_viewed(self, event_id: str, at: datetime) -> bool:
        if self.override.brief_viewed == event_id and at >= (self.override.since or at):
            return True
        return any(b.event == event_id and b.at <= at for b in self.spec.activity.briefs_viewed)

    def suggested(self, topics: set[str], at: datetime) -> bool:
        """The same topic was already suggested in the last 24 hours."""
        if self.override.suggested in topics and at >= (self.override.since or at):
            return True
        day = timedelta(hours=24)
        return any(
            s.topic in topics and at - day < s.at < at for s in self.spec.activity.suggestions
        )

    def shown_today(self, at: datetime, *, in_app: bool) -> int:
        today = self.local(at).date()
        return sum(
            self.local(s.at).date() == today and s.at < at and s.in_app == in_app
            for s in self.spec.activity.suggestions
        )

    def refusals(self, goal: GoalSpec, at: datetime) -> list[datetime]:
        """Snoozed, dismissed or rejected plan suggestions of the last 14 days (REQ-4.13-14)."""
        topics = {goal.goal_id, *(m.milestone_id for m in goal.milestones)}
        return [
            s.at
            for s in self.spec.activity.suggestions
            if s.plan
            and s.topic in topics
            and s.outcome in ("snoozed", "dismissed", "rejected")
            and at - timedelta(days=14) <= s.at <= at
        ]

    def commitment_done(self, commitment_id: str, at: datetime) -> str | None:
        """The source that says the commitment is done: the app or its linked task."""
        if self.override.commitment_done == commitment_id and at >= (self.override.since or at):
            return f"app:commitments/{commitment_id}"
        if any(
            d.commitment == commitment_id and d.at <= at
            for d in self.spec.activity.commitments_done
        ):
            return f"app:commitments/{commitment_id}"
        for task in self.tasks.values():
            if task.commitment != commitment_id:
                continue
            revision = self.fixtures.at(f"tasks:{task.key}", at)
            if revision is not None and revision.resource.get("status") == "completed":
                return revision.source
        return None

    @cached_property
    def app_sessions(self) -> list[tuple[datetime, int]]:
        """(start, minutes) of every app session, in time order."""
        spec = self.spec.activity
        away = [(a.start, a.end) for a in spec.absences]
        found = []
        for pattern in spec.app_sessions:
            for i in range((pattern.end - pattern.start).days + 1):
                day = pattern.start + timedelta(days=i)
                if DAYS[day.weekday()] not in pattern.days:
                    continue
                if any(a <= day <= b for a, b in away):
                    continue
                found.append((self.at_local(day, pattern.at), pattern.minutes))
        return sorted(found)

    # --- activity -----------------------------------------------------------------------------

    @cached_property
    def activities(self) -> list[Activity]:
        """Everything the user did that the allow-list covers, in time order."""
        out: list[Activity] = []
        by_project: dict[str, tuple[str, ...]] = {}
        for g in self.goals.values():
            if g.project:
                by_project[g.project] = (*by_project.get(g.project, ()), g.goal_id)
        linked: dict[str, tuple[str, ...]] = {}
        for g in self.goals.values():
            for key in [
                *(f"calendar:{e}" for e in g.links.events),
                *(f"thread:{t}" for t in g.links.threads),
                *(f"file:{f}" for f in g.links.files),
            ]:
                linked[key] = (*linked.get(key, ()), g.goal_id)

        repos = {r.key: r for r in self.spec.github.repositories}
        kinds = {
            ("commit", "pushed"): "code.commit_pushed",
            ("pull", "opened"): "code.pr_opened",
            ("pull", "merged"): "code.pr_merged",
            ("issue", "closed"): "code.issue_closed",
        }
        task_kinds = {
            "present": "task.created", "complete": "task.completed",
            "reopen": "task.reopened", "due": "task.due_changed",
        }  # fmt: skip
        for revision in self.fixtures.all():
            if not revision.selected:
                continue
            if revision.kind == "task" and revision.op in task_kinds:
                task = self.tasks[revision.source.removeprefix("tasks:")]
                goals: tuple[str, ...] = (task.goal,) if task.goal else ()
                out.append(
                    Activity(
                        revision.changed_at, task_kinds[revision.op], "tasks", revision.source,
                        goals, self.goals[task.goal].project if task.goal else None,
                    )
                )  # fmt: skip
            elif revision.actor == self.me.person_id and (
                kind := kinds.get((revision.kind, revision.op))
            ):
                repo = repos[revision.source.removeprefix("github:").partition("/")[0]]
                out.append(
                    Activity(
                        revision.changed_at, kind, "github", revision.source,
                        by_project.get(repo.project or "", ()), repo.project,
                    )
                )  # fmt: skip
        end = datetime.combine(self.bundle.world.window_end, time(23, 59), tzinfo=UTC)
        for instance in self.instances(end):
            if instance.cancelled or instance.end > end:
                continue
            out.append(
                Activity(
                    instance.end, "calendar.event_elapsed", "calendar",
                    f"calendar:{instance.event_id}",
                    linked.get(f"calendar:{instance.series_id}", ()),
                    until=instance.end,
                    duration_s=int((instance.end - instance.start).total_seconds()),
                    duration_kind="scheduled",
                )
            )  # fmt: skip
        for message in self.world.mailbox.messages:
            if message.sender.person_id != self.me.person_id:
                continue
            if message.sent_at < self.world.email.connect_at:
                continue
            goals = linked.get(f"thread:{message.thread.thread_id}", ())
            out.append(Activity(message.sent_at, "mail.sent_reply", "gmail", message.source, goals))
        for file in self.world.drive:
            if not file.spec.picked or file.owner.person_id != self.me.person_id:
                continue
            for version in file.spec.versions[1:]:
                source = f"drive:{file.spec.key}@{version.version}"
                goals = linked.get(f"file:{file.spec.key}", ())
                out.append(Activity(version.at, "doc.revised", "drive", source, goals))
        out += self._app_activities()
        return sorted(out, key=lambda a: (a.at, a.source, a.type))

    def _app_activities(self) -> list[Activity]:
        out = [
            Activity(
                at, "app.session", "app", f"app:sessions/{self.local(at):%Y%m%dT%H%M}",
                duration_s=minutes * 60, duration_kind="measured_active",
                until=at + timedelta(minutes=minutes),
            )
            for at, minutes in self.app_sessions
        ]  # fmt: skip
        for g in self.goals.values():
            moments = [g.created_at, g.confirmed_at, *(c.at for c in g.changes)]
            out += [
                Activity(
                    at, "app.goal_updated", "app", f"app:goals/{g.goal_id}", (g.goal_id,), g.project
                )
                for at in sorted(set(moments))
            ]
            for m in g.milestones:
                out += [
                    Activity(
                        r.at, "app.checkpoint_reported", "app", f"app:milestones/{m.milestone_id}",
                        (g.goal_id,), g.project, attributes=(("report", r.report.value),),
                    )
                    for r in m.reports
                ]  # fmt: skip
                if m.done_at:
                    out.append(
                        Activity(
                            m.done_at, "app.checkpoint_reported", "app",
                            f"app:milestones/{m.milestone_id}", (g.goal_id,), g.project,
                            attributes=(("report", "done"),),
                        )
                    )  # fmt: skip
        for s in self.spec.activity.suggestions:
            out.append(
                Activity(
                    s.at, f"app.suggestion_{s.outcome}", "app", f"app:suggestions/{s.topic}",
                    attributes=(("need_type", s.need.value),),
                )
            )  # fmt: skip
        for p in self.spec.activity.planned_sessions:
            if p.reported_minutes is not None:
                out.append(
                    Activity(
                        p.end, "app.work_session_reported", "app", f"app:sessions/{p.key}",
                        (p.goal,), self.goals[p.goal].project,
                        duration_s=p.reported_minutes * 60, duration_kind="user_reported",
                    )
                )  # fmt: skip
        return out

    def last_activity(self, goal_id: str, at: datetime) -> Activity | None:
        """The latest linked activity the app has observed (a suggestion shown is the app's own
        doing, and opening the app is no work on a goal)."""
        found = [a for a in self.activities if goal_id in a.goals and a.at <= at]
        if self.override.goal_activity == goal_id and at >= (self.override.since or at):
            goal = self.goals[goal_id]
            when = at - timedelta(days=1)
            source = f"app:goals/{goal_id}"
            found.append(
                Activity(
                    when, "app.checkpoint_reported", "app", source, (goal_id,), goal.project,
                    changed=True,
                )
            )  # fmt: skip
        return max(found, key=lambda a: a.at) if found else None

    def weak_activity(self, goal_id: str, at: datetime) -> datetime | None:
        """The latest item about the goal's project that the user added or sent without linking
        it: an uploaded document or a sent email that states one of the project's facts. It
        makes "no activity" doubtful, so a stalled goal's gold needs it to be old too."""
        project = self.goals[goal_id].project
        if project is None:
            return None
        facts = [f for f in self.bundle.ledger.facts if f.subject == project]
        sources = {s for f in facts for st in f.statements for s in st.stated_in}
        found = []
        for step in self.bundle.timeline.steps:
            if step.doc_id and f"{step.doc_id}@{step.version}" in sources:
                found.append(step.at)
        for message in self.world.mailbox.messages:
            if message.source in sources and message.sender.person_id == self.me.person_id:
                found.append(message.sent_at)
        past = [t for t in found if t <= at]
        return max(past) if past else None


def _moment(value: Any) -> datetime | None:
    if not isinstance(value, dict) or "dateTime" not in value:
        return None
    return datetime.fromisoformat(value["dateTime"]).astimezone(UTC)
