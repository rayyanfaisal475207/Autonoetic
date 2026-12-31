"""The MVP 3 demonstration (WORK_PLAN M3-26; proposed, not in SRS, §6 G-06), as a deterministic
script through the real API, workers and scheduler, on a simulated clock:

1. a synthetic DEV-01 student (ADR 004) signs up, sets her quiet hours and connects the DEV-01
   calendars on the mock Google provider;
2. sets her final-year-project goal with its open milestones, and confirms it;
3. asks to plan her week and accepts a session;
4. the scheduler runs her jobs as they fall due, for five days, and none fails;
5. Need Detector v1 finds the FYP progress review needs preparing, and the Timing Engine
   decides when to say so;
6. the suggestion arrives in her feed, and she reads it;
7. the demo milestone's date passes unmarked: the hourly jobs ask "Still on track?", she moves
   the date, and the check-in goes;
8. the scheduled 08:00 daily briefing, every item cited.

Everything comes from DEV-01 (``datasets/worlds/dev-01/spec``): the persona, calendars, quiet
hours, goal and milestones. The one change to its story is that she does not mark the demo done
on 9 April, so the drift check-in has something to ask about.

No model runs: plans, needs, suggestions, timing and the briefing are deterministic engines, and
the planning model is off (no milestones are proposed). The run is identical every time.

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp3_demonstration --throwaway \\
        --out docs/evidence/mvp3-26-demonstration.md
"""

import argparse
import collections
import dataclasses
import json
import re
import sys
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID
from zoneinfo import ZoneInfo

import yaml
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings, get_settings
from autonoetic.config.settings import DEFAULT_RATE_LIMITS, RateLimitSetting
from autonoetic.db.engine import make_engine, tenant_transaction
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.scheduling.config import default_config
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import Dispatch, execute_run
from autonoetic.scheduling.scheduler import JobScheduler, sync_user_ids
from autonoetic.suggestions.detector import Detection
from autonoetic_mock_providers import MockServer, MockState
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from autonoetic_eval.demonstration import Step as BaseStep
from autonoetic_eval.harness.stack import Engines, Stack

WORLD = Path(__file__).resolve().parents[2] / "datasets" / "worlds" / "dev-01" / "spec"
PASSWORD = "demonstration-Passphrase-2026!"  # noqa: S105 - a synthetic user's password
TIMEZONE = "Asia/Karachi"
PKT = ZoneInfo(TIMEZONE)
START = datetime(2026, 4, 6, 9, 0, tzinfo=PKT)  # Monday of the week of the progress review
GOAL_ID = "fyp-defence"
REVIEW = "FYP progress review"

# Defects the demonstration found on main (2026-12-31), recorded as deviations until fixed.
DEFECT_SERIES = (
    "The planner's busy time (`plans/tools.py` `busy_from_calendar`) reads each calendar row's"
    " own start and end, and a synced series is one row, its first occurrence with an RRULE,"
    " so every later occurrence of a weekly event looks free."
)
DEFECT_CITATIONS = (
    "A need Need Detector v1 found from a subject (here the meeting, linked by its participants)"
    " is packed with no evidence (`suggestions/package.py` `need_of`: `evidence = []`), so the"
    " card has no citations and its Why no evidence; only its stored fields name the meeting."
)


@dataclasses.dataclass
class Step(BaseStep):
    """A step with its checks and its recorded deviations: a check that fails because of a
    known defect, reported in the transcript with the defect and not counted as a failure
    (as at Gates 3 and 4, a shortfall is a recorded deviation with a fix plan)."""

    deviations: list[tuple[str, bool, str]] = dataclasses.field(default_factory=list)

    def deviation(self, name: str, ok: bool, defect: str) -> bool:
        self.deviations.append((name, ok, defect))
        return ok


def local(day: int, hour: int, minute: int = 0) -> datetime:
    """A time in April 2026, Asia/Karachi."""
    return datetime(2026, 4, day, hour, minute, tzinfo=PKT)


def _show(moment: datetime | str | None) -> str:
    if moment is None:
        return "–"
    value = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    return value.astimezone(PKT).strftime("%a %d %b %H:%M")


# --- DEV-01 -------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class World:
    name: str
    email: str
    quiet_hours: dict[str, str]
    goal: dict[str, Any]
    milestones: list[dict[str, Any]]  # the goal's milestones still open at START
    selected: list[str]  # the calendars she shares
    busy: list[tuple[datetime, datetime, str, bool]]  # timed occurrences; True: a series


WEEKLY = re.compile(r"^RRULE:FREQ=WEEKLY;COUNT=(\d+);BYDAY=(MO|TU|WE|TH|FR|SA|SU)$")


def occurrences(event: dict[str, Any]) -> list[tuple[datetime, datetime, str, bool]]:
    """A DEV-01 event's timed occurrences. DEV-01 repeats only weekly on the first day, a set
    number of times; any other rule is refused rather than guessed."""
    if "dateTime" not in event["start"]:
        return []
    start = datetime.fromisoformat(event["start"]["dateTime"])
    end = datetime.fromisoformat(event["end"]["dateTime"])
    rules = event.get("recurrence") or []
    if not rules:
        return [(start, end, event["summary"], False)]
    match = WEEKLY.match(rules[0])
    if match is None or len(rules) != 1:
        raise ValueError(f"unsupported recurrence {rules}")
    week = timedelta(weeks=1)
    title = event["summary"]
    return [(start + k * week, end + k * week, title, True) for k in range(int(match[1]))]


def load_world(spec: Path = WORLD) -> World:
    persona = yaml.safe_load((spec / "persona.yaml").read_text(encoding="utf-8"))
    profile = yaml.safe_load((spec / "mvp3" / "profile.yaml").read_text(encoding="utf-8"))
    calendar = yaml.safe_load((spec / "calendar.yaml").read_text(encoding="utf-8"))
    me = next(p for p in persona["people"] if p.get("is_self"))
    goal = next(g for g in profile["goals"] if g["goal_id"] == GOAL_ID)
    selected = [c["id"] for c in calendar["calendars"] if c.get("selected_in_world", True)]
    open_now = []
    for m in goal["milestones"]:
        done = m.get("done_at")
        if done is not None and datetime.fromisoformat(str(done)) <= START:
            continue
        reports = [r for r in m.get("reports", []) if datetime.fromisoformat(r["at"]) <= START]
        hours = reports[-1]["remaining_hours"] if reports else m["estimate_hours"]
        open_now.append({**m, "estimate_hours": hours})
    return World(
        name=me["name"],
        email=me["email"],
        quiet_hours=profile["quiet_hours"],
        goal=goal,
        milestones=open_now,
        selected=selected,
        busy=sorted(
            o for cid in selected for e in calendar["events"].get(cid, []) for o in occurrences(e)
        ),
    )


def write_calendar(spec: Path, out: Path) -> Path:
    """The mock provider's calendar fixtures (``MockState.from_world``) from the spec."""
    calendar = yaml.safe_load((spec / "calendar.yaml").read_text(encoding="utf-8"))
    folder = out / "calendar"
    (folder / "events").mkdir(parents=True)
    items = [{"kind": "calendar#calendarListEntry", **c} for c in calendar["calendars"]]
    for item in items:
        item.pop("selected_in_world", None)
    (folder / "calendar_list.json").write_text(
        json.dumps({"kind": "calendar#calendarList", "items": items}), encoding="utf-8"
    )
    for calendar_id, events in calendar["events"].items():
        resources = [{"kind": "calendar#event", **e} for e in events]
        (folder / "events" / f"{calendar_id}.json").write_text(
            json.dumps(resources), encoding="utf-8"
        )
    return out


# --- the stack ----------------------------------------------------------------------------------


def demonstration_settings() -> Settings:
    """The MVP 3 pipeline on: Need Detector, Timing Engine and Suggestion Generator v1. No
    product rate limit can refuse a scripted client (as in the replay harness)."""
    unlimited = RateLimitSetting(capacity=1_000_000, per_minute=1_000_000)
    return Settings(
        environment="test",
        rate_limits=dict.fromkeys(DEFAULT_RATE_LIMITS, unlimited),
        connections_return_url=None,
        need_detector="v1",
        timing_engine="v1",
        suggestion_generator="v1",
    )


def pooled(engine: Engine) -> Engine:
    """The same login with a connection pool, as the services have (``make_engine``): the
    scheduler runs thousands of short transactions here. The tenant is set per transaction, so
    a pooled connection never carries one over."""
    return make_engine(engine.url.render_as_string(hide_password=False))


def make_stack(engines: Engines, chroma_url: str, root: Path, mock: MockServer) -> Stack:
    clock = SimulatedClock(START)
    settings = demonstration_settings()
    own = Engines(app=pooled(engines.app), sync=pooled(engines.sync), relay=pooled(engines.relay))
    stack = Stack(
        engines=own,
        objects_root=root,
        vectors=ChromaVectorStore(chroma_url),
        embedder=HashingEmbedder(),
        gateway=LlmGateway(adapters={"stub": StubAdapter()}, routes=DEFAULT_ROUTES, clock=clock),
        clock=clock,
        mock=mock,
        settings=settings,
    )  # fmt: skip
    # The workers read the same versions as the API, as worker_deps() does in a deployment.
    stack.deps = dataclasses.replace(
        stack.deps,
        need_detector=settings.need_detector,
        timing_engine=settings.timing_engine,
        suggestion_generator=settings.suggestion_generator,
    )
    return stack


# --- the script ---------------------------------------------------------------------------------


class Demonstration:
    def __init__(self, stack: Stack, world: World | None = None) -> None:
        self.stack = stack
        self.world = world or load_world()
        self.client: TestClient = stack.client()
        self.steps: list[Step] = []
        self.user_id: UUID | None = None
        self.goal_id = ""
        self.milestones: dict[str, str] = {}  # DEV-01 milestone ID → API ID
        config = default_config()
        self.config = config
        self.registry = default_registry(
            Detection(stack.deps.need_detector, stack.graph),
            stack.deps.timing_engine,
            stack.deps.suggestion_generator,
        )
        self.queue: list[Dispatch] = []
        self.scheduler = JobScheduler(
            engine=stack.engines.sync,
            config=config,
            send=self.queue.append,  # the maintenance queue, run below as a worker would
            instance="demonstration",
            user_ids=lambda: sync_user_ids(stack.engines.sync),
        )
        self.runs: collections.Counter[tuple[str, str]] = collections.Counter()

    # --- helpers --------------------------------------------------------------------------

    def step(self, title: str, did: str) -> Step:
        s = Step(len(self.steps) + 1, title, did)
        self.steps.append(s)
        return s

    def get(self, path: str, **params: Any) -> Any:
        response = self.client.get(f"/api/v1{path}", params=params or None)
        if response.status_code != 200:
            raise RuntimeError(f"GET {path}: {response.status_code} {response.text[:500]}")
        return response.json()

    def signed_in(self) -> None:
        """Sign in again if the session expired while the clock moved, as she would."""
        if self.client.get("/api/v1/me").status_code == 401:
            self.client.post(
                "/api/v1/auth/login", json={"email": self.world.email, "password": PASSWORD}
            )

    def next_due(self) -> datetime | None:
        """Her earliest enabled job's next run (``scheduled_jobs``, under her tenant)."""
        assert self.user_id is not None  # noqa: S101 - set at sign-up
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            due: datetime | None = session.scalar(
                text("SELECT min(next_run_at) FROM scheduled_jobs WHERE enabled")
            )
        return due

    def tick(self) -> None:
        """One scheduler round now, then every run it sent, as the maintenance worker would,
        then the outbox, as the relay and the main worker would."""
        self.scheduler.tick(self.stack.clock.now())
        while self.queue:
            item = self.queue.pop(0)
            status = execute_run(
                self.stack.engines.sync,
                self.registry,
                self.stack.clock,
                self.config,
                user_id=item.user_id,
                run_id=item.run_id,
            )
            self.runs[(item.job_kind, status)] += 1
        self.stack.drain()

    def run_until(self, until: datetime) -> None:
        """The scheduler as if it claimed every 60 s up to ``until``: the clock goes straight
        to each moment a job falls due (never sooner than a claim interval after the last
        claim), since nothing happens in between."""
        while True:
            due = self.next_due()
            if due is None or due > until:
                break
            last = self.scheduler.last_claim
            moment = max(due, last + self.config.claim_interval) if last else due
            if moment > until:
                break
            self.stack.move_to(moment)
            self.tick()
        self.stack.move_to(until)
        self.signed_in()

    def feed(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = self.get("/notifications")["items"]
        return items

    def quiet(self) -> tuple[time, time]:
        return (
            time.fromisoformat(self.world.quiet_hours["start"]),
            time.fromisoformat(self.world.quiet_hours["end"]),
        )

    def in_quiet(self, session: dict[str, Any]) -> bool:
        start = datetime.fromisoformat(session["start"]).astimezone(PKT)
        end = datetime.fromisoformat(session["end"]).astimezone(PKT)
        quiet_start, quiet_end = self.quiet()
        crosses = end.date() != start.date()
        return start.time() < quiet_end or end.time() > quiet_start or crosses

    def clashes(self, session: dict[str, Any], *, series: bool) -> list[str]:
        """The DEV-01 events (series or one-off) a session overlaps, from the spec."""
        start, end = (datetime.fromisoformat(session[k]) for k in ("start", "end"))
        return [
            f"{title} {_show(a)}" for a, b, title, recurring in self.world.busy
            if recurring is series and a < end and b > start
        ]  # fmt: skip

    # --- the steps ------------------------------------------------------------------------

    def run(self) -> list[Step]:
        self.sign_up()
        self.set_goal()
        self.plan_week()
        self.scheduler_runs()
        self.suggestion()
        self.feed_item()
        self.drift()
        self.briefing()
        self.client.close()
        return self.steps

    def sign_up(self) -> None:
        w, c = self.world, self.client
        s = self.step(
            "Sign up and connect the calendar",
            f"Register {w.name} (synthetic, DEV-01) in {TIMEZONE}, set her quiet hours "
            f"{w.quiet_hours['start']}–{w.quiet_hours['end']} and connect her DEV-01 calendars "
            "on the mock Google provider, the family calendar left out as in DEV-01.",
        )
        registered = c.post(
            "/api/v1/auth/register",
            json={"email": w.email, "password": PASSWORD, "display_name": w.name,
                  "timezone": TIMEZONE, "accept_product_consent": True,
                  "product_consent_version": "1.0",
                  "product_consent_text": "Autonoetic product terms v1.0 (demonstration)",
                  "data_class": "synthetic"},
        )  # fmt: skip
        s.check("account created", registered.status_code == 201)
        s.check(
            "signed in",
            c.post("/api/v1/auth/login", json={"email": w.email, "password": PASSWORD}).status_code
            == 204,
        )
        me = self.get("/me")
        self.user_id = UUID(str(me["id"]))
        s.check("synthetic account", me["data_class"] == "synthetic")
        profile = c.patch(
            "/api/v1/profile",
            json={"quiet_hours": w.quiet_hours, "notification_mode": "balanced"},
        )
        s.check("quiet hours saved", profile.status_code == 200
                and profile.json()["quiet_hours"] == w.quiet_hours)  # fmt: skip
        start = c.post("/api/v1/connections/google/start")
        consent = self.stack.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = c.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        s.check("Google Calendar connected", callback.status_code == 200)
        account = str(callback.json()["id"])
        chosen = c.put(
            f"/api/v1/connections/{account}/calendars", json={"calendar_ids": w.selected}
        )
        s.check("calendars chosen", chosen.status_code == 200)
        self.stack.drain()
        events = self.get("/calendar/events")
        s.saw.append(f"Calendars shared: {len(w.selected)} of 3 · events this week: {len(events)}")
        review = [e for e in events if e.get("title") == REVIEW]
        if review:
            s.saw.append(f"In the calendar: {REVIEW}, {_show(review[0]['start_at'])}")
        s.check(f"the {REVIEW} is in her calendar", len(review) == 1)

    def set_goal(self) -> None:
        g, c = self.world.goal, self.client
        s = self.step(
            "Set a goal",
            f"Create “{g['title']}” (target {g['target_date']}, priority {g['priority']}), "
            "confirm its completion condition and add its open DEV-01 milestones.",
        )
        created = c.post(
            "/api/v1/goals",
            json={"title": g["title"], "target_date": str(g["target_date"]),
                  "priority": g["priority"], "completion_condition": g["completion_condition"]},
        )  # fmt: skip
        s.check("goal created as a draft", created.status_code == 201
                and created.json()["goal"]["status"] == "draft")  # fmt: skip
        self.goal_id = str(created.json()["goal"]["goal_id"])
        confirmed = c.post(
            f"/api/v1/goals/{self.goal_id}/confirm", json={"confirm_completion_condition": True}
        )
        s.check("goal confirmed and active", confirmed.status_code == 200
                and confirmed.json()["goal"]["status"] == "active")  # fmt: skip
        open_ids = {m["milestone_id"] for m in self.world.milestones}
        added = c.post(
            f"/api/v1/goals/{self.goal_id}/milestones",
            json={"milestones": [
                {"ref": m["milestone_id"], "title": m["title"], "due": str(m["due"]),
                 "estimate_hours": m["estimate_hours"],
                 "depends_on": [d for d in m.get("depends_on", []) if d in open_ids]}
                for m in self.world.milestones
            ]},
        ).json()  # fmt: skip
        s.check("every milestone accepted", not added["rejected"]
                and len(added["created"]) == len(self.world.milestones))  # fmt: skip
        for m, row in zip(self.world.milestones, added["created"], strict=True):
            self.milestones[m["milestone_id"]] = str(row["milestone"]["milestone_id"])
            s.saw.append(f"Milestone: {m['title']} · due {m['due']} · {m['estimate_hours']} h left")

    def plan_week(self) -> None:
        c = self.client
        s = self.step(
            "Plan the week",
            "Ask for a plan (“Plan my week”) and accept its first session.",
        )
        planned = c.post("/api/v1/plans", json={})
        body = planned.json()
        s.check("a plan was proposed", planned.status_code == 200 and body.get("plan") is not None)
        plan = body["plan"]["plan"]
        sessions = plan["sessions"]
        demo = self.milestones["ms-demo-ready"]
        for x in sessions[:4]:
            s.saw.append(
                f"Session: {_show(x['start'])}–{_show(x['end'])[-5:]}"
                f" · {', '.join(x['reason_codes'])}"
            )
        s.saw.append(f"Sessions proposed: {len(sessions)} (status {plan['status']})")
        before = [x for x in sessions if datetime.fromisoformat(x["end"]) <= local(10, 0)]
        s.check("sessions for the demo milestone, before its date",
                any(x.get("milestone_id") == demo for x in before))  # fmt: skip
        s.check("no session in her quiet hours", not any(self.in_quiet(x) for x in sessions))
        s.check("no session over a one-off event",
                not any(self.clashes(x, series=False) for x in sessions))  # fmt: skip
        over = [c for x in sessions for c in self.clashes(x, series=True)]
        if over:
            s.saw.append(f"Sessions over a weekly event: {', '.join(over)}")
        s.deviation("no session over a weekly event", not over, DEFECT_SERIES)
        first = sessions[0]
        accepted = c.post(
            f"/api/v1/plans/{plan['proposal_id']}/sessions/{first['session_id']}/accept"
        )
        s.check("first session accepted", accepted.status_code == 200)
        after = self.get(f"/plans/{plan['proposal_id']}")
        states = {x["session_id"]: x["status"] for x in after["plan"]["sessions"]}
        s.check("the plan records it as scheduled", states.get(first["session_id"]) == "scheduled")
        self.stack.drain()

    def scheduler_runs(self) -> None:
        s = self.step(
            "The scheduler runs her jobs",
            "Run the real scheduler (claim, send, maintenance worker) from Monday 09:00 to "
            "Wednesday 14:00, every job as it falls due in her time zone.",
        )
        self.tick()  # its first round provisions her jobs
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:  # type: ignore[arg-type]
            kinds = sorted(session.scalars(text("SELECT job_kind FROM scheduled_jobs")))
        s.saw.append(f"Her jobs: {len(kinds)} kinds ({', '.join(kinds)})")
        per_user = {k for k, spec in self.config.kinds.items() if spec.per == "user"}
        s.check("every per-user job provisioned", set(kinds) >= per_user)
        self.run_until(local(8, 14))
        totals: collections.Counter[str] = collections.Counter()
        for (_, status), n in self.runs.items():
            totals[status] += n
        s.saw.append("Runs: " + ", ".join(f"{k} {v}" for k, v in sorted(totals.items())))
        s.check("runs succeeded", totals["succeeded"] > 0)
        s.check("no run failed, missed or retried",
                not (totals["failed"] or totals["missed"] or totals["queued"]))  # fmt: skip
        ready = self.client.get("/readyz").json()
        s.saw.append(f"/readyz scheduler: {ready['components']['scheduler']['status']}")
        s.check("/readyz reports the scheduler ok",
                ready["components"]["scheduler"]["status"] == "ok")  # fmt: skip

    def suggestion(self) -> None:
        s = self.step(
            "A proactive suggestion, with its timing",
            f"Keep the scheduler running to Thursday 13:05. The {REVIEW} (Thursday 15:00, with "
            "Dr. Malik and the group) comes within a day, with nothing prepared.",
        )
        self.run_until(local(9, 13, 5))
        cards = [x for x in self.get("/suggestions") if x["rule"] == "meeting_prep_due"]
        s.check("a meeting-preparation suggestion was made", len(cards) >= 1)
        if not cards:
            return
        card = cards[-1]
        self.card = card
        s.check("it is shown", card["status"] == "shown")
        s.saw.append(f"Suggestion: {card['title']} — {card['why_now']}")
        s.saw.append(
            f"Delivered {_show(card['delivered_at'])} · band {card['delivery_band']} · "
            f"timing confidence {card['why']['timing_confidence']}"
        )
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:  # type: ignore[arg-type]
            # Every decision on the meeting's need up to delivery: each hourly pass decides
            # again, and only the delivering one names the suggestion.
            decisions = session.execute(
                text(
                    "SELECT t.decision, t.reason, t.scheduled_for, t.decided_at,"
                    " t.suggestion_id FROM timing_decisions t"
                    " JOIN suggestion_candidates c ON c.id = t.candidate_id"
                    " JOIN need_predictions n ON n.id = c.need_id"
                    " WHERE n.topic_key = (SELECT n2.topic_key FROM suggestions x"
                    "  JOIN suggestion_candidates c2 ON c2.id = x.candidate_id"
                    "  JOIN need_predictions n2 ON n2.id = c2.need_id WHERE x.id = :s)"
                    " AND t.decided_at <= :at ORDER BY t.decided_at"
                ),
                {"s": card["id"], "at": card["delivered_at"]},
            ).all()
        held = [d for d in decisions if d.decision == "schedule_at"]
        if held:
            s.saw.append(
                f"Timing: first seen {_show(held[0].decided_at)}: {held[0].decision}"
                f" ({held[0].reason}) for {_show(held[0].scheduled_for)}; held at"
                f" {len(held)} hourly passes"
            )
        final = [d for d in decisions if d.suggestion_id is not None]
        for d in final:
            s.saw.append(f"Timing: {d.decision} ({d.reason}) at {_show(d.decided_at)}")
        s.check("the Timing Engine decided it", bool(final))
        delivered = datetime.fromisoformat(card["delivered_at"]).astimezone(PKT)
        quiet_start, quiet_end = self.quiet()
        s.check("delivered outside her quiet hours",
                quiet_end <= delivered.time() < quiet_start)  # fmt: skip
        s.check("delivered before the meeting", delivered < local(9, 15))
        s.check("held until its lead time, not shown at once", bool(held) and all(
            d.scheduled_for == held[0].scheduled_for for d in held))  # fmt: skip
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:  # type: ignore[arg-type]
            fields = session.scalar(
                text(
                    "SELECT c.fields FROM suggestion_candidates c"
                    " JOIN suggestions x ON x.candidate_id = c.id WHERE x.id = :s"
                ),
                {"s": card["id"]},
            )
            review = session.scalar(
                text("SELECT id::text FROM calendar_events WHERE title = :t"), {"t": REVIEW}
            )
        s.check("each field of the card names the meeting as its evidence", bool(fields)
                and all(review in f["evidence_ids"] for f in fields))  # fmt: skip
        shown = any(x["evidence_kind"] == "calendar_event" for x in card["citations"]) or any(
            e["evidence_kind"] == "calendar_event"
            for c in card["why"]["components"] for e in c["evidence"]
        )  # fmt: skip
        s.deviation("the card shows the meeting as a citation", shown, DEFECT_CITATIONS)

    def feed_item(self) -> None:
        s = self.step(
            "The notification in her feed",
            "Open the notification feed and read the suggestion.",
        )
        card = getattr(self, "card", None)
        items = [x for x in self.feed() if x["kind"] == "suggestion"]
        mine = [x for x in items if card and x["suggestion_id"] == card["id"]]
        s.check("the suggestion is in the feed", len(mine) == 1)
        if not mine:
            return
        item = mine[0]
        how = "an interruption" if item["interrupt"] else "a quiet feed item"
        s.saw.append(
            f"Feed: {item['title']} · {item['status']} · {how} · {_show(item['created_at'])}"
        )
        unread = self.get("/notifications")["unread"]
        read = self.client.post(f"/api/v1/notifications/{item['id']}/read")
        s.check("marked read", read.status_code == 200 and read.json()["status"] == "read")
        s.check("unread count went down", self.get("/notifications")["unread"] == unread - 1)
        self.run_until(local(9, 14, 5))
        cards = self.get("/suggestions")
        later: dict[str, Any] = next((x for x in cards if x["id"] == item["suggestion_id"]), {})
        s.saw.append(
            f"An hour later (Thu 14:05): the card is {later.get('status')}"
            + (f" ({later['status_reason']})" if later.get("status_reason") else "")
        )
        s.check("the card still holds an hour later, before the meeting",
                later.get("status") == "shown")  # fmt: skip

    def drift(self) -> None:
        demo = self.milestones["ms-demo-ready"]
        title = next(
            m["title"] for m in self.world.milestones if m["milestone_id"] == "ms-demo-ready"
        )
        s = self.step(
            "Drift and the check-in",
            f"She does not mark “{title}” done on 9 April. Keep the scheduler running to Friday "
            "10:00, then answer the check-in by moving the milestone to Monday 13 April.",
        )
        self.run_until(local(10, 10))
        checkins = [
            x for x in self.feed() if x["kind"] == "goal_checkin" and x["status"] == "unread"
        ]
        for x in checkins:
            s.saw.append(f"Check-in: {x['title']} — {x['body']}")
        drift = [x for x in checkins if x["title"].startswith("Still on track?")]
        s.check("a “Still on track?” check-in was raised", len(drift) == 1)
        answered = self.client.post(
            f"/api/v1/goals/{self.goal_id}/check-in",
            json={"option": "adjust", "milestones": [{"milestone_id": demo, "due": "2026-04-13"}]},
        )
        s.check("answered: adjust", answered.status_code == 200)
        goal = self.get(f"/goals/{self.goal_id}")
        moved = [m["milestone"] for m in goal["milestones"]
                 if str(m["milestone"]["milestone_id"]) == demo]  # fmt: skip
        s.check("the milestone moved to 13 April", bool(moved)
                and str(moved[0]["due"]).startswith("2026-04-13"))  # fmt: skip
        self.run_until(local(10, 12))
        left = [x for x in self.feed() if x["kind"] == "goal_checkin" and x["status"] == "unread"]
        s.saw.append(f"Unread check-ins two hours later: {len(left)}")
        s.check("the check-in is no longer asked", not any(
            x["title"].startswith("Still on track?") for x in left))  # fmt: skip

    def briefing(self) -> None:
        s = self.step(
            "The daily briefing",
            "Keep the scheduler running to Saturday 08:05: her 08:00 briefing is a scheduled job.",
        )
        self.run_until(local(11, 8, 5))
        briefing = self.client.get("/api/v1/briefing")
        s.check("a briefing for today", briefing.status_code == 200
                and briefing.json()["local_date"] == "2026-04-11")  # fmt: skip
        if briefing.status_code != 200:
            return
        b = briefing.json()
        s.saw.append(f"Briefing: {b['local_date']} · {b['trigger']} · scope {b['scope']}")
        sections = ("schedule", "priorities", "deadlines", "commitments", "conflicts", "focus")
        for name in sections:
            for item in b[name]:
                s.saw.append(f"{name.capitalize()}: {item['text']}")
        s.check("made by the 08:00 schedule", b["trigger"] == "scheduled")
        s.check("at most three priorities", len(b["priorities"]) <= 3)
        s.check("every item cited", all(item["citations"] for n in sections for item in b[n]))
        s.check("the goal is a priority", any(
            c["kind"] == "goal" and c["id"] == self.goal_id
            for item in b["priorities"] for c in item["citations"]))  # fmt: skip
        s.check("the moved milestone is due 13 April, not overdue", any(
            item["detail"].get("due_date") == "2026-04-13" and not item["detail"].get("overdue")
            for item in b["deadlines"]))  # fmt: skip
        s.check("labelled a demonstration (BR-11)", b["demonstration"] is True)
        s.check("announced in the feed", any(
            x["kind"] == "daily_briefing" and x["created_at"].startswith("2026-04-11")
            for x in self.feed()))  # fmt: skip
        failed = {k: n for (k, status), n in self.runs.items() if status != "succeeded"}
        total = sum(self.runs.values())
        s.saw.append(
            f"Scheduled runs over the five days: {total}; not succeeded: {failed or 'none'}"
        )
        s.check("no scheduled run failed in five days", not failed)


def transcript(steps: list[Step]) -> str:
    lines = [
        "# MVP 3 demonstration — transcript",
        "",
        "Generated by `python -m autonoetic_eval.mvp3_demonstration` against the real API, "
        "workers and scheduler. No model runs (deterministic engines). A synthetic DEV-01 "
        "student; every time is simulated and shown in Asia/Karachi.",
        "",
    ]
    for s in steps:
        lines += [f"## {s.number}. {s.title} — {'passed' if s.passed else 'FAILED'}", "", s.did, ""]
        lines += [f"- {seen}" for seen in s.saw]
        lines += [f"- {'✓' if ok else '✗'} {name}" for name, ok in s.checks]
        for name, ok, defect in s.deviations:
            lines.append(
                f"- ✓ {name} (was a recorded deviation: fixed)"
                if ok
                else f"- ⚠ {name}: **recorded deviation**. {defect}"
            )
        lines.append("")
    total = sum(len(s.checks) for s in steps)
    passed = sum(ok for s in steps for _, ok in s.checks)
    open_ = [name for s in steps for name, ok, _ in s.deviations if not ok]
    deviations = "1 recorded deviation" if len(open_) == 1 else f"{len(open_)} recorded deviations"
    lines.append(f"**{passed} of {total} checks passed; {deviations}.**")
    return "\n".join(lines) + "\n"


def run_demonstration(engines: Engines, chroma_url: str) -> list[Step]:
    with tempfile.TemporaryDirectory() as root:
        fixtures = write_calendar(WORLD, Path(root) / "world")
        with MockServer(MockState.from_world(fixtures)) as mock:
            stack = make_stack(engines, chroma_url, Path(root) / "objects", mock)
            try:
                return Demonstration(stack).run()
            finally:
                stack.close()
                for engine in (stack.engines.app, stack.engines.sync, stack.engines.relay):
                    engine.dispose()


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # ✓ and – on Windows
    parser = argparse.ArgumentParser(prog="autonoetic-mvp3-demonstration")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--throwaway", action="store_true", help="a disposable PostgreSQL and Chroma in Docker"
    )
    args = parser.parse_args(argv)
    if args.throwaway:
        from autonoetic_eval.baseline import throwaway_stack

        with throwaway_stack() as (engines, chroma_url):
            steps = run_demonstration(engines, chroma_url)
    else:
        settings = get_settings()
        steps = run_demonstration(
            Engines(
                app=make_engine(settings.database_url),
                sync=make_engine(settings.sync_database_url),
                relay=make_engine(settings.relay_database_url),
            ),
            settings.chroma_url,
        )
    text_ = transcript(steps)
    if args.out:
        args.out.write_text(text_, encoding="utf-8")
    print(text_)
    return 0 if all(s.passed for s in steps) else 1


if __name__ == "__main__":
    raise SystemExit(main())
