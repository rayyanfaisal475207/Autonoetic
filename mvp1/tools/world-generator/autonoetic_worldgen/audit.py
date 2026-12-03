"""Human audit worksheets for a built world (DS1 checklist, DS2 double annotation) and their score.

The human audit checklist in each world's ``audit/audit-report.md`` asks people to check what no
automated test can judge. This module turns each item into a worksheet, so the audit is a series
of rows to fill rather than a hunt through 100 files:

    python -m autonoetic_worldgen audit-sheets datasets/worlds/dev-01
    python -m autonoetic_worldgen audit-score  datasets/worlds/dev-01

``audit-sheets`` writes ``datasets/audit/<world>/`` (tracked in git, unlike the built world):

* ``README.md``: the checklist, which sheet answers which item, and automatic pre-checks
  (email and web domains that are not reserved, name collisions, shared inboxes);
* ``cases.csv``: every evaluation case with its gold answer, variants, forbidden claims and
  evidence quotes (checklist items 2 and 3);
* ``dates.csv``: every gold date span with the rendered file to open, and every calendar event
  with its time zone (item 1);
* ``roman-urdu.csv``: every line of the Roman Urdu documents and every Roman Urdu question
  (item 4, for a fluent speaker);
* ``ds2-docs.csv`` and ``ds2-spans.csv``: a fixed sample of document versions holding at least
  20% of the extraction gold, with every gold span in them, for two annotators and an
  adjudicated final column (item 7). The sample always includes the borderline calls listed in
  ``docs/evidence/ds2-coverage.md``.

The sheets are CSV in UTF-8 with a byte-order mark, so Excel shows Roman Urdu and currency signs
correctly. They are deterministic: the same build gives the same bytes. Sheets that already hold
answers are never overwritten. The world must match its manifest, and the locked test partition
is refused before anything is read.

``audit-score`` reads the filled sheets and writes ``summary.md``: rows still blank, the two
annotators' agreement on the DS2 sample (percentage and Cohen's kappa), disagreements without an
adjudicated answer, gold spans the final column rejects, and what the case and date sheets found.
A ``## Sign-off`` section people add at the end of ``summary.md`` is kept when it is re-scored.
The step-by-step guide for people is ``datasets/audit/GUIDE.md``.
"""

import csv
import hashlib
import io
import json
import math
import random
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition
from autonoetic_worldgen.spec import WorldSpecBundle, load_spec

SAMPLE_SHARE = 0.20  # DS2: 20% of the extraction gold double-annotated (README §5.5)
# Sentences holding the borderline DS2 calls (docs/evidence/ds2-coverage.md, "Merge review").
BORDERLINE = (
    "flag any script above 90%",
    "Prizes for the top three teams",
    "Teams of three",
    "Two nights",
    "10% per day",
    "led by Usama Qadir",
    "approval from Dr. Sana Javed",
)
# The audit report's checklist: (item, sheet, how to answer it).
CHECKLIST = (
    (
        "Dates and time zones read correctly in every rendered format",
        "`dates.csv`",
        "Open `file_to_open` (in the built world) and check the date reads as `as_written`;"
        " for calendar rows, check the time and time zone",
    ),
    (
        "Every case is answerable from its gold evidence, or is a genuine abstention",
        "`cases.csv`",
        "`answerable_Y_N`: Y if the evidence answers the question as of `asked_after_step`"
        " (or nothing does, when `expected` is abstain)",
    ),
    (
        "Acceptable variants and forbidden claims are complete and fair",
        "`cases.csv`",
        "`variants_fair_Y_N`, `forbidden_complete_Y_N`",
    ),
    (
        "Roman Urdu wording is natural",
        "`roman-urdu.csv`",
        "A fluent speaker fills `natural_Y_N` and, for N, `suggested_wording`",
    ),
    (
        "Name collisions and the role mailbox read as intended",
        "below",
        "Read the documents that mention each name and check a reader can tell them apart",
    ),
    (
        "No real people, organisations or addresses",
        "below",
        "Check the domains flagged below, and skim names and addresses for anything real",
    ),
    (
        "20% of extraction gold double-annotated and adjudicated",
        "`ds2-docs.csv`, `ds2-spans.csv`",
        "Two people, separately: is each span correct gold (`A_correct_Y_N` / `B_correct_Y_N`)?"
        " For each document, list statements the gold misses (`missing_A` / `missing_B`)."
        " Then agree `final_Y_N` and `missing_final`. The rule: every statement of a supported"
        " kind is gold (`docs/evidence/ds2-coverage.md`); rows marked borderline come from its"
        " merge review",
    ),
)
RESERVED_SECOND_LEVEL = ("example.com", "example.net", "example.org")  # RFC 2606
RESERVED_TLDS = ("example", "test", "invalid", "localhost")
# Not RFC 2606 names, kept on purpose: university addresses read as real ones in the worlds.
# Decided 2026-12-03 by rayyanfaisal475207 (docs/evidence/ds1.md).
ACCEPTED_DOMAINS = ("example.edu",)
_EMAIL_DOMAIN = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_URL_HOST = re.compile(r"https?://([\w.-]+)")
YES_NO = ("Y", "N")
SIGN_OFF = "## Sign-off"  # what people add to summary.md; audit-score keeps it

# Auditor columns per sheet: what a person fills. Everything else is generated.
ANSWER_COLUMNS: dict[str, tuple[str, ...]] = {
    "cases.csv": ("answerable_Y_N", "variants_fair_Y_N", "forbidden_complete_Y_N", "comment"),
    "dates.csv": ("reads_correctly_Y_N", "comment"),
    "roman-urdu.csv": ("natural_Y_N", "suggested_wording"),
    "ds2-docs.csv": ("missing_A", "missing_B", "missing_final"),
    "ds2-spans.csv": (
        "A_correct_Y_N",
        "A_note",
        "B_correct_Y_N",
        "B_note",
        "final_Y_N",
        "final_note",
    ),
}


class AuditError(Exception):
    """The world can't be audited as asked (not built, changed, or sheets already filled)."""


def audit_dir(world_dir: Path) -> Path:
    """``datasets/audit/<world>`` next to ``datasets/worlds/<world>``."""
    return world_dir.parent.parent / "audit" / world_dir.name


def _jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _csv(header: tuple[str, ...], rows: list[list[object]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return ("﻿" + out.getvalue()).encode("utf-8")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _line(text: str, start: int) -> str:
    begin = text.rfind("\n", 0, start) + 1
    end = text.find("\n", start)
    return text[begin : end if end != -1 else len(text)].strip()


def _filled(path: Path) -> bool:
    if not path.exists():
        return False
    columns = ANSWER_COLUMNS[path.name]
    return any(any(row.get(c, "").strip() for c in columns) for row in _read_csv(path))


def accepted(domain: str) -> bool:
    domain = domain.lower().rstrip(".")
    return any(domain == d or domain.endswith("." + d) for d in ACCEPTED_DOMAINS)


def reserved(domain: str) -> bool:
    domain = domain.lower().rstrip(".")
    if domain.rsplit(".", 1)[-1] in RESERVED_TLDS:
        return True
    return any(domain == d or domain.endswith("." + d) for d in RESERVED_SECOND_LEVEL)


@dataclass
class _World:
    world_dir: Path
    bundle: WorldSpecBundle
    manifest: dict[str, object]
    cases: list[dict[str, object]]
    gold: list[dict[str, object]]
    transcripts: dict[tuple[str, int], str] = field(default_factory=dict)

    @property
    def world_id(self) -> str:
        return self.bundle.world.world_id

    def transcript(self, doc_id: str, version: int) -> str:
        key = (doc_id, version)
        if key not in self.transcripts:
            path = self.world_dir / "transcripts" / doc_id / f"v{version}.txt"
            self.transcripts[key] = path.read_text(encoding="utf-8")
        return self.transcripts[key]

    def file_of(self, doc_id: str, version: int) -> str:
        doc = next(d for d in self.bundle.documents if d.doc_id == doc_id)
        return f"documents/{doc_id}/v{version}.{doc.format}"


def _load(world_dir: Path) -> _World:
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    from autonoetic_worldgen.build import verify_world  # noqa: PLC0415 - avoid an import cycle

    if not (world_dir / "manifest.json").exists():
        raise AuditError(f"{world_dir.name} is not built: run `build` first")
    problems = verify_world(world_dir)
    if problems:
        raise AuditError(f"{world_dir.name} doesn't match its manifest: {'; '.join(problems[:5])}")
    return _World(
        world_dir=world_dir,
        bundle=load_spec(world_dir / "spec"),
        manifest=json.loads((world_dir / "manifest.json").read_text(encoding="utf-8")),
        cases=_jsonl(world_dir / "cases" / "cases.jsonl"),
        gold=_jsonl(world_dir / "gold" / "extraction.jsonl"),
    )


def _evidence_text(world: _World, evidence: list[dict[str, object]]) -> str:
    parts = []
    for item in evidence:
        doc, version = item.get("doc_id"), item.get("version")
        quote = item.get("quote") or ""
        where = (
            f"{doc}@{version}"
            if doc
            else f"{item.get('kind', 'calendar')} {item.get('event_id', '')}".strip()
        )
        parts.append(f"{where}: {quote}")
    return " || ".join(parts)


def _cases_sheet(world: _World) -> bytes:
    header = (
        "case_id",
        "category",
        "language",
        "asked_after_step",
        "question",
        "expected",
        "gold_answer",
        "acceptable_variants",
        "forbidden_claims",
        "gold_evidence",
        "notes",
        *ANSWER_COLUMNS["cases.csv"],
    )
    rows = []
    for case in world.cases:
        found = case.get("gold_evidence")
        evidence = found if isinstance(found, list) else []
        rows.append(
            [
                case["case_id"],
                case["category"],
                case.get("language", "en"),
                case["time_point"],
                case["question"],
                case["expected_behaviour"],
                case.get("gold_answer"),
                " || ".join(case.get("acceptable_variants") or []),  # type: ignore[arg-type]
                " || ".join(case.get("forbidden_claims") or []),  # type: ignore[arg-type]
                _evidence_text(world, evidence),
                case.get("notes"),
                *[""] * len(ANSWER_COLUMNS["cases.csv"]),
            ]
        )
    return _csv(header, rows)


def _dates_sheet(world: _World) -> bytes:
    header = (
        "source",
        "file_to_open",
        "format",
        "as_written",
        "line",
        *ANSWER_COLUMNS["dates.csv"],
    )
    rows: list[list[object]] = []
    blanks = [""] * len(ANSWER_COLUMNS["dates.csv"])
    for span in sorted(
        world.gold,
        key=lambda s: (str(s["doc_id"]), int(str(s["version"])), int(str(s["char_start"]))),
    ):
        if span["kind"] != "date":
            continue
        doc_id, version = str(span["doc_id"]), int(str(span["version"]))
        path = world.file_of(doc_id, version)
        text = world.transcript(doc_id, version)
        rows.append(
            [
                f"{doc_id}@{version}",
                path,
                path.rsplit(".", 1)[-1],
                span["quote"],
                _line(text, int(str(span["char_start"]))),
                *blanks,
            ]
        )
    events_dir = world.world_dir / "calendar" / "events"
    for events_file in sorted(events_dir.glob("*.json")):
        for event in json.loads(events_file.read_text(encoding="utf-8")):
            start, end = event.get("start", {}), event.get("end", {})
            begins = start.get("dateTime") or start.get("date")
            ends = end.get("dateTime") or end.get("date")
            when = f"{begins} to {ends} ({start.get('timeZone', 'no time zone')})"
            recurrence = " ".join(event.get("recurrence", []))
            rows.append(
                [
                    f"calendar {events_file.stem} / {event.get('id')}",
                    f"calendar/events/{events_file.name}",
                    "calendar",
                    when + (f"; {recurrence}" if recurrence else ""),
                    event.get("summary", ""),
                    *blanks,
                ]
            )
    return _csv(header, rows)


def _roman_urdu_sheet(world: _World) -> bytes:
    header = ("source", "text", *ANSWER_COLUMNS["roman-urdu.csv"])
    blanks = [""] * len(ANSWER_COLUMNS["roman-urdu.csv"])
    rows: list[list[object]] = []
    for doc in world.bundle.documents:
        if doc.language != "ur-Latn":
            continue
        for version in doc.versions:
            text = world.transcript(doc.doc_id, version.version)
            for line in text.splitlines():
                if line.strip():
                    rows.append([f"{doc.doc_id}@{version.version}", line.strip(), *blanks])
    for case in world.cases:
        if case.get("language") == "ur-Latn":
            rows.append([f"question {case['case_id']}", case["question"], *blanks])
    return _csv(header, rows)


def sample_documents(world: _World) -> list[tuple[str, int]]:
    """Document versions holding at least ``SAMPLE_SHARE`` of the gold, one version per document.

    Every document with a borderline call comes first (its latest version holding one), then
    documents in a fixed shuffle seeded by the world id (their latest version), until the share
    is reached. The sample never depends on the run, and no document is read twice.
    """
    per_version: Counter[tuple[str, int]] = Counter(
        (str(s["doc_id"]), int(str(s["version"]))) for s in world.gold
    )
    latest: dict[str, int] = {}
    for doc_id, version in sorted(per_version):
        latest[doc_id] = version
    borderline: dict[str, int] = {}
    for doc_id, version in sorted(per_version):
        if any(b in world.transcript(doc_id, version) for b in BORDERLINE):
            borderline[doc_id] = version  # the latest version that holds the call
    rest = sorted(doc for doc in latest if doc not in borderline)
    random.Random(f"ds2-audit-{world.world_id}").shuffle(rest)  # noqa: S311 - a fixed sample
    target = math.ceil(SAMPLE_SHARE * len(world.gold))
    chosen = list(borderline.items())
    for doc_id in rest:
        if sum(per_version[key] for key in chosen) >= target:
            break
        chosen.append((doc_id, latest[doc_id]))
    return sorted(chosen)


def _ds2_sheets(world: _World) -> tuple[bytes, bytes, int]:
    chosen = sample_documents(world)
    docs_rows: list[list[object]] = []
    spans_rows: list[list[object]] = []
    in_sample = 0
    for doc_id, version in chosen:
        spans = sorted(
            (s for s in world.gold if s["doc_id"] == doc_id and s["version"] == version),
            key=lambda s: (int(str(s["char_start"])), str(s["kind"])),
        )
        in_sample += len(spans)
        docs_rows.append(
            [
                f"{doc_id}@{version}",
                f"transcripts/{doc_id}/v{version}.txt",
                world.file_of(doc_id, version),
                len(spans),
                "yes" if any(b in world.transcript(doc_id, version) for b in BORDERLINE) else "",
                *[""] * len(ANSWER_COLUMNS["ds2-docs.csv"]),
            ]
        )
        text = world.transcript(doc_id, version)
        for span in spans:
            spans_rows.append(
                [
                    span["span_id"],
                    f"{doc_id}@{version}",
                    span["kind"],
                    span.get("predicate") or span.get("entity_type"),
                    span.get("entity_ref"),
                    span.get("value"),
                    span["quote"],
                    _line(text, int(str(span["char_start"]))),
                    *[""] * len(ANSWER_COLUMNS["ds2-spans.csv"]),
                ]
            )
    docs = _csv(
        (
            "document",
            "transcript",
            "rendered_file",
            "gold_spans",
            "borderline",
            *ANSWER_COLUMNS["ds2-docs.csv"],
        ),
        docs_rows,
    )
    spans_sheet = _csv(
        (
            "span_id",
            "document",
            "kind",
            "predicate_or_type",
            "subject",
            "value",
            "quote",
            "sentence",
            *ANSWER_COLUMNS["ds2-spans.csv"],
        ),
        spans_rows,
    )
    return docs, spans_sheet, in_sample


def domains(world: _World) -> Counter[str]:
    """Email and web domains in the documents, the persona and the calendar."""
    texts: list[str] = []
    for doc in world.bundle.documents:
        for version in doc.versions:
            texts.append(world.transcript(doc.doc_id, version.version))
    texts += [p.email or "" for p in world.bundle.persona.people]
    texts += [
        p.read_text(encoding="utf-8")
        for p in sorted((world.world_dir / "calendar").rglob("*.json"))
    ]
    found: Counter[str] = Counter()
    for text in dict.fromkeys(texts):
        for match in [*_EMAIL_DOMAIN.findall(text), *_URL_HOST.findall(text)]:
            found[match.lower()] += 1
    return found


def _readme(world: _World, in_sample: int, docs: int) -> bytes:
    found = domains(world)
    unreserved = sorted(d for d in found if not reserved(d) and not accepted(d))
    kept = sorted(d for d in found if accepted(d))
    groups: dict[str, list[str]] = {}
    for person in world.bundle.persona.people:
        if person.collision_group:
            groups.setdefault(person.collision_group, []).append(
                f"{person.name} <{person.email}> ({person.role})"
            )
    inboxes = [
        f"{p.name} <{p.email}> ({p.role})" for p in world.bundle.persona.people if p.role_mailbox
    ]
    generator = world.manifest.get("generator")
    info = generator if isinstance(generator, dict) else {}
    version, git_sha = info.get("version"), str(info.get("git_sha"))[:7]
    sha = hashlib.sha256((world.world_dir / "manifest.json").read_bytes()).hexdigest()
    lines = [
        f"# Human audit — {world.world_id.upper()}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| World | `{world.world_id}` ({world.manifest.get('partition')}) |",
        f"| Built by | generator {version} at git `{git_sha}` |",
        f"| Manifest SHA-256 | `{sha[:12]}…` (the sheets belong to this build:"
        " rebuild and regenerate if it changes) |",
        f"| Sheets | {len(world.cases)} cases; DS2 sample: {docs} document versions,"
        f" {in_sample} of {len(world.gold)} gold spans ({in_sample / len(world.gold):.0%}) |",
        "",
        "**How to do the audit: [../GUIDE.md](../GUIDE.md).** Fill the empty columns at the "
        "right of each sheet; leave the others as they are. Y/N columns take `Y` or `N`. When "
        "every sheet is done, run "
        f"`python -m autonoetic_worldgen audit-score datasets/worlds/{world.world_id}`, add the "
        "sign-off to the `summary.md` it writes, and commit both with the sheets.",
        "",
        "## Checklist and where each item is answered",
        "",
        "| # | Checklist item | Sheet | How |",
        "|---|---|---|---|",
        *[
            f"| {n} | {item} | {sheet} | {how} |"
            for n, (item, sheet, how) in enumerate(CHECKLIST, 1)
        ],
        "",
        "## Automatic pre-checks",
        "",
        "**Item 6: email and web domains.** RFC 2606 reserves `example.com`, `example.net`, "
        "`example.org` and the `.example`, `.test`, `.invalid` and `.localhost` top-level domains.",
        "",
    ]
    if unreserved:
        lines += [
            "These domains are **not** reserved. Confirm each is acceptable,"
            " or change it in the spec:",
            "",
            *[f"- `{d}` ({found[d]} mentions)" for d in unreserved],
        ]
    else:
        lines.append("Every domain is reserved or accepted.")
    if kept:
        lines += [
            "",
            "Accepted on 2026-12-03 although not reserved (university addresses;"
            " `docs/evidence/ds1.md`): " + ", ".join(f"`{d}` ({found[d]})" for d in kept) + ".",
        ]
    lines += ["", "**Item 5: name collisions** (two people with the same name, on purpose):", ""]
    lines += [f"- {group}: " + "; ".join(names) for group, names in sorted(groups.items())] or [
        "- none"
    ]
    lines += ["", "**Item 5: shared inboxes:**", ""]
    lines += [f"- {i}" for i in inboxes] or ["- none"]
    lines.append("")
    return "\n".join(lines).encode("utf-8")


@dataclass(frozen=True)
class SheetsReport:
    world_id: str
    out_dir: Path
    files: list[str]
    sampled_spans: int
    gold_spans: int


def write_sheets(world_dir: Path, out_dir: Path | None = None) -> SheetsReport:
    world = _load(world_dir)
    out = out_dir or audit_dir(world_dir)
    filled = [name for name in ANSWER_COLUMNS if _filled(out / name)]
    if filled:
        raise AuditError(
            f"refused: {', '.join(filled)} in {out} already hold answers; move them away first"
        )
    docs_sheet, spans_sheet, in_sample = _ds2_sheets(world)
    files = {
        "cases.csv": _cases_sheet(world),
        "dates.csv": _dates_sheet(world),
        "roman-urdu.csv": _roman_urdu_sheet(world),
        "ds2-docs.csv": docs_sheet,
        "ds2-spans.csv": spans_sheet,
        "README.md": _readme(world, in_sample, len(sample_documents(world))),
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / name).write_bytes(data)
    return SheetsReport(world.world_id, out, sorted(files), in_sample, len(world.gold))


# --- scoring ------------------------------------------------------------------------------------


def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Agreement beyond chance for two raters' Y/N answers (None if undefined)."""
    if not pairs:
        return None
    observed = sum(a == b for a, b in pairs) / len(pairs)
    expected = sum(
        (sum(a == v for a, _ in pairs) / len(pairs)) * (sum(b == v for _, b in pairs) / len(pairs))
        for v in YES_NO
    )
    if expected == 1:
        return 1.0 if observed == 1 else None
    return (observed - expected) / (1 - expected)


def _yn(value: str) -> str | None:
    value = value.strip().upper()[:1]
    return value if value in YES_NO else None


@dataclass(frozen=True)
class ScoreReport:
    world_id: str
    complete: bool
    text: str


def score_sheets(world_dir: Path, out_dir: Path | None = None) -> ScoreReport:
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    out = out_dir or audit_dir(world_dir)
    missing = [name for name in ANSWER_COLUMNS if not (out / name).exists()]
    if missing:
        raise AuditError(f"no sheets in {out} ({', '.join(missing)}): run `audit-sheets` first")
    sheets = {name: _read_csv(out / name) for name in ANSWER_COLUMNS}
    lines = [f"# Audit score — {world_dir.name.upper()}", ""]
    blank: dict[str, int] = {}

    spans = sheets["ds2-spans.csv"]
    pairs = [
        (a, b)
        for row in spans
        if (a := _yn(row["A_correct_Y_N"])) and (b := _yn(row["B_correct_Y_N"]))
    ]
    disagreements = [
        row
        for row in spans
        if (a := _yn(row["A_correct_Y_N"])) and (b := _yn(row["B_correct_Y_N"])) and a != b
    ]
    unresolved = [row for row in disagreements if not _yn(row["final_Y_N"])]
    rejected = [row for row in spans if _yn(row["final_Y_N"]) == "N"]
    blank["ds2-spans.csv"] = sum(
        1 for row in spans if not (_yn(row["A_correct_Y_N"]) and _yn(row["B_correct_Y_N"]))
    )
    kappa = cohen_kappa(pairs)
    agreement = sum(a == b for a, b in pairs) / len(pairs) if pairs else None
    docs = sheets["ds2-docs.csv"]
    missing_final = [row for row in docs if row["missing_final"].strip()]
    blank["ds2-docs.csv"] = sum(
        1
        for row in docs
        if (row["missing_A"].strip() or row["missing_B"].strip())
        and not row["missing_final"].strip()
    )
    lines += [
        "## DS2 double annotation (item 7)",
        "",
        f"- Spans annotated by both: {len(pairs)} of {len(spans)}",
        f"- Agreement: {agreement:.1%}" if agreement is not None else "- Agreement: no pairs yet",
        f"- Cohen's kappa: {kappa:.2f}" if kappa is not None else "- Cohen's kappa: undefined",
        f"- Disagreements: {len(disagreements)}; without a final answer: {len(unresolved)}",
        f"- Gold spans rejected in the final column: {len(rejected)}",
        f"- Documents where the final column lists missing gold: {len(missing_final)}",
        "",
    ]
    lines += [f"  - rejected `{r['span_id']}` {r['quote']!r}: {r['final_note']}" for r in rejected]
    lines += [f"  - missing in {r['document']}: {r['missing_final']}" for r in missing_final]

    cases = sheets["cases.csv"]
    cols = ANSWER_COLUMNS["cases.csv"][:3]
    blank["cases.csv"] = sum(1 for row in cases if not all(_yn(row[c]) for c in cols))
    flagged_cases = [row for row in cases if any(_yn(row[c]) == "N" for c in cols)]
    lines += [
        "",
        "## Cases (items 2 and 3)",
        "",
        f"- Cases with an N: {len(flagged_cases)} of {len(cases)}",
    ]
    lines += [f"  - `{r['case_id']}`: {r['comment']}" for r in flagged_cases]

    for name, column, title in (
        ("dates.csv", "reads_correctly_Y_N", "Dates (item 1)"),
        ("roman-urdu.csv", "natural_Y_N", "Roman Urdu (item 4)"),
    ):
        rows = sheets[name]
        blank[name] = sum(1 for row in rows if not _yn(row[column]))
        flagged = [row for row in rows if _yn(row[column]) == "N"]
        note = "comment" if name == "dates.csv" else "suggested_wording"
        lines += ["", f"## {title}", "", f"- Rows with an N: {len(flagged)} of {len(rows)}"]
        lines += [f"  - {r['source']}: {r[note]}" for r in flagged]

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
    summary = out / "summary.md"
    if summary.exists():  # a person's sign-off below the generated part survives a re-score
        previous = summary.read_text(encoding="utf-8")
        if SIGN_OFF in previous:
            text += "\n" + previous[previous.index(SIGN_OFF) :]
    summary.write_text(text, encoding="utf-8", newline="\n")
    return ScoreReport(world_dir.name, complete, text)
