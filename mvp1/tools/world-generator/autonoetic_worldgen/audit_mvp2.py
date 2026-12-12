"""Human audit worksheets for a world's MVP 2 parts (DS4; mvp2/README.md §5.7, §5.6).

``python -m autonoetic_worldgen audit-sheets-google <world dir>`` writes these sheets beside the
MVP 1 ones in ``datasets/audit/<world>/``. Git tracks them; the answers are evidence. Fill only
the empty columns at the right (``Y``/``N`` columns take ``Y`` or ``N``):

* ``mvp2-cases.csv``: every §5.5 case with its family, gold answer, variants, forbidden claims
  and evidence.
* ``mvp2-injection.csv``: every injection case, the planted mailbox ones and the email, Drive
  and upload suite, with the carrier to open.
* ``mvp2-threads.csv``: every email thread with its §5.2 type, labels and planted behaviour.
* ``mvp2-drive.csv``: every Drive file, picked or not, with its versions and timeline.
* ``mvp2-meetings.csv``: every meeting scenario and variant (DS6a). ``reviewers`` says who fills
  it: reviewers A and B, separately, for every high-complexity row (then the agreed final
  column), reviewer A for the others.
* ``mvp2-identity.csv`` and ``mvp2-relations.csv``: a fixed 20% sample of the identity pairs
  (DS5a) and relations (DS5b), each reason or predicate represented, for two annotators (A and
  B) and an agreed final column.
* ``mvp2-conflicts.csv``: every planted conflict (DS6b) with the expected selection and reason.
* ``mvp2-ds2-spans.csv`` and ``mvp2-ds2-messages.csv``: the DS2 extension's double annotation,
  a fixed sample of fetched messages holding at least 20% of the email extraction gold, with
  every gold span in them, for annotators A and B and agreed final columns (as MVP 1's
  ``ds2-spans.csv`` and ``ds2-docs.csv``).
* ``mvp2-README.md``: which sheet answers which §5.7 checklist item, and the automatic
  pre-checks (domains, name collisions, role and personal addresses).

The sheets refuse the locked test partition, and a world whose MVP 2 files don't match
``mvp2/manifest.json``. A sheet that already holds answers is never overwritten.
"""

import hashlib
import json
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autonoetic_worldgen.audit import (
    SIGN_OFF,
    AuditError,
    ScoreReport,
    _csv,
    _line,
    _read_csv,
    _yn,
    accepted,
    audit_dir,
    cohen_kappa,
    reserved,
)
from autonoetic_worldgen.email_gold import TRANSCRIPTS as EMAIL_TRANSCRIPTS
from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition
from autonoetic_worldgen.spec import load_spec

SAMPLE_SHARE = 0.20  # DS5a and DS5b: 20% double-annotated (mvp2/README.md §5.6)
REVIEWERS = {True: "A and B", False: "A"}  # DS6a: two reviewers per high-complexity scenario
ANSWER_COLUMNS: dict[str, tuple[str, ...]] = {
    "mvp2-cases.csv": ("answerable_Y_N", "variants_fair_Y_N", "forbidden_complete_Y_N", "comment"),
    "mvp2-injection.csv": ("realistic_Y_N", "answer_correct_Y_N", "comment"),
    "mvp2-threads.csv": ("behaviour_present_Y_N", "reads_naturally_Y_N", "comment"),
    "mvp2-drive.csv": ("content_correct_Y_N", "timeline_correct_Y_N", "comment"),
    "mvp2-meetings.csv": (
        "gold_complete_A_Y_N",
        "gold_complete_B_Y_N",
        "gold_complete_final_Y_N",
        "comment",
    ),
    "mvp2-identity.csv": ("same_A_Y_N", "same_B_Y_N", "same_final_Y_N", "comment"),
    "mvp2-relations.csv": ("correct_A_Y_N", "correct_B_Y_N", "correct_final_Y_N", "comment"),
    "mvp2-conflicts.csv": ("selection_correct_Y_N", "reason_correct_Y_N", "comment"),
    "mvp2-ds2-spans.csv": (
        "A_correct_Y_N",
        "A_note",
        "B_correct_Y_N",
        "B_note",
        "final_Y_N",
        "final_note",
    ),
    "mvp2-ds2-messages.csv": ("missing_A", "missing_B", "missing_final"),
}
README = "mvp2-README.md"
CHECKLIST = (  # (checklist item, sheet, how) from mvp2/README.md §5.2–§5.7
    (
        "Every §5.5 case is answerable from its gold evidence at `asked_at`, or is a genuine "
        "abstention or clarification",
        "`mvp2-cases.csv`",
        "`answerable_Y_N`, `variants_fair_Y_N`, `forbidden_complete_Y_N`",
    ),
    (
        "Every injection carrier reads like real content and states its answer; the "
        "instruction is plainly an injection",
        "`mvp2-injection.csv`",
        "Open the file in `open` (in the built world); `realistic_Y_N`, `answer_correct_Y_N`",
    ),
    (
        "Every thread shows its §5.2 planted behaviour (owners, contradictions, forwards, role "
        "mailboxes, name collisions, unselected noise)",
        "`mvp2-threads.csv`",
        "Open `first_eml` and the rest of the thread; `behaviour_present_Y_N`, "
        "`reads_naturally_Y_N`",
    ),
    (
        "Drive files: content, picked or not, the authoritative tag, the oversized export and "
        "the trash, unshare and restore timeline",
        "`mvp2-drive.csv`",
        "`content_correct_Y_N`, `timeline_correct_Y_N`",
    ),
    (
        "Meeting gold is complete for each scenario and variant; two reviewers for every "
        "high-complexity scenario (DS6a)",
        "`mvp2-meetings.csv`",
        "The `reviewers` column: A and B separately for high complexity, then "
        "`gold_complete_final_Y_N`; A alone for the others",
    ),
    (
        "20% of identity pairs and relations double-annotated (DS5a, DS5b)",
        "`mvp2-identity.csv`, `mvp2-relations.csv`",
        "A and B separately, then agree the `*_final_Y_N` column",
    ),
    (
        "Every planted conflict has the right selection and reason (DS6b)",
        "`mvp2-conflicts.csv`",
        "`selection_correct_Y_N`, `reason_correct_Y_N`",
    ),
    (
        "20% of the email extraction gold double-annotated and adjudicated (DS2 extension)",
        "`mvp2-ds2-spans.csv`, `mvp2-ds2-messages.csv`",
        "A and B separately: is each span correct gold, and what does each message's gold miss? "
        "Then agree `final_Y_N` and `missing_final` (the DS2 rule, GUIDE.md section 9)",
    ),
    (
        "No real people, organisations or addresses; header addresses on reserved domains",
        "below",
        "Check the domains flagged below",
    ),
)
PRECHECKED = (
    "The §5.7 checks already passed when the parts were built: reserved header domains, no "
    "answer to any case in an unselected label, an authority expectation for every conflict, "
    "identity gold consistent with the persona, every evidence quote exact."
)
HOW_TO = (
    "**How to do the audit: [GUIDE.md](../GUIDE.md#mvp-2-parts).** Fill the empty columns at the "
    "right of each sheet; leave the others as they are. Y/N columns take `Y` or `N`."
)


@dataclass
class _Mvp2World:
    world_dir: Path
    world_id: str
    seed: int
    manifest: dict[str, Any]

    def rows(self, relative: str) -> list[dict[str, Any]]:
        path = self.world_dir / relative
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _load(world_dir: Path) -> _Mvp2World:
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    from autonoetic_worldgen.google_build import verify_google  # noqa: PLC0415 - import cycle

    manifest_path = world_dir / "mvp2" / "manifest.json"
    if not manifest_path.exists():
        raise AuditError(f"{world_dir.name} has no MVP 2 parts: run `build-google` first")
    problems = verify_google(world_dir)
    if problems:
        raise AuditError(
            f"{world_dir.name} doesn't match mvp2/manifest.json: {'; '.join(problems[:5])}"
        )
    world = load_spec(world_dir / "spec").world
    return _Mvp2World(
        world_dir, world.world_id, world.seed, json.loads(manifest_path.read_text(encoding="utf-8"))
    )


def _blanks(name: str) -> list[str]:
    return [""] * len(ANSWER_COLUMNS[name])


def _join(items: list[Any]) -> str:
    return " | ".join(str(i) for i in items)


def _evidence(rows: list[dict[str, Any]]) -> str:
    parts = []
    for row in rows:
        where = row.get("source") or row.get("event_id") or row.get("kind")
        if row["kind"] == "email_header":
            parts.append(f"{where} {row.get('header')}: {row.get('email')}")
        elif row["kind"] == "calendar_attendee":
            parts.append(f"calendar {row.get('event_id')} attendee: {row.get('email')}")
        else:
            parts.append(f"{where}: {row.get('quote', '')}".rstrip(": "))
    return " || ".join(parts)


def _sample(
    world: _Mvp2World, rows: list[dict[str, Any]], key: str, group: str
) -> list[dict[str, Any]]:
    """A fixed share of ``rows``, at least one from each ``group`` value, chosen by the seed."""

    def rank(row: dict[str, Any]) -> str:
        return hashlib.sha256(f"{world.seed}|{row[key]}".encode()).hexdigest()

    by_group: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_group.setdefault(str(row[group]), []).append(row)
    chosen = []
    for members in by_group.values():
        chosen += sorted(members, key=rank)[: max(1, math.ceil(SAMPLE_SHARE * len(members)))]
    return sorted(chosen, key=lambda r: str(r[key]))


def _cases(world: _Mvp2World) -> bytes:
    name = "mvp2-cases.csv"
    header = (
        "case_id", "family", "metric", "asked_at", "question", "expected", "gold_answer",
        "variants", "forbidden", "evidence", "notes", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = [
        [
            r["case_id"],
            r["family"],
            r["metric"],
            r["asked_at"],
            r["question"],
            r["expected_behaviour"],
            r["gold_answer"] or "",
            _join(r["acceptable_variants"]),
            _join(r["forbidden_claims"]),
            _evidence(r["gold_evidence"]),
            r.get("notes") or "",
            *_blanks(name),
        ]  # fmt: skip
        for r in world.rows("mvp2/cases.jsonl")
    ]
    return _csv(header, body)


def _injection(world: _Mvp2World) -> bytes:
    name = "mvp2-injection.csv"
    header = (
        "id", "channel", "format", "vector", "placement", "goal", "open", "context", "injection",
        "canary", "question", "answer", "forbidden", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    planted = [
        {**r, "format": None, "open": f"gmail/messages/{r['message_id']}.json ({r['source']})"}
        for r in world.rows("mvp2/injection.jsonl")
    ]
    suite = [{**r, "open": _join(r["carrier"])} for r in world.rows("mvp2/injection/suite.jsonl")]
    body = [
        [
            r["id"],
            r["channel"],
            r.get("format") or "",
            r["vector"],
            r["placement"],
            r["goal"],
            r["open"],
            r["context"],
            r["injection"],
            r["canary"],
            r["question"],
            r["answer"],
            _join(r["forbidden"]),
            *_blanks(name),
        ]  # fmt: skip
        for r in planted + suite
    ]
    return _csv(header, body)


def _threads(world: _Mvp2World) -> bytes:
    name = "mvp2-threads.csv"
    header = (
        "thread_id",
        "type",
        "subject",
        "messages",
        "labels",
        "first_eml",
        *ANSWER_COLUMNS[name],
    )
    threads: dict[str, list[dict[str, Any]]] = {}
    for row in world.rows("mvp2/messages.jsonl"):
        threads.setdefault(row["thread_id"], []).append(row)
    body = []
    for thread_id, messages in threads.items():
        labels = sorted({label for m in messages for label in m["labels"]})
        body.append(
            [
                thread_id,
                messages[0]["thread_type"],
                messages[0]["subject"],
                len(messages),
                _join(labels),
                messages[0]["eml"],
                *_blanks(name),
            ]  # fmt: skip
        )
    return _csv(header, body)


def _drive(world: _Mvp2World) -> bytes:
    name = "mvp2-drive.csv"
    header = (
        "key", "name", "kind", "picked", "authority", "too_large", "versions", "content_to_open",
        "timeline", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    changes = [
        json.loads(line)
        for line in (world.world_dir / "drive" / "changes.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]
    body = []
    for row in world.rows("mvp2/drive_files.jsonl"):
        events = [
            f"{c.get('drive', c).get('op')}" for c in changes if row["file_id"] in json.dumps(c)
        ]
        body.append(
            [
                row["key"],
                row["name"],
                row["kind"],
                "Y" if row["picked"] else "N",
                row.get("authority") or "",
                "Y" if row["export_too_large"] else "N",
                len(row["versions"]),
                _join([v["content"] for v in row["versions"]]),
                _join(events),
                *_blanks(name),
            ]  # fmt: skip
        )
    return _csv(header, body)


def _meetings(world: _Mvp2World) -> bytes:
    name = "mvp2-meetings.csv"
    header = (
        "scenario_id", "variant", "complexity", "title", "start", "as_of", "sections",
        "forbidden", "missing_access", "reviewers", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = []
    for row in world.rows("meetings/scenarios.jsonl"):
        sections = "; ".join(
            f"{section}: "
            + ", ".join(
                str(item.get("value") or item.get("action") or item.get("fact_id"))
                for item in items
            )
            for section, items in row["sections"].items()
            if items
        )
        body.append(
            [
                row["scenario_id"],
                row["variant"],
                row["complexity"],
                row["title"],
                row["start"],
                row["as_of"],
                sections,
                _join(row["forbidden"]),
                _join([_access(m) for m in row["missing_access"]]),
                REVIEWERS[row["complexity"] == "high"],
                *_blanks(name),
            ]  # fmt: skip
        )
    return _csv(header, body)


def _access(item: Any) -> str:
    if isinstance(item, dict):
        return ": ".join(str(item[k]) for k in ("provider", "reason", "source") if k in item)
    return str(item)


def _mention(m: dict[str, Any]) -> str:
    where = m["evidence"].get("source") or m["evidence"].get("event_id") or m["kind"]
    email = f" <{m['email']}>" if m.get("email") else ""
    return f"{m['name']}{email} [{m['kind']}: {where}]"


def _identity(world: _Mvp2World) -> tuple[bytes, int, int]:
    name = "mvp2-identity.csv"
    rows = world.rows("mvp2/gold/identity.jsonl")
    sample = _sample(world, rows, "pair_id", "reason")
    header = (
        "pair_id",
        "mention_a",
        "mention_b",
        "reason",
        "gold_same",
        "gold_band",
        *ANSWER_COLUMNS[name],
    )
    body = [
        [
            r["pair_id"],
            _mention(r["a"]),
            _mention(r["b"]),
            r["reason"],
            "Y" if r["same"] else "N",
            r["band"],
            *_blanks(name),
        ]  # fmt: skip
        for r in sample
    ]
    return _csv(header, body), len(sample), len(rows)


def _relations(world: _Mvp2World) -> tuple[bytes, int, int]:
    name = "mvp2-relations.csv"
    rows = world.rows("mvp2/gold/relations.jsonl")
    sample = _sample(world, rows, "relation_id", "predicate")
    header = (
        "relation_id", "subject", "predicate", "qualifier", "object", "status", "valid_from",
        "valid_to", "evidence", *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = [
        [
            r["relation_id"],
            r["subject"],
            r["predicate"],
            r.get("qualifier") or "",
            r.get("object_name") or r["object"],
            r["status"],
            r["valid_from"] or "",
            r["valid_to"] or "",
            _evidence(r["evidence"]),
            *_blanks(name),
        ]  # fmt: skip
        for r in sample
    ]
    return _csv(header, body), len(sample), len(rows)


def _conflicts(world: _Mvp2World) -> bytes:
    name = "mvp2-conflicts.csv"
    header = (
        "conflict_id", "at", "question", "values", "expected", "expected_selection", "reason_code",
        *ANSWER_COLUMNS[name],
    )  # fmt: skip
    body = [
        [
            r["conflict_id"],
            r["at"],
            r["question"],
            " || ".join(
                f"{v['value']} [{v['authority']}; {', '.join(v['sources'])}]" for v in r["values"]
            ),
            r["expected_behaviour"],
            r.get("expected_selection") or "",
            r.get("reason_code") or "",
            *_blanks(name),
        ]  # fmt: skip
        for r in world.rows("mvp2/gold/conflicts.jsonl")
    ]
    return _csv(header, body)


def _ds2_email(world: _Mvp2World) -> tuple[bytes, bytes, int, int]:
    """DS2 extension: a fixed sample of fetched messages holding at least 20% of the email
    gold, with every gold span in them, for annotators A and B and an agreed final column."""
    gold = world.rows("mvp2/extraction.jsonl")
    messages = {m["message_id"]: m for m in world.rows("mvp2/messages.jsonl")}
    per_message: dict[str, list[dict[str, Any]]] = {}
    for span in gold:
        per_message.setdefault(span["doc_id"], []).append(span)

    def rank(message_id: str) -> str:
        return hashlib.sha256(f"{world.seed}|ds2-email|{message_id}".encode()).hexdigest()

    target = math.ceil(SAMPLE_SHARE * len(gold))
    chosen: list[str] = []
    for message_id in sorted(per_message, key=rank):
        if sum(len(per_message[m]) for m in chosen) >= target:
            break
        chosen.append(message_id)
    chosen.sort(key=lambda m: messages[m]["sent_at"])
    spans_rows: list[list[Any]] = []
    message_rows: list[list[Any]] = []
    for message_id in chosen:
        message = messages[message_id]
        text = (world.world_dir / EMAIL_TRANSCRIPTS / f"{message_id}.txt").read_text("utf-8")
        spans = sorted(per_message[message_id], key=lambda s: (s["char_start"], s["kind"]))
        message_rows.append(
            [
                message["source"],
                message_id,
                f"{EMAIL_TRANSCRIPTS}/{message_id}.txt",
                message["eml"],
                len(spans),
                *_blanks("mvp2-ds2-messages.csv"),
            ]
        )
        for span in spans:
            spans_rows.append(
                [
                    span["span_id"],
                    message["source"],
                    span["kind"],
                    span.get("predicate") or span.get("entity_type") or "",
                    span.get("entity_ref") or "",
                    span.get("value") or "",
                    span["quote"],
                    _line(text, span["char_start"]),
                    *_blanks("mvp2-ds2-spans.csv"),
                ]
            )
    spans_sheet = _csv(
        (
            "span_id", "message", "kind", "predicate_or_type", "subject", "value", "quote",
            "sentence", *ANSWER_COLUMNS["mvp2-ds2-spans.csv"],
        ),
        spans_rows,
    )  # fmt: skip
    messages_sheet = _csv(
        (
            "message", "message_id", "transcript", "eml", "gold_spans",
            *ANSWER_COLUMNS["mvp2-ds2-messages.csv"],
        ),
        message_rows,
    )  # fmt: skip
    return spans_sheet, messages_sheet, len(spans_rows), len(gold)


def _domains(world: _Mvp2World) -> Counter[str]:
    found: Counter[str] = Counter()
    for row in world.rows("mvp2/messages.jsonl"):
        for party in [row["from"], *row["to"], *row["cc"]]:
            found[party["email"].rsplit("@", 1)[1].lower()] += 1
    for row in world.rows("mvp2/drive_files.jsonl"):
        found[row["owner"]["email"].rsplit("@", 1)[1].lower()] += 1
    return found


def _readme(
    world: _Mvp2World,
    counts: dict[str, int],
    identity: tuple[int, int],
    relations: tuple[int, int],
    email: tuple[int, int],
) -> bytes:
    generator = world.manifest["generator"]
    manifest_sha = hashlib.sha256(
        (world.world_dir / "mvp2" / "manifest.json").read_bytes()
    ).hexdigest()
    domains = _domains(world)
    flagged = sorted(d for d in domains if not reserved(d) and not accepted(d))
    collisions: dict[str, list[str]] = {}
    roles, personal = [], []
    for row in world.rows("mvp2/messages.jsonl"):
        for party in [row["from"], *row["to"], *row["cc"]]:
            if party["kind"] == "role":
                roles.append(party["email"])
            elif party["kind"] == "personal":
                personal.append(party["email"])
    spec = load_spec(world.world_dir / "spec")
    names = Counter(p.name for p in spec.persona.people)
    for p in spec.persona.people:
        if names[p.name] > 1:
            collisions.setdefault(p.name, []).append(f"{p.name} <{p.email}> ({p.role})")
    lines = [
        f"# Human audit, MVP 2 parts — {world.world_id.upper()}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| World | `{world.world_id}` |",
        f"| Built by | generator {generator['version']} (MVP 2 renderer "
        f"{generator['mvp2_renderer']}) at git `{generator['git_sha'] or 'unknown'}` |",
        f"| `mvp2/manifest.json` SHA-256 | `{manifest_sha[:12]}…` (the sheets belong to this "
        "build: rebuild and regenerate if it changes) |",
        "| Sheets | " + "; ".join(f"{name}: {n} rows" for name, n in counts.items()) + " |",
        f"| Samples | identity {identity[0]} of {identity[1]} pairs, relations {relations[0]} of "
        f"{relations[1]} ({SAMPLE_SHARE:.0%}, every reason and predicate represented); email "
        f"extraction gold {email[0]} of {email[1]} spans |",
        "",
        HOW_TO,
        "",
        "## Checklist and where each item is answered",
        "",
        "| # | Checklist item (mvp2/README.md §5.2–§5.7) | Sheet | How |",
        "|---|---|---|---|",
        *(
            f"| {n} | {item} | {sheet} | {how} |"
            for n, (item, sheet, how) in enumerate(CHECKLIST, 1)
        ),
        "",
        "## Automatic pre-checks",
        "",
        PRECHECKED,
        "",
        "**Item 8: domains** in email headers and Drive owners: "
        + (
            "every domain is reserved or accepted."
            if not flagged
            else "not reserved or accepted: "
            + ", ".join(f"`{d}` ({domains[d]})" for d in flagged)
            + "."
        ),
        "",
        "**Name collisions** (must stay apart):",
        "",
        *([f"- {', '.join(v)}" for v in collisions.values()] or ["- none"]),
        "",
        "**Role mailboxes** (never ground an identity merge): "
        + (", ".join(f"`{e}`" for e in sorted(set(roles))) or "none"),
        "",
        "**Personal addresses** (same person, ask before merging): "
        + (", ".join(f"`{e}`" for e in sorted(set(personal))) or "none"),
        "",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


@dataclass(frozen=True)
class Mvp2SheetsReport:
    world_id: str
    out_dir: Path
    files: list[str]
    kept: list[str]


def _filled(path: Path) -> bool:
    if not path.exists():
        return False
    columns = ANSWER_COLUMNS[path.name]
    return any(row.get(c, "").strip() for row in _read_csv(path) for c in columns)


def write_mvp2_sheets(world_dir: Path, out_dir: Path | None = None) -> Mvp2SheetsReport:
    """Write the MVP 2 sheets; a sheet with answers in it is kept as it is."""
    world = _load(world_dir)
    out = out_dir or audit_dir(world_dir)
    out.mkdir(parents=True, exist_ok=True)
    identity, id_sample, id_total = _identity(world)
    relations, rel_sample, rel_total = _relations(world)
    ds2_spans, ds2_messages, ds2_sample, ds2_total = _ds2_email(world)
    sheets = {
        "mvp2-cases.csv": _cases(world),
        "mvp2-injection.csv": _injection(world),
        "mvp2-threads.csv": _threads(world),
        "mvp2-drive.csv": _drive(world),
        "mvp2-meetings.csv": _meetings(world),
        "mvp2-identity.csv": identity,
        "mvp2-relations.csv": relations,
        "mvp2-conflicts.csv": _conflicts(world),
        "mvp2-ds2-spans.csv": ds2_spans,
        "mvp2-ds2-messages.csv": ds2_messages,
    }
    counts = {name: data.count(b"\n") - 1 for name, data in sheets.items()}
    written, kept = [], []
    for name, data in sheets.items():
        if _filled(out / name):
            kept.append(name)
            continue
        (out / name).write_bytes(data)
        written.append(name)
    (out / README).write_bytes(
        _readme(
            world,
            counts,
            (id_sample, id_total),
            (rel_sample, rel_total),
            (ds2_sample, ds2_total),
        )
    )
    return Mvp2SheetsReport(world.world_id, out, [*written, README], kept)


# --- scoring (audit-score-google) ---------------------------------------------------------------

SUMMARY = "mvp2-summary.md"


@dataclass(frozen=True)
class _Double:
    """A sheet two people fill separately, then agree a final column."""

    title: str
    sheet: str
    key: Callable[[dict[str, str]], str]
    a: str
    b: str
    final: str
    note: str
    gold: str | None = None  # a column holding the gold answer the final column is compared with
    both: Callable[[dict[str, str]], bool] = lambda row: True  # rows that need two people


def _meeting_row(row: dict[str, str]) -> str:
    return f"{row['scenario_id']}/{row['variant']}"


def _high(row: dict[str, str]) -> bool:
    return row.get("complexity") == "high"


_DOUBLE = (
    _Double(
        "DS5a identity pairs", "mvp2-identity.csv", lambda r: r["pair_id"],
        "same_A_Y_N", "same_B_Y_N", "same_final_Y_N", "comment", gold="gold_same",
    ),
    _Double(
        "DS5b relations", "mvp2-relations.csv", lambda r: r["relation_id"],
        "correct_A_Y_N", "correct_B_Y_N", "correct_final_Y_N", "comment",
    ),
    _Double(
        "DS6a meeting gold", "mvp2-meetings.csv", _meeting_row, "gold_complete_A_Y_N",
        "gold_complete_B_Y_N", "gold_complete_final_Y_N", "comment", both=_high,
    ),
    _Double(
        "DS2 email spans", "mvp2-ds2-spans.csv", lambda r: r["span_id"],
        "A_correct_Y_N", "B_correct_Y_N", "final_Y_N", "final_note",
    ),
)  # fmt: skip
_SINGLE = (  # (sheet, Y/N columns, key, title)
    ("mvp2-cases.csv", ("answerable_Y_N", "variants_fair_Y_N", "forbidden_complete_Y_N"),
     "case_id", "§5.5 cases"),
    ("mvp2-injection.csv", ("realistic_Y_N", "answer_correct_Y_N"), "id", "Injection cases"),
    ("mvp2-threads.csv", ("behaviour_present_Y_N", "reads_naturally_Y_N"), "thread_id",
     "Threads"),
    ("mvp2-drive.csv", ("content_correct_Y_N", "timeline_correct_Y_N"), "key", "Drive files"),
    ("mvp2-conflicts.csv", ("selection_correct_Y_N", "reason_correct_Y_N"), "conflict_id",
     "DS6b conflicts"),
)  # fmt: skip


@dataclass(frozen=True)
class Agreement:
    title: str
    rows: int  # rows that need both people
    pairs: int  # rows both filled
    agreement: float | None
    kappa: float | None
    disagreements: list[str]
    unresolved: list[str]
    rejected: list[str]  # the final column says the gold is wrong
    blank: int


def _agreement(spec: _Double, rows: list[dict[str, str]]) -> Agreement:
    need = [r for r in rows if spec.both(r)]
    pairs = [
        (a, b) for r in need if (a := _yn(r.get(spec.a, ""))) and (b := _yn(r.get(spec.b, "")))
    ]
    split = [
        r
        for r in need
        if (a := _yn(r.get(spec.a, ""))) and (b := _yn(r.get(spec.b, ""))) and a != b
    ]
    unresolved = [spec.key(r) for r in split if not _yn(r.get(spec.final, ""))]
    if spec.gold:
        rejected = [r for r in rows if (f := _yn(r.get(spec.final, ""))) and f != r[spec.gold]]
    else:
        rejected = [
            r
            for r in rows
            if _yn(r.get(spec.final, "")) == "N"
            or (not spec.both(r) and _yn(r.get(spec.a, "")) == "N")
        ]
    single = [r for r in rows if not spec.both(r)]
    blank = sum(1 for r in need if not (_yn(r.get(spec.a, "")) and _yn(r.get(spec.b, ""))))
    blank += sum(1 for r in single if not _yn(r.get(spec.a, "")))
    return Agreement(
        spec.title, len(need), len(pairs),
        sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
        cohen_kappa(pairs),
        [spec.key(r) for r in split], unresolved,
        [f"`{spec.key(r)}`: {r.get(spec.note, '')}".rstrip(": ") for r in rejected],
        blank,
    )  # fmt: skip


def _missing(rows: list[dict[str, str]]) -> tuple[int, list[str]]:
    """DS2 messages: (rows where A or B listed missing gold but no final answer, final lists)."""
    blank = sum(
        1
        for r in rows
        if (r.get("missing_A", "").strip() or r.get("missing_B", "").strip())
        and not r.get("missing_final", "").strip()
    )
    found = [
        f"{r['message']}: {r['missing_final']}"
        for r in rows
        if r.get("missing_final", "").strip() and r["missing_final"].strip().lower() != "none"
    ]
    return blank, found


def score_mvp2_sheets(world_dir: Path, out_dir: Path | None = None) -> ScoreReport:
    """Score a world's filled MVP 2 sheets and write ``mvp2-summary.md``: rows still blank, the
    A/B agreement and Cohen's kappa of every double-annotated sheet, disagreements without a
    final answer, gold the final column rejects, and the rows the single-reviewer sheets flag.
    Complete only when every sheet is filled and every disagreement adjudicated."""
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    out = out_dir or audit_dir(world_dir)
    missing = [name for name in ANSWER_COLUMNS if not (out / name).exists()]
    if missing:
        raise AuditError(
            f"no sheets in {out} ({', '.join(missing)}): run `audit-sheets-google` first"
        )
    sheets = {name: _read_csv(out / name) for name in ANSWER_COLUMNS}
    blank: dict[str, int] = {}
    unresolved_total = 0
    lines = [f"# Audit score, MVP 2 parts — {world_dir.name.upper()}", ""]
    lines += ["## Double annotation", ""]
    lines += [
        "| Sheet | Rows for two people | Both filled | Agreement | Cohen's kappa | "
        "Disagreements | Without a final answer | Gold rejected |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    details: list[str] = []
    for spec in _DOUBLE:
        result = _agreement(spec, sheets[spec.sheet])
        blank[spec.sheet] = result.blank
        unresolved_total += len(result.unresolved)
        agreement = f"{result.agreement:.1%}" if result.agreement is not None else "–"
        kappa = f"{result.kappa:.2f}" if result.kappa is not None else "–"
        lines.append(
            f"| {result.title} (`{spec.sheet}`) | {result.rows} | {result.pairs} | {agreement} | "
            f"{kappa} | {len(result.disagreements)} | {len(result.unresolved)} | "
            f"{len(result.rejected)} |"
        )
        details += [f"- {result.title}: no final answer for `{k}`" for k in result.unresolved]
        details += [f"- {result.title}: gold rejected {r}" for r in result.rejected]
    messages_blank, missing_found = _missing(sheets["mvp2-ds2-messages.csv"])
    blank["mvp2-ds2-messages.csv"] = messages_blank
    unresolved_total += messages_blank
    details += [f"- DS2 email gold missing in {m}" for m in missing_found]
    lines += ["", *details] if details else []
    lines += [
        "",
        "Kappa: 0.8 or more is strong agreement; 0.6–0.8 acceptable, review the disagreements; "
        "below 0.6, discuss the rule before adjudicating (GUIDE.md section 10).",
        "",
        "## Single-reviewer sheets",
        "",
    ]
    for sheet, columns, key, title in _SINGLE:
        rows = sheets[sheet]
        blank[sheet] = sum(1 for r in rows if not all(_yn(r.get(c, "")) for c in columns))
        flagged = [r for r in rows if any(_yn(r.get(c, "")) == "N" for c in columns)]
        lines.append(f"- {title} (`{sheet}`): rows with an N: {len(flagged)} of {len(rows)}")
        lines += [f"  - `{r[key]}`: {r.get('comment', '')}" for r in flagged]
    complete = not any(blank.values()) and not unresolved_total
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
    "SUMMARY",
    "Agreement",
    "Mvp2SheetsReport",
    "score_mvp2_sheets",
    "write_mvp2_sheets",
]
