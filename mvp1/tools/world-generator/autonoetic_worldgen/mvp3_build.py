"""Build the MVP 3 parts of a world package (M3-19; mvp3/WORK_PLAN.md §3).

Input: the whole specification, ``spec/mvp3/`` included. The MVP 1 and MVP 2 packages are not
touched: the MVP 3 parts have their own folders and manifest, and the other manifests leave
them out (``build.LATER_PARTS``).

Output (generated, DVC-tracked, never in git)::

    tasks/tasklists.json              Google Tasks API v1 task lists
    tasks/tasks/<list id>.json        the tasks of a list when Tasks is connected
    tasks/changes.jsonl               later arrivals, completions, due changes and deletions
    tasks/selection.json              the lists the user selected (the others must not be read)
    contacts/connections.json         People API ``connections`` with names, addresses and
                                      organizations
    contacts/changes.jsonl, contacts/selection.json
    github/installation.json          the GitHub App installation, read-only permissions
    github/repositories.json          the repositories it covers
    github/repos/<owner>/<repo>/      issues.json, pulls.json, commits.json, releases.json
    github/changes.jsonl, github/selection.json
    mvp3/profile.json                 time zone, quiet hours, planning hours, modes, mutes
    mvp3/goals.jsonl                  every version of every goal and milestone
    mvp3/activity.jsonl               the user's normalized activity (contracts ActivityEvent)
    mvp3/app_records.jsonl            briefs opened, suggestions shown, commitments marked done
                                      and accepted plan sessions
    mvp3/ledger.jsonl                 statements of the three providers, each held only while
                                      its item shows it
    mvp3/sources.jsonl                source name -> provider item (``tasks:<key>`` -> list, ID)
    mvp3/gold/proactive.jsonl         proactive and silence cases with their variants (OTH-28)
    mvp3/gold/planning.jsonl          planning cases with their variants
    mvp3/gold/contacts.jsonl          who each contact is (REQ-4.6-04)
    mvp3/manifest.json                SHA-256 of every file above

The locked test partition is refused before anything is read or written.
"""

import json
import shutil
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from autonoetic_contracts.behaviour import ActivityEvent
from autonoetic_contracts.enums import PrivacyLevel
from autonoetic_contracts.goals import Goal, GoalMilestone, StatusActor, Task, check_milestones
from autonoetic_contracts.worlds import StepKind
from pydantic import ValidationError

from autonoetic_worldgen import GENERATOR_VERSION
from autonoetic_worldgen.build import BuildError
from autonoetic_worldgen.checks import DATE_LIKE
from autonoetic_worldgen.evidence import unreserved
from autonoetic_worldgen.google_build import (
    _jsonl,
    _pretty,
    _sha,
    _write,
    assemble,
    refuse_locked,
)
from autonoetic_worldgen.mvp2_state import same_value
from autonoetic_worldgen.mvp3_gold import Mvp3Gold, build_mvp3_gold
from autonoetic_worldgen.mvp3_rules import goal_versions
from autonoetic_worldgen.mvp3_sources import files as fixture_files
from autonoetic_worldgen.mvp3_sources import render_fixtures, statements
from autonoetic_worldgen.mvp3_spec import MVP3_SPEC_DIR, Mvp3Spec, load_mvp3_spec
from autonoetic_worldgen.mvp3_state import Mvp3State

MVP3_RENDERER_VERSION = "0.1.0"
OUTPUT_DIRS = ("tasks", "contacts", "github", "mvp3")
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "urn:autonoetic:worldgen:mvp3")
CONFIG_VERSION = "worldgen-mvp3"
# What every world needs, so M3-02 to M3-04 have something of each kind to sync.
TASK_OPS = ("complete", "due", "delete")
MIN_TASKS, MIN_CONTACTS, MIN_COMMITS, MIN_ISSUES, MIN_PULLS = 10, 8, 8, 4, 3


@dataclass(frozen=True)
class Mvp3Report:
    world_id: str
    goals: int
    milestones: int
    tasks: int
    contacts: int
    repositories: int
    github_items: int
    activities: int
    statements: int
    cases: dict[str, int]
    files: int
    manifest_sha256: str


@dataclass
class BuiltMvp3:
    state: Mvp3State
    spec: Mvp3Spec
    statements: list[dict[str, Any]]
    gold: Mvp3Gold


def _uid(world: str, *parts: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, "|".join([world, *parts]))


# --- rows -------------------------------------------------------------------------------------


def activity_rows(state: Mvp3State) -> list[dict[str, Any]]:
    """``ActivityEvent`` rows: validated by the contract, so the allow-list, the durations and
    the attribute rules hold (REQ-4.14-01)."""
    world = state.bundle.world
    counts: Counter[str] = Counter()
    rows = []
    for a in state.activities:
        key = f"{a.source}|{a.type}|{a.at.astimezone(UTC).isoformat()}"
        counts[key] += 1
        dedup = uuid.uuid5(NAMESPACE, f"{world.world_id}|{key}|{counts[key]}").hex
        event = ActivityEvent.model_validate(
            {
                "activity_event_id": _uid(world.world_id, "activity", dedup),
                "source_type": a.source_type,
                "event_type": a.type,
                "occurred_at": a.at,
                "occurred_until": a.until,
                "observed_at": a.at,
                "user_tz": world.timezone,
                "duration_s": a.duration_s,
                "duration_kind": a.duration_kind,
                "goal_id": _uid(world.world_id, "goal", a.goals[0]) if a.goals else None,
                "project_entity_id": _uid(world.world_id, "project", a.project)
                if a.project
                else None,
                "attributes": dict(a.attributes),
                "privacy_level": PrivacyLevel.METADATA_ONLY,
                "evidence_id": _uid(world.world_id, "evidence", a.source),
                "dedup_key": dedup,
                "config_version": CONFIG_VERSION,
            }
        )
        rows.append(
            {
                "source": a.source,
                "goals": list(a.goals),
                "project": a.project,
                **event.model_dump(mode="json"),
            }
        )
    return rows


def app_records(state: Mvp3State) -> list[dict[str, Any]]:
    spec = state.spec.activity
    rows: list[dict[str, Any]] = [
        {"record": "brief_viewed", "id": b.event, "at": b.at} for b in spec.briefs_viewed
    ]
    rows += [
        {
            "record": "suggestion", "id": s.topic, "at": s.at, "need_type": s.need.value,
            "outcome": s.outcome, "in_app": s.in_app, "plan": s.plan,
        }
        for s in spec.suggestions
    ]  # fmt: skip
    rows += [
        {"record": "commitment_done", "id": d.commitment, "at": d.at} for d in spec.commitments_done
    ]
    rows += [
        {
            "record": "planned_session", "id": p.key, "at": p.accepted_at, "goal": p.goal,
            "milestone": p.milestone, "start": p.start.isoformat(), "end": p.end.isoformat(),
            "reported_minutes": p.reported_minutes,
        }
        for p in spec.planned_sessions
    ]  # fmt: skip
    rows.sort(key=lambda r: (r["at"], r["record"], r["id"]))
    return [{**r, "at": r["at"].isoformat()} for r in rows]


def source_rows(state: Mvp3State) -> list[dict[str, Any]]:
    """The provider item behind every source name of the ledger and the gold."""
    return [
        {
            "source": source,
            "kind": revisions[0].kind,
            "container": revisions[0].container,
            "item_id": revisions[0].item_id,
            "selected": revisions[0].selected,
        }
        for source, revisions in sorted(state.fixtures.revisions.items())
    ]


def subjects_of(state: Mvp3State) -> dict[str, str]:
    """Source -> the project or person its statements are about."""
    found = {}
    for task in state.spec.tasks.tasks:
        goal = state.goals.get(task.goal or "")
        found[f"tasks:{task.key}"] = (goal.project if goal else None) or state.me.person_id
    for contact in state.spec.contacts.contacts:
        if contact.person:
            found[f"contacts:{contact.key}"] = contact.person
    projects = {r.key: r.project for r in state.spec.github.repositories}
    for source in state.fixtures.revisions:
        if source.startswith("github:"):
            project = projects[source.removeprefix("github:").partition("/")[0]]
            if project:
                found[source] = project
    return found


# --- checks -----------------------------------------------------------------------------------


def _refs(state: Mvp3State) -> list[str]:
    """Every ID the specification names exists."""
    spec, bundle = state.spec, state.bundle
    problems = []
    people = {p.person_id for p in bundle.persona.people}
    projects = {p.project_id for p in bundle.persona.projects}
    facts = {f.fact_id for f in bundle.ledger.facts}
    commitments = {c.commitment_id for c in bundle.ledger.commitments}
    selected = {c.id for c in bundle.calendar.calendars if c.selected_in_world}
    events = {
        e["id"] for c, items in bundle.calendar.events.items() for e in items if c in selected
    }
    threads = {t.thread_id for t in state.world.email.threads}
    drive = {f.key for f in state.world.drive_spec.files if f.picked}
    sessions = {p.key for p in spec.activity.planned_sessions}

    def want(where: str, found: str | None, known: set[str]) -> None:
        if found is not None and found not in known:
            problems.append(f"{where}: unknown {found}")

    for g in spec.profile.goals:
        want(f"goal {g.goal_id}", g.project, projects)
        for event in g.links.events:
            want(f"goal {g.goal_id}", event, events)
        for thread in g.links.threads:
            want(f"goal {g.goal_id}", thread, threads)
        for file in g.links.files:
            want(f"goal {g.goal_id}", file, drive)
        ids = {m.milestone_id for m in g.milestones}
        for m in g.milestones:
            for dep in m.depends_on:
                want(m.milestone_id, dep, ids)
    lists = {x.key for x in spec.tasks.lists}
    for t in spec.tasks.tasks:
        want(f"task {t.key}", t.list, lists)
        want(f"task {t.key}", t.goal, set(state.goals))
        want(f"task {t.key}", t.milestone, set(state.milestones))
        want(f"task {t.key}", t.fact, facts)
        want(f"task {t.key}", t.commitment, commitments)
    for change in spec.tasks.changes:
        want("task change", change.task, set(state.tasks))
    contacts = {c.key for c in spec.contacts.contacts}
    for c in spec.contacts.contacts:
        want(f"contact {c.key}", c.person, people)
    for edit in spec.contacts.changes:
        want("contact change", edit.contact, contacts)
    for person in spec.github.logins:
        want("github login", person, people)
    for repo in spec.github.repositories:
        want(f"repository {repo.key}", repo.project, projects)
    for done in spec.activity.commitments_done:
        want("commitment done", done.commitment, commitments)
    for p in spec.activity.planned_sessions:
        want(f"session {p.key}", p.goal, set(state.goals))
        want(f"session {p.key}", p.milestone, set(state.milestones))
    topics = (
        set(state.goals) | set(state.milestones) | facts | commitments | projects | sessions
        | {e.event_id for e in state.instances(datetime.max.replace(tzinfo=UTC))} | events
    )  # fmt: skip
    for s in spec.activity.suggestions:
        want("suggestion", s.topic, topics)
    for mute in spec.profile.mutes:
        want("mute", mute.topic, topics)
    for b in spec.activity.briefs_viewed:
        want("brief", b.event, topics)
    return problems


def check_goals(state: Mvp3State) -> list[str]:
    """The profile agrees with the persona and the timeline, and every record passes the
    contracts."""
    problems = []
    bundle, world = state.bundle, state.bundle.world
    persona = {g.goal_id for g in bundle.persona.goals}
    if missing := sorted(persona - set(state.goals)):
        problems.append(f"goals of the persona without an MVP 3 goal: {missing}")
    steps = [s for s in bundle.timeline.steps if s.kind is StepKind.GOAL_CHANGE and s.goal_id]
    for step in steps:
        goal = state.goals.get(step.goal_id or "")
        if goal and not any(c.at == step.at for c in goal.changes) and step.at > goal.created_at:
            problems.append(f"goal {goal.goal_id}: the timeline changes it at {step.at}")
    for goal in state.goals.values():
        if goal.created_at < state.spec.profile.app_since:
            problems.append(f"goal {goal.goal_id}: created before the app had goals")
        rows = [r for r in goal_versions(state) if r["id"] == goal.goal_id]
        for row in rows:
            confirmed = row["completion_condition_confirmed"]
            values = {
                "goal_id": _uid(world.world_id, "goal", goal.goal_id),
                "title": goal.title,
                "goal_type": goal.goal_type,
                "status": row["status"],
                "target_date": goal.target_date,
                "completion_condition": goal.completion_condition,
                "completion_condition_confirmed": confirmed,
                "priority": goal.priority,
                "origin": goal.origin,
                "created_at": goal.created_at,
                "updated_at": row["at"],
                "row_version": row["version"],
            }
            problems += _valid(Goal, values, f"goal {goal.goal_id}")
        milestones = []
        for i, m in enumerate(goal.milestones):
            values = {
                "milestone_id": _uid(world.world_id, "milestone", m.milestone_id),
                "goal_id": _uid(world.world_id, "goal", goal.goal_id),
                "order_index": i,
                "title": m.title,
                "due": m.due,
                "due_precision": "date" if m.due else "none",
                "estimate_hours": m.estimate_hours,
                "completion_condition": m.completion_condition,
                "depends_on": [_uid(world.world_id, "milestone", d) for d in m.depends_on],
                "status": "done" if m.done_at else "planned",
                "status_actor": StatusActor.USER if m.done_at else None,
            }
            problems += (found := _valid(GoalMilestone, values, m.milestone_id))
            if not found:
                milestones.append(GoalMilestone.model_validate(values))
        window = {"window_end": goal.target_date} if goal.target_date else {}
        problems += [
            f"goal {goal.goal_id}: {code}" for code in check_milestones(milestones, **window)
        ]
    return problems


def _valid(model: Any, values: dict[str, Any], where: str) -> list[str]:
    try:
        model.model_validate(values)
    except ValidationError as exc:
        return [f"{where}: {e['msg']}" for e in exc.errors()]
    return []


def check_fixtures(state: Mvp3State) -> list[str]:
    """Something of each kind to sync, reserved domains, dates only where a statement covers
    them, and a linked task that never disagrees with the fact or commitment it tracks."""
    spec, world = state.spec, state.bundle.world
    problems = []
    visible = [
        t for t in spec.tasks.tasks if state.fixtures.revisions[f"tasks:{t.key}"][0].selected
    ]
    ops = {c.op for c in spec.tasks.changes if c.at > spec.tasks.connect_at}
    counts = {
        "selected tasks": (len(visible), MIN_TASKS),
        "contacts": (len(spec.contacts.contacts), MIN_CONTACTS),
        "commits": (len(spec.github.commits), MIN_COMMITS),
        "issues": (len(spec.github.issues), MIN_ISSUES),
        "pull requests": (len(spec.github.pulls), MIN_PULLS),
    }
    problems += [
        f"fixtures: {found} {name}, expected at least {wanted}"
        for name, (found, wanted) in counts.items()
        if found < wanted
    ]
    problems += [f"fixtures: no task {op} after the connection" for op in TASK_OPS if op not in ops]
    if not any(t.due is None for t in spec.tasks.tasks):
        problems.append("fixtures: every task has a due date; one without is needed")
    addresses = [e for c in spec.contacts.contacts for e in c.emails]
    addresses += [c.value or "" for c in spec.contacts.changes if c.op == "add_email"]
    problems += [f"contact address {a} is not on a reserved domain" for a in unreserved(addresses)]
    people = {p.person_id: p for p in state.bundle.persona.people}
    for c in spec.contacts.contacts:
        if c.person and people[c.person].name != c.name and c.person not in c.key:
            first = people[c.person].name.split()
            if not set(c.name.split()) & set(first):
                problems.append(f"contact {c.key}: {c.name!r} is not how {c.person} is named")
    texts = [(f"tasks:{t.key}", f"{t.title} {t.notes or ''}") for t in spec.tasks.tasks]
    texts += [(f"issue {i.number}", f"{i.title} {i.body or ''}") for i in spec.github.issues]
    texts += [(f"pull {i.number}", f"{i.title} {i.body or ''}") for i in spec.github.pulls]
    texts += [(f"commit {c.at}", c.message) for c in spec.github.commits]
    texts += [(f"release {r.tag}", f"{r.name} {r.body or ''}") for r in spec.github.releases]
    for where, text in texts:
        problems += [
            f"{where}: a date or time in free text ({m.group(0)!r}) has no statement"
            for m in DATE_LIKE.finditer(text)
        ]
    for revision in state.fixtures.all():
        if not world.window_start - timedelta(days=400) <= revision.changed_at.date():
            problems.append(f"{revision.source}: long before the world")
        if revision.changed_at.date() > world.window_end:
            problems.append(f"{revision.source}: after the world's window")
    for task in spec.tasks.tasks:
        problems += _tracked(state, task)
        values = {
            "task_id": _uid(world.world_id, "task", task.key),
            "title": task.title,
            "due": task.due,
            "due_precision": "date" if task.due else "none",
            "created_at": task.created_at,
            "updated_at": task.created_at,
        }
        problems += _valid(Task, values, f"task {task.key}")
    return problems


def _tracked(state: Mvp3State, task: Any) -> list[str]:
    if task.fact is None and task.commitment is None:
        return []
    source = f"tasks:{task.key}"
    problems = []
    revisions = [r for r in state.fixtures.revisions[source] if r.selected]
    moments = sorted({r.at for r in revisions} | set(state.mvp2.moments()))
    for at in moments:
        revision = state.fixtures.at(source, at)
        if revision is None or revision.resource.get("deleted"):
            continue
        if revision.resource["status"] == "completed" or "due" not in revision.resource:
            continue
        due = date.fromisoformat(revision.resource["due"][:10])
        if task.commitment:
            if state.mvp2.commitment(task.commitment).due != due.isoformat():
                problems.append(f"task {task.key}: due {due}, not the day of {task.commitment}")
            break
        resolution = state.resolution(task.fact, at)
        chosen = resolution.current[0][0].value if resolution.current else None
        if resolution.status == "current" and chosen is not None and not same_value(chosen, due):
            problems.append(f"task {task.key}: due {due} at {at}, but {task.fact} is {chosen}")
            break
    return problems


def assemble_mvp3(spec_dir: Path) -> tuple[BuiltMvp3 | None, list[str]]:
    google, problems = assemble(spec_dir)
    if google is None or problems:
        return None, problems
    if not (spec_dir / MVP3_SPEC_DIR).is_dir():
        return None, ["spec/mvp3/ is missing"]
    spec = load_mvp3_spec(spec_dir)
    state = Mvp3State(google.world(), spec, render_fixtures(google.merged, spec))
    problems = _refs(state)
    if problems:
        return None, problems
    problems += check_goals(state) + check_fixtures(state)
    tracked = {
        f"tasks:{t.key}": {
            k: v for k, v in (("fact", t.fact), ("commitment", t.commitment)) if v is not None
        }
        for t in spec.tasks.tasks
        if t.fact or t.commitment
    }
    rows = statements(state.fixtures, subjects_of(state), tracked)
    gold = build_mvp3_gold(state, spec.cases)
    return BuiltMvp3(state, spec, rows, gold), problems + gold.problems


def check_mvp3(world_dir: Path) -> list[str]:
    refuse_locked(world_dir)
    return assemble_mvp3(world_dir / "spec")[1]


# --- outputs ----------------------------------------------------------------------------------


def _spec_hash(spec_dir: Path) -> str:
    parts = b""
    for path in sorted((spec_dir / MVP3_SPEC_DIR).glob("*.yaml")):
        parts += path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n")
    return _sha(parts)


def build_mvp3(world_dir: Path, *, git_sha: str | None = None) -> Mvp3Report:
    refuse_locked(world_dir)
    built, problems = assemble_mvp3(world_dir / "spec")
    if problems or built is None:
        raise BuildError(problems)
    for name in OUTPUT_DIRS:
        shutil.rmtree(world_dir / name, ignore_errors=True)
    state, spec, world = built.state, built.spec, built.state.bundle.world
    documents, changes = fixture_files(state.fixtures)
    for path, document in documents.items():
        _write(world_dir / path, _pretty(document))
    for path, rows in changes.items():
        _jsonl(world_dir / path, rows)
    out = world_dir / "mvp3"
    profile = spec.profile.model_dump(mode="json", exclude={"goals"})
    _write(out / "profile.json", _pretty({"timezone": world.timezone, **profile}))
    _jsonl(out / "goals.jsonl", goal_versions(state))
    activities = activity_rows(state)
    _jsonl(out / "activity.jsonl", activities)
    _jsonl(out / "app_records.jsonl", app_records(state))
    _jsonl(out / "ledger.jsonl", built.statements)
    _jsonl(out / "sources.jsonl", source_rows(state))
    for name, rows in built.gold.files().items():
        _jsonl(out / "gold" / f"{name}.jsonl", rows)
    files = sorted(
        p
        for name in OUTPUT_DIRS
        for p in (world_dir / name).rglob("*")
        if p.is_file() and p.name != "manifest.json" and not p.name.startswith(".")
    )
    manifest = {
        "world_id": world.world_id,
        "partition": world.partition.value,
        "seed": world.seed,
        "parts": ["tasks", "contacts", "github", "goals", "activity", "gold"],
        "generator": {
            "name": "autonoetic-worldgen",
            "version": GENERATOR_VERSION,
            "mvp3_renderer": MVP3_RENDERER_VERSION,
            "git_sha": git_sha,
        },
        "generation": {"text": "hand-written specification", "model": None},
        "spec_mvp3_sha256": _spec_hash(world_dir / "spec"),
        "files": [
            {
                "path": p.relative_to(world_dir).as_posix(),
                "sha256": _sha(p.read_bytes()),
                "bytes": p.stat().st_size,
            }
            for p in files
        ],
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    (out / "manifest.json").write_text(text, encoding="utf-8", newline="\n")
    rows = [*built.gold.proactive, *built.gold.planning]
    return Mvp3Report(
        world_id=world.world_id,
        goals=len(spec.profile.goals),
        milestones=sum(len(g.milestones) for g in spec.profile.goals),
        tasks=len(spec.tasks.tasks),
        contacts=len(spec.contacts.contacts),
        repositories=len(spec.github.repositories),
        github_items=sum(s.startswith("github:") for s in state.fixtures.revisions),
        activities=len(activities),
        statements=len(built.statements),
        cases=case_counts(rows),
        files=len(files),
        manifest_sha256=_sha(text.encode("utf-8")),
    )


def case_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(
        "counterfactual" if "counterfactual_of" in r else str(r["family"]) for r in rows
    )
    return {k: counts[k] for k in ("proactive", "silence", "planning", "counterfactual")}


def verify_mvp3(world_dir: Path) -> list[str]:
    """Compare every MVP 3 file with ``mvp3/manifest.json``."""
    manifest = json.loads((world_dir / "mvp3" / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    listed = {entry["path"] for entry in manifest["files"]}
    for entry in manifest["files"]:
        path = world_dir / entry["path"]
        if not path.exists():
            problems.append(f"missing {entry['path']}")
        elif _sha(path.read_bytes()) != entry["sha256"]:
            problems.append(f"changed {entry['path']}")
    for name in OUTPUT_DIRS:
        for path in sorted((world_dir / name).rglob("*")):
            relative = path.relative_to(world_dir).as_posix()
            if path.is_file() and path.name != "manifest.json" and relative not in listed:
                problems.append(f"unexpected {relative}")
    return problems
