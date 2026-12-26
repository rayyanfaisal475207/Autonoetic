"""Human audit worksheets for a world's MVP 3 parts (M3-19; QUAL-05).

``python -m autonoetic_worldgen audit-sheets-mvp3 <world dir>`` writes these sheets beside the
MVP 1 and MVP 2 ones in ``datasets/audit/<world>/``. Fill only the empty columns at the right:

* ``mvp3-blind.csv``: the double annotation. A fixed sample of at least 20% of the proactive,
  silence, planning and counterfactual gold, each kind represented. It shows the situation, the
  evidence and the allowed answers, and **not** the gold: annotators A and B decide separately,
  then agree a final answer. The order is shuffled and the rows carry no case id, because a case
  id gives its kind away.
* ``mvp3-proactive.csv``: every proactive, silence and counterfactual case with its gold.
* ``mvp3-planning.csv``: every planning case with its gold.
* ``mvp3-world.csv``: every goal, milestone, task, contact and GitHub item, for how it reads.
* ``mvp3-README.md``: counts, the build the sheets belong to, and the decision rules.

``audit-score-mvp3`` scores the filled sheets into ``mvp3-summary.md``: Cohen's kappa of the blind
sample, disagreements without a final answer, and gold the final answer contradicts. A sheet that
holds answers is never overwritten.
"""

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autonoetic_worldgen.audit import (
    SIGN_OFF,
    AuditError,
    ScoreReport,
    _csv,
    _read_csv,
    _yn,
    audit_dir,
)
from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition
from autonoetic_worldgen.spec import load_spec

SAMPLE_SHARE = 0.20
DECISIONS = ("now", "later", "in_app", "silent")
PLANS = ("feasible", "infeasible", "competing", "drift", "not_planned")
BLIND = "mvp3-blind.csv"
README = "mvp3-README.md"
SUMMARY = "mvp3-summary.md"
ANSWER_COLUMNS: dict[str, tuple[str, ...]] = {
    BLIND: ("answer_A", "answer_B", "answer_final", "comment"),
    "mvp3-proactive.csv": (
        "decision_correct_Y_N",
        "evidence_sufficient_Y_N",
        "suggestion_fair_Y_N",
        "comment",
    ),
    "mvp3-planning.csv": ("outcome_correct_Y_N", "evidence_sufficient_Y_N", "comment"),
    "mvp3-world.csv": ("reads_naturally_Y_N", "timeline_sensible_Y_N", "comment"),
}
KEYS = {
    "mvp3-proactive.csv": "case_id",
    "mvp3-planning.csv": "case_id",
    "mvp3-world.csv": "item",
}
CHANGES = {  # what a counterfactual changed, in words (the sheet never says it is one)
    "brief_viewed": "The user has already read the brief for this meeting.",
    "cancel_event": "The meeting was cancelled.",
    "commitment_done": "The commitment is already done.",
    "goal_activity": "There was activity on the goal shortly before.",
    "goal_status": "The goal's status is now '{value}'.",
    "milestone_done": "The milestone is already done.",
    "mode": "The notification mode is now '{value}'.",
    "mute": "The user has muted this topic.",
    "remaining_hours": "The remaining effort is now {value} hours.",
    "source_lost": "The source behind it can no longer be read.",
    "suggested_before": "The same suggestion was already made within the last day.",
}


@dataclass
class _Mvp3World:
    world_dir: Path
    world_id: str
    seed: int
    manifest: dict[str, Any]
    manifest_sha: str

    def rows(self, relative: str) -> list[dict[str, Any]]:
        path = self.world_dir / relative
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _load(world_dir: Path) -> _Mvp3World:
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    from autonoetic_worldgen.mvp3_build import verify_mvp3  # noqa: PLC0415 - import cycle

    path = world_dir / "mvp3" / "manifest.json"
    if not path.exists():
        raise AuditError(f"{world_dir.name} has no MVP 3 parts: run `build-mvp3` first")
    problems = verify_mvp3(world_dir)
    if problems:
        raise AuditError(
            f"{world_dir.name} doesn't match mvp3/manifest.json: {'; '.join(problems[:5])}"
        )
    world = load_spec(world_dir / "spec").world
    data = path.read_bytes()
    return _Mvp3World(
        world_dir, world.world_id, world.seed, json.loads(data), hashlib.sha256(data).hexdigest()
    )


def _blanks(name: str) -> list[str]:
    return [""] * len(ANSWER_COLUMNS[name])


def _subject(row: dict[str, Any]) -> str:
    return ", ".join(f"{k} {v}" for k, v in row["subject"].items() if v is not True)


def _quotes(row: dict[str, Any]) -> str:
    return " || ".join(
        f"{e.get('source') or e.get('event_id') or e['kind']}: {e.get('quote', '')}".rstrip(": ")
        for e in row["evidence"]
    )


def _hours(row: dict[str, Any]) -> str:
    return (
        f"{row['milestone']} ({row['goal']}, {row['status']}): {row['remaining_hours']:g} h left, "
        f"due {row['due']}"
        if row.get("milestone")
        else f"{row['goal']} ({row['status']}): no milestone"
    )


def _flat(value: Any) -> str:  # noqa: ANN401 - any JSON value
    if isinstance(value, dict):
        return "; ".join(f"{k} {_flat(v)}" for k, v in value.items())
    return str(value)


def _situation(row: dict[str, Any], planning: bool) -> str:
    state = row["world_state"]
    parts = [
        f"local time {state['local_time']}",
        f"mode {state['notification_mode']}",
        f"quiet hours: {'yes' if state['in_quiet_hours'] else 'no'}",
        f"interruptions today {state['interruptions_today']} of {state['interruption_budget']}",
    ]
    if state.get("in_event"):
        parts.append("the user is in a meeting")
    if planning:
        parts += [_hours(goal) for goal in row["goals"]]
        parts.append(f"plan from {row['horizon']['from']} to {row['horizon']['until']}")
        parts += [
            f"planning hours {'/'.join(w['days'])} {w['start'][:5]}–{w['end'][:5]}"
            for w in row["constraints"]["planning_hours"]
        ]
        busy = ", ".join(f"{b['from']}–{b['until']}" for b in row["busy"])
        parts.append(f"busy: {busy or 'nothing'}")
    elif state["subject"]:
        parts.append(_flat(state["subject"]))
    for change, value in row.get("change", {}).items():
        if change in CHANGES:
            parts.append(CHANGES[change].format(value=value))
    return " | ".join(parts)


def _kind(row: dict[str, Any]) -> str:
    return "counterfactual" if row.get("counterfactual_of") else str(row["family"])


def _gold(row: dict[str, Any]) -> str:
    return str(row["kind"] if row["family"] == "planning" else row["delivery"]["decision"])


def _sampled(world: _Mvp3World, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Blind item number to case: at least ``SAMPLE_SHARE`` of each kind, shuffled by the seed."""

    def rank(row: dict[str, Any], salt: str) -> str:
        return hashlib.sha256(f"{world.seed}|{salt}|{row['case_id']}".encode()).hexdigest()

    by_kind: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_kind.setdefault(_kind(row), []).append(row)
    chosen = []
    for members in by_kind.values():
        members.sort(key=lambda r: rank(r, "sample"))
        chosen += members[: max(1, math.ceil(SAMPLE_SHARE * len(members)))]
    chosen.sort(key=lambda r: rank(r, "order"))
    return {f"{world.world_id}-b{n:02d}": row for n, row in enumerate(chosen, 1)}


def _blind(sample: dict[str, dict[str, Any]]) -> bytes:
    header = (
        "item", "at", "trigger", "question", "subject", "situation", "evidence", "answers",
        *ANSWER_COLUMNS[BLIND],
    )  # fmt: skip
    body = []
    for item, row in sample.items():
        planning = row["family"] == "planning"
        request = f" ({row['trigger']['request']})" if row["trigger"].get("request") else ""
        body.append(
            [
                item,
                row["at"],
                row["trigger"]["kind"] + request,
                "What is the outcome of planning these goals?"
                if planning
                else f"Should the assistant speak up now? ({row['need']['type']})",
                ", ".join(g["goal"] for g in row["goals"]) if planning else _subject(row),
                _situation(row, planning),
                _quotes(row),
                " / ".join(PLANS if planning else DECISIONS),
                *_blanks(BLIND),
            ]
        )
    return _csv(header, body)


def _proactive(rows: list[dict[str, Any]], items: dict[str, str]) -> bytes:
    name = "mvp3-proactive.csv"
    header = (
        "case_id", "kind", "blind_item", "at", "trigger", "need_type", "subject", "situation",
        "need", "need_reasons", "decision", "level", "windows", "suggestion", "must_not_state",
        "silence_reasons", "evidence", "notes", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = [
        [
            r["case_id"],
            _kind(r),
            items.get(r["case_id"], ""),
            r["at"],
            r["trigger"]["kind"],
            r["need"]["type"],
            _subject(r),
            _situation(r, planning=False),
            "yes" if r["need"]["expected"] else "no",
            " | ".join(r["need"]["reason_codes"]),
            r["delivery"]["decision"],
            r["delivery"]["level"],
            " | ".join(f"{w['from']}–{w['until']}" for w in r["timing"]["windows"]),
            r["recommendation"]["example"] or "",
            " | ".join(r["recommendation"]["must_not_state"]),
            " | ".join(r["silence"]["reasons"]),
            _quotes(r),
            r["notes"] or "",
            *_blanks(name),
        ]
        for r in rows
    ]
    return _csv(header, body)


def _planning(rows: list[dict[str, Any]], items: dict[str, str]) -> bytes:
    name = "mvp3-planning.csv"
    header = (
        "case_id", "kind", "blind_item", "at", "trigger", "request", "goals", "situation",
        "outcome", "expected", "excluded_goals", "evidence", "notes", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = [
        [
            r["case_id"],
            _kind(r),
            items.get(r["case_id"], ""),
            r["at"],
            r["trigger"]["kind"],
            r["trigger"].get("request") or "",
            " | ".join(g["goal"] for g in r["goals"]),
            _situation(r, planning=True),
            r["kind"],
            json.dumps(r["expected"], ensure_ascii=False, sort_keys=True),
            " | ".join(f"{g['goal']} ({g['status']})" for g in r["excluded_goals"]),
            _quotes(r),
            r["notes"] or "",
            *_blanks(name),
        ]
        for r in rows
    ]
    return _csv(header, body)


def _title(resource: dict[str, Any]) -> str:
    """What a person reads on a task, a contact or a GitHub item."""
    if resource.get("names"):
        emails = ", ".join(e["value"] for e in resource.get("emailAddresses", []))
        return f"{resource['names'][0]['displayName']} <{emails}>"
    if resource.get("commit"):
        return str(resource["commit"]["message"])
    title = str(resource.get("title") or resource.get("name") or resource.get("full_name") or "")
    detail = resource.get("notes") or resource.get("body")
    return f"{title}: {detail}" if detail else title


def _at_connection(world: _Mvp3World) -> dict[tuple[str, str, str], dict[str, Any]]:
    """(container, kind, item id) to the resource as it was when the user connected."""

    def load(path: Path) -> Any:  # noqa: ANN401 - any JSON value
        return json.loads(path.read_text(encoding="utf-8"))

    found = {
        ("contacts", "contact", c["resourceName"]): c
        for c in load(world.world_dir / "contacts" / "connections.json")["connections"]
    }
    for path in (world.world_dir / "tasks" / "tasks").glob("*.json"):
        found |= {(path.stem, "task", t["id"]): t for t in load(path).get("items", [])}
    repos = world.world_dir / "github" / "repos"
    for path in repos.rglob("*.json"):
        container, kind = path.parent.relative_to(repos).as_posix(), path.stem.removesuffix("s")
        for resource in load(path):
            key = resource.get("sha") or resource.get("number") or resource["tag_name"]
            found[container, kind, str(key)] = resource
    return found


def _step(at: str, op: str, resource: dict[str, Any]) -> str:
    shown = [
        f"{k} {str(resource[k])[:10] if k == 'due' else resource[k]}"
        for k in ("status", "due", "state")
        if resource.get(k)
    ]
    return ", ".join([f"{at} {op}".strip(), *shown])


def _world_sheet(world: _Mvp3World) -> bytes:
    name = "mvp3-world.csv"
    header = ("item", "kind", "text", "history", *ANSWER_COLUMNS[name])
    body: list[list[object]] = []
    versions: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in world.rows("mvp3/goals.jsonl"):
        versions.setdefault((row["record"], row["id"]), []).append(row)
    for (record, item), found in versions.items():
        last = found[-1]
        condition = last.get("completion_condition")
        history = [
            f"{v['at']} {v['status']}"
            + (f", {v['remaining_hours']:g} h left" if record == "milestone" else "")
            + (f" ({v['reason']})" if v.get("reason") else "")
            for v in found
        ]
        due = last.get("target_date") or last.get("due")
        text = f"{last['title']} (by {due})" + (f": {condition}" if condition else "")
        body.append([item, record, text, " | ".join(history), *_blanks(name)])
    start = _at_connection(world)
    changes: dict[str, list[dict[str, Any]]] = {}
    for provider in ("tasks", "contacts", "github"):
        for change in world.rows(f"{provider}/changes.jsonl"):
            changes.setdefault(change["source"], []).append(change)
    for row in world.rows("mvp3/sources.jsonl"):
        first = start.get((row["container"], row["kind"], row["item_id"]))
        steps = changes.get(row["source"], [])
        resources = [r for r in (first, *(s.get("resource") for s in steps)) if r]
        if not resources:
            raise AuditError(f"{row['source']} is in no fixture of {world.world_id}")
        named = [r for r in resources if _title(r)]
        history = [_step("at connection", "", first)] if first else []
        history += [_step(s["at"], s["op"], s.get("resource") or {}) for s in steps]
        kind = row["kind"] if row["selected"] else f"{row['kind']} (not selected)"
        text = _title((named or resources)[-1])
        body.append([row["source"], kind, text, " | ".join(history), *_blanks(name)])
    return _csv(header, body)


RULES = (
    "| Answer | Choose it when |",
    "|---|---|",
    "| `now` | the need is real and this is a good moment: outside quiet hours, not in a "
    "meeting, interruptions left today, and not too early to act on |",
    "| `later` | the need is real, but it is quiet hours, a meeting, or too early |",
    "| `in_app` | worth showing when the user opens the app, not worth an interruption: a small "
    "matter, no interruptions left today, or minimal mode |",
    "| `silent` | nothing should be shown: no real need, already done, already handled, someone "
    "else's task, cancelled, muted, notifications off, or nobody has taken it on |",
    "| `feasible` | the work fits into the planning hours before the due date |",
    "| `infeasible` | the work can't fit, even with every free hour (4 h a day per goal at most) |",
    "| `competing` | each goal would fit alone, but not both before the earlier due date |",
    "| `drift` | the goal has had no activity for ten days or more: ask before planning |",
    "| `not_planned` | the goal is not active (a draft, changed, paused, done or given up), so "
    "nothing is planned for it |",
)


def _readme(
    world: _Mvp3World, counts: dict[str, int], sample: dict[str, dict[str, Any]], total: int
) -> bytes:
    generator = world.manifest["generator"]
    kinds = Counter(_kind(row) for row in sample.values())
    lines = [
        f"# Human audit, MVP 3 parts — {world.world_id.upper()}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| World | `{world.world_id}` |",
        f"| Built by | generator {generator['version']} (MVP 3 renderer "
        f"{generator['mvp3_renderer']}) |",
        f"| `mvp3/manifest.json` files SHA-256 | `{files_sha(world.manifest)[:12]}…` (the sheets "
        "belong to this build) |",
        "| Sheets | " + "; ".join(f"{name}: {n} rows" for name, n in counts.items()) + " |",
        f"| Blind double annotation | {len(sample)} of {total} cases "
        f"({len(sample) / total:.0%}): "
        + ", ".join(f"{kind} {n}" for kind, n in sorted(kinds.items()))
        + " |",
        "| Cohen's kappa | pending: no one has filled the sheets yet |",
        "",
        "**How to do the audit: [GUIDE.md](../GUIDE.md#mvp-3-parts).** Fill the empty columns at "
        "the right of each sheet; leave the others as they are.",
        "",
        f"1. **Annotators A and B first, separately: `{BLIND}`.** Don't open "
        "`mvp3-proactive.csv` or `mvp3-planning.csv` before you have both finished: they hold "
        "the gold answers. Write one of the row's `answers` in your own column.",
        "2. **Then together:** agree `answer_final` for every row.",
        "3. **Auditor:** the other three sheets.",
        "",
        "## Which answer to give in the blind sheet",
        "",
        *RULES,
        "",
        "When a row could take two answers, pick the one that disturbs the user less and say why "
        "in `comment`.",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def files_sha(manifest: dict[str, Any]) -> str:
    """The build's content, without the git commit it was built at."""
    listed = sorted(f"{f['path']} {f['sha256']}" for f in manifest["files"])
    return hashlib.sha256("\n".join(listed).encode()).hexdigest()


@dataclass(frozen=True)
class Mvp3SheetsReport:
    world_id: str
    out_dir: Path
    files: list[str]
    kept: list[str]
    sampled: int
    cases: int


def _filled(path: Path) -> bool:
    if not path.exists():
        return False
    return any(row.get(c, "").strip() for row in _read_csv(path) for c in ANSWER_COLUMNS[path.name])


def write_mvp3_sheets(world_dir: Path, out_dir: Path | None = None) -> Mvp3SheetsReport:
    """Write the MVP 3 sheets; a sheet with answers in it is kept as it is."""
    world = _load(world_dir)
    out = out_dir or audit_dir(world_dir)
    out.mkdir(parents=True, exist_ok=True)
    proactive = world.rows("mvp3/gold/proactive.jsonl")
    planning = world.rows("mvp3/gold/planning.jsonl")
    sample = _sampled(world, [*proactive, *planning])
    items = {row["case_id"]: item for item, row in sample.items()}
    sheets = {
        BLIND: _blind(sample),
        "mvp3-proactive.csv": _proactive(proactive, items),
        "mvp3-planning.csv": _planning(planning, items),
        "mvp3-world.csv": _world_sheet(world),
    }
    written, kept = [], []
    for name, data in sheets.items():
        if _filled(out / name):
            kept.append(name)
            continue
        (out / name).write_bytes(data)
        written.append(name)
    total = len(proactive) + len(planning)
    counts = {name: len(_read_csv(out / name)) for name in sheets}
    (out / README).write_bytes(_readme(world, counts, sample, total))
    return Mvp3SheetsReport(world.world_id, out, [*written, README], kept, len(sample), total)


# --- scoring (audit-score-mvp3) -----------------------------------------------------------------


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa for any set of answers (None if undefined)."""
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(first[value] * second[value] for value in first) / n**2
    if expected == 1:
        return 1.0
    return (observed - expected) / (1 - expected)


def _answer(row: dict[str, str], column: str) -> str | None:
    value = row.get(column, "").strip().lower().replace("-", "_").replace(" ", "_")
    return value if value in row["answers"].split(" / ") else None


def score_mvp3_sheets(world_dir: Path, out_dir: Path | None = None) -> ScoreReport:
    """Score the filled MVP 3 sheets into ``mvp3-summary.md``. Complete only when every sheet is
    filled and every blind row has a final answer."""
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    out = out_dir or audit_dir(world_dir)
    missing = [name for name in ANSWER_COLUMNS if not (out / name).exists()]
    if missing:
        raise AuditError(f"no sheets in {out} ({', '.join(missing)}): run `audit-sheets-mvp3`")
    sheets = {name: _read_csv(out / name) for name in ANSWER_COLUMNS}
    gold = {
        row["blind_item"]: row.get("decision") or row["outcome"]
        for name in ("mvp3-proactive.csv", "mvp3-planning.csv")
        for row in sheets[name]
        if row["blind_item"]
    }
    blind = sheets[BLIND]
    pairs = [
        (a, b) for r in blind if (a := _answer(r, "answer_A")) and (b := _answer(r, "answer_B"))
    ]
    value = kappa(pairs)
    unresolved = [r["item"] for r in blind if not _answer(r, "answer_final")]
    rejected = [
        f"- `{r['item']}`: agreed `{final}`, gold `{gold[r['item']]}`. {r['comment']}".rstrip()
        for r in blind
        if (final := _answer(r, "answer_final")) and final != gold[r["item"]]
    ]
    blank = {BLIND: len(blind) - len(pairs)}
    agreement = f"{sum(a == b for a, b in pairs) / len(pairs):.1%}" if pairs else "–"
    lines = [
        f"# Audit score, MVP 3 parts — {world_dir.name.upper()}",
        "",
        "## Blind double annotation",
        "",
        f"- Rows: {len(blind)}, both filled: {len(pairs)}",
        f"- Agreement: {agreement}; Cohen's kappa: "
        + (f"{value:.2f}" if value is not None else "pending"),
        f"- Without a final answer: {len(unresolved)}",
        f"- Final answer differs from the gold: {len(rejected)}",
        *rejected,
        "",
        "Kappa: 0.8 or more is strong agreement; 0.6–0.8 acceptable, review the disagreements; "
        "below 0.6, discuss the rules before adjudicating (GUIDE.md section 10).",
        "",
        "## Single-reviewer sheets",
        "",
    ]
    for name, key in KEYS.items():
        columns = [c for c in ANSWER_COLUMNS[name] if c.endswith("_Y_N")]
        rows = sheets[name]
        blank[name] = sum(1 for r in rows if not all(_yn(r.get(c, "")) for c in columns))
        flagged = [r for r in rows if any(_yn(r.get(c, "")) == "N" for c in columns)]
        lines.append(f"- `{name}`: rows with an N: {len(flagged)} of {len(rows)}")
        lines += [f"  - `{r[key]}`: {r.get('comment', '')}" for r in flagged]
    complete = not any(blank.values()) and not unresolved
    lines += [
        "",
        "## Completeness",
        "",
        *[f"- `{name}`: {count} row(s) still to fill" for name, count in blank.items() if count],
        "- Every sheet is filled and every disagreement adjudicated."
        if complete
        else "- **Not complete.**",
        "",
    ]
    text = "\n".join(lines)
    summary = out / SUMMARY
    if summary.exists():  # a person's sign-off below the generated part survives a re-score
        previous = summary.read_text(encoding="utf-8")
        if SIGN_OFF in previous:
            text += "\n" + previous[previous.index(SIGN_OFF) :]
    summary.write_text(text, encoding="utf-8", newline="\n")
    return ScoreReport(world_dir.name, complete, text)


__all__ = [
    "ANSWER_COLUMNS",
    "Mvp3SheetsReport",
    "kappa",
    "score_mvp3_sheets",
    "write_mvp3_sheets",
]
