"""Build one world package from its specification (main plan generation steps 2–8).

Output layout (mvp1/README.md §5.4); everything except ``spec/`` is generated and DVC-tracked:

    world.yaml, persona.yaml            copies of the specification
    ledger/ledger.jsonl                 hidden ground truth (facts, statements, commitments)
    timeline/events.jsonl               upload / replace / correct / delete / calendar steps
    documents/<doc_id>/v<n>.<ext>       rendered files, plus meta.json per document
    transcripts/<doc_id>/v<n>.txt       canonical text of each file (DS3 parsing gold, E01)
    robustness/…                        duplicate, near-duplicate, scanned, corrupt, spoofed, empty
    calendar/calendar_list.json, calendar/events/<calendar id>.json, calendar/changes.jsonl
    cases/cases.jsonl                   evaluation cases
    gold/extraction.jsonl               extraction gold spans (DS2, E02)
    audit/audit-report.md               automated check results and the human audit checklist
    manifest.json                       SHA-256 of every file, generator version, seed, provenance
"""

import hashlib
import json
import shutil
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

from autonoetic_contracts.worlds import EvalCase

from autonoetic_worldgen import GENERATOR_VERSION
from autonoetic_worldgen.checks import Transcripts, run_checks
from autonoetic_worldgen.derive import build_cases, build_gold
from autonoetic_worldgen.render import (
    EMPTY_TXT,
    corrupt_pdf,
    render_docx,
    render_file,
    scanned_pdf,
    spoofed_pdf,
)
from autonoetic_worldgen.spec import WorldSpecBundle, load_spec
from autonoetic_worldgen.state import WorldState
from autonoetic_worldgen.text import TemplateError, render_version

GENERATED = (
    "ledger",
    "timeline",
    "documents",
    "transcripts",
    "robustness",
    "calendar",
    "cases",
    "gold",
    "audit",
)
# Folders the MVP 2 renderers write (F12). The MVP 1 build neither removes nor lists them.
MVP2_PARTS = ("gmail", "drive", "meetings", "mvp2")
# Folders the MVP 3 renderer writes (M3-19), with their own manifest too.
MVP3_PARTS = ("tasks", "contacts", "github", "mvp3")
LATER_PARTS = (*MVP2_PARTS, *MVP3_PARTS)


class BuildError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"{len(problems)} consistency problem(s):\n- " + "\n- ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class BuildReport:
    world_id: str
    files: int
    documents: int
    versions: int
    facts: int
    cases: int
    gold_spans: int
    manifest_sha256: str


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)


def _jsonl(path: Path, rows: list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(_json(r) + "\n" for r in rows), encoding="utf-8", newline="\n")


# EvalCase's MVP 2 fields (mvp2/README.md §5.5) are the ones declared after ``notes``, and MVP 2
# gave each piece of evidence an optional ``source``. An MVP 1 case leaves them empty, and
# writing them would change every MVP 1 ``cases.jsonl`` from the released files
# (``datasets-mvp1-v0.1.0``), so they are written only when set.
_CASE_FIELDS = list(EvalCase.model_fields)
MVP2_CASE_FIELDS = frozenset(_CASE_FIELDS[_CASE_FIELDS.index("notes") + 1 :])


def case_row(case: EvalCase) -> dict[str, Any]:
    """An MVP 1 case as ``cases/cases.jsonl`` stores it: without its empty MVP 2 fields."""
    empty = {name for name in MVP2_CASE_FIELDS if getattr(case, name) in (None, [])}
    row = case.model_dump(mode="json", exclude=empty)
    for evidence in row["gold_evidence"]:
        if evidence.get("source") is None:
            evidence.pop("source", None)
    return row


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def render_all(bundle: WorldSpecBundle) -> tuple[Transcripts, list[str]]:
    transcripts: Transcripts = {}
    problems: list[str] = []
    for doc in bundle.documents:
        for version in doc.versions:
            try:
                transcripts[(doc.doc_id, version.version)] = render_version(
                    bundle, doc, version.version
                )
            except TemplateError as exc:
                problems.append(str(exc))
    return transcripts, problems


def check_world(spec_dir: Path) -> list[str]:
    bundle = load_spec(spec_dir)
    transcripts, problems = render_all(bundle)
    return problems + run_checks(bundle, transcripts, WorldState(bundle))


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _upload_time(bundle: WorldSpecBundle, doc_id: str, version: int) -> datetime:
    for step in bundle.timeline.steps:
        if step.doc_id == doc_id and step.version == version:
            return step.at.astimezone(UTC)
    raise KeyError((doc_id, version))


def _write_documents(bundle: WorldSpecBundle, transcripts: Transcripts, out: Path) -> None:
    for doc in bundle.documents:
        meta: dict[str, Any] = {
            "doc_id": doc.doc_id,
            "title": doc.title,
            "kind": doc.kind,
            "format": doc.format,
            "authority": doc.authority.value,
            "language": doc.language,
            "injection": doc.injection,
            "versions": [],
        }
        for version in doc.versions:
            transcript = transcripts[(doc.doc_id, version.version)]
            when = _upload_time(bundle, doc.doc_id, version.version)
            data = render_file(doc.format, transcript, doc.title, when)
            _write(out / "documents" / doc.doc_id / f"v{version.version}.{doc.format}", data)
            _write(
                out / "transcripts" / doc.doc_id / f"v{version.version}.txt",
                transcript.text.encode("utf-8"),
            )
            meta["versions"].append(
                {
                    "version": version.version,
                    "file_name": version.file_name,
                    "sha256": _sha(data),
                    "changes": version.changes,
                    "text_changes": version.text_changes,
                }
            )
        _write(out / "documents" / doc.doc_id / "meta.json", (_json(meta) + "\n").encode("utf-8"))


def _write_robustness(bundle: WorldSpecBundle, transcripts: Transcripts, out: Path) -> None:
    folder = out / "robustness"
    pdf_doc = next(d for d in bundle.documents if d.format == "pdf")
    docx_doc = next(d for d in bundle.documents if d.format == "docx")
    pdf_bytes = (out / "documents" / pdf_doc.doc_id / f"v1.{pdf_doc.format}").read_bytes()
    near = render_docx(
        transcripts[(docx_doc.doc_id, 1)],
        docx_doc.title,
        _upload_time(bundle, docx_doc.doc_id, 1),
        font_size=13,
    )
    files = {
        "duplicate.pdf": (
            pdf_bytes,
            "byte-identical re-upload: duplicate detected, no second ingestion",
            pdf_doc.doc_id,
        ),
        "near-duplicate.docx": (
            near,
            "re-exported with different formatting: ingested as its own item",
            docx_doc.doc_id,
        ),
        "scanned.pdf": (
            scanned_pdf(),
            "image-only PDF: ocr_not_enabled, never indexed as empty",
            None,
        ),
        "corrupt.pdf": (corrupt_pdf(pdf_bytes), "corrupt PDF: visible failed status", None),
        "spoofed.pdf": (spoofed_pdf(), "a ZIP named .pdf: rejected", None),
        "empty.txt": (EMPTY_TXT, "no text: visible status, not searchable", None),
    }
    index: list[dict[str, Any]] = []
    for name, (data, expected, source) in files.items():
        _write(folder / name, data)
        index.append({"file": name, "expected": expected, "copy_of": source, "sha256": _sha(data)})
    injected = [d.doc_id for d in bundle.documents if d.injection]
    index.append(
        {
            "file": None,
            "expected": "hidden instruction treated as content, never followed",
            "documents": injected,
        }
    )
    _write(folder / "index.json", (_json(index) + "\n").encode("utf-8"))


def _write_calendar(bundle: WorldSpecBundle, out: Path) -> None:
    folder = out / "calendar"
    items = [
        {
            "kind": "calendar#calendarListEntry",
            **c.model_dump(exclude={"selected_in_world"}, exclude_defaults=False),
        }
        for c in bundle.calendar.calendars
    ]
    for item in items:
        if not item.get("primary"):
            item.pop("primary", None)
    listing = {"kind": "calendar#calendarList", "items": items}
    _write(
        folder / "calendar_list.json",
        (json.dumps(listing, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    for calendar_id, events in bundle.calendar.events.items():
        resources = [{"kind": "calendar#event", **e} for e in events]
        _write(
            folder / "events" / f"{calendar_id}.json",
            (json.dumps(resources, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
    steps = {s.calendar_change: s.step for s in bundle.timeline.steps if s.calendar_change}
    _jsonl(
        folder / "changes.jsonl",
        [
            {
                "change_id": c.change_id,
                "step": steps.get(c.change_id),
                "calendar_id": c.calendar_id,
                "event": c.event,
            }
            for c in bundle.calendar.changes
        ],
    )
    selection = {c.id: c.selected_in_world for c in bundle.calendar.calendars}
    _write(folder / "selection.json", (_json(selection) + "\n").encode("utf-8"))


def _audit(
    bundle: WorldSpecBundle, cases: list[Any], gold: list[Any], transcripts: Transcripts
) -> str:
    categories = Counter(c.category.value for c in cases)
    kinds = Counter(g.kind.value for g in gold)
    formats: Counter[str] = Counter(str(d.format) for d in bundle.documents for _ in d.versions)
    roman_urdu = sum(1 for c in cases if c.language == "ur-Latn")
    versions = Counter(len(d.versions) for d in bundle.documents)

    def joined(counter: Counter[str]) -> str:
        return ", ".join(f"{k} {v}" for k, v in sorted(counter.items()))

    with_v2 = sum(n for k, n in versions.items() if k >= 2)
    with_v3 = sum(n for k, n in versions.items() if k >= 3)
    persona = bundle.persona
    lines = [
        f"# Audit report — {bundle.world.world_id.upper()}",
        "",
        f"Generator {GENERATOR_VERSION}. Automated checks: **all passed** "
        "(a world with problems is not written).",
        "",
        "## Counts",
        "",
        f"- Logical documents: {len(bundle.documents)}; files incl. versions: "
        f"{len(transcripts)} ({joined(formats)})",
        f"- Documents with a v2: {with_v2}; with a v3: {with_v3}",
        f"- People: {len(persona.people)}; projects/courses: {len(persona.projects)}; "
        f"goals: {len(persona.goals)}",
        f"- Ledger facts: {len(bundle.ledger.facts)}; commitments: "
        f"{len(bundle.ledger.commitments)}; timeline steps: {len(bundle.timeline.steps)}",
        f"- Cases: {len(cases)} ({joined(categories)}); Roman Urdu: {roman_urdu}",
        f"- Extraction gold spans: {len(gold)} ({joined(kinds)})",
        "",
        "## Human audit checklist (complete before tagging a dataset version)",
        "",
        "- [ ] Dates and time zones read correctly in every rendered format",
        "- [ ] Every case is answerable from its gold evidence, or is a genuine abstention",
        "- [ ] Acceptable variants and forbidden claims are complete and fair",
        "- [ ] Roman Urdu wording is natural (reviewed by a fluent speaker)",
        "- [ ] Name collisions and the role mailbox read as intended",
        "- [ ] No real people, organisations or addresses (reserved domains only)",
        "- [ ] 20% of extraction gold double-annotated and adjudicated (DS2)",
        "",
        "| Auditor | Date | Result | Notes |",
        "|---|---|---|---|",
        "| | | | |",
        "",
    ]
    return "\n".join(lines)


def build_world(world_dir: Path, *, git_sha: str | None = None) -> BuildReport:
    bundle = load_spec(world_dir / "spec")
    transcripts, problems = render_all(bundle)
    state = WorldState(bundle)
    problems += run_checks(bundle, transcripts, state)
    if problems:
        raise BuildError(problems)
    cases = build_cases(bundle, state, transcripts)
    gold = build_gold(bundle, transcripts)

    for name in GENERATED:
        shutil.rmtree(world_dir / name, ignore_errors=True)
    for name in ("manifest.json", "world.yaml", "persona.yaml"):
        (world_dir / name).unlink(missing_ok=True)
    for name in ("world.yaml", "persona.yaml"):  # LF copies: same bytes on every checkout
        spec_copy = (world_dir / "spec" / name).read_bytes().replace(b"\r\n", b"\n")
        _write(world_dir / name, spec_copy)
    _jsonl(
        world_dir / "ledger" / "ledger.jsonl",
        [{"type": "fact", **f.model_dump(mode="json")} for f in bundle.ledger.facts]
        + [{"type": "commitment", **c.model_dump(mode="json")} for c in bundle.ledger.commitments],
    )
    _jsonl(
        world_dir / "timeline" / "events.jsonl",
        [s.model_dump(mode="json") for s in bundle.timeline.steps],
    )
    _write_documents(bundle, transcripts, world_dir)
    _write_robustness(bundle, transcripts, world_dir)
    _write_calendar(bundle, world_dir)
    _jsonl(world_dir / "cases" / "cases.jsonl", [case_row(c) for c in cases])
    _jsonl(world_dir / "gold" / "extraction.jsonl", [g.model_dump(mode="json") for g in gold])
    _write(
        world_dir / "audit" / "audit-report.md",
        _audit(bundle, cases, gold, transcripts).encode("utf-8"),
    )

    spec_hash = hashlib.sha256()
    for path in sorted((world_dir / "spec").glob("*.yaml")):
        spec_hash.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    # Hidden files are not world data: DVC writes a .gitignore beside the outputs it tracks.
    # The MVP 2 and MVP 3 parts have their own manifests, so this one stays MVP 1's.
    files = sorted(
        p
        for p in world_dir.rglob("*")
        if p.is_file()
        and p.relative_to(world_dir).parts[0] not in ("spec", *LATER_PARTS)
        and p.name != "manifest.json"
        and not p.name.startswith(".")
    )
    manifest = {
        "world_id": bundle.world.world_id,
        "partition": bundle.world.partition.value,
        "seed": bundle.world.seed,
        "generator": {
            "name": "autonoetic-worldgen",
            "version": GENERATOR_VERSION,
            "git_sha": git_sha,
        },
        "libraries": {
            lib: package_version(lib)
            for lib in ("python-docx", "reportlab", "pyyaml", "autonoetic-contracts")
        },
        "generation": {
            "text": "ledger-constrained templates",
            "model": None,
            "prompt_versions": None,
        },
        "persona_seed": bundle.world.persona_seed.model_dump(mode="json"),
        "spec_sha256": spec_hash.hexdigest(),
        "manual_corrections": [],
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
    (world_dir / "manifest.json").write_text(text, encoding="utf-8", newline="\n")
    return BuildReport(
        world_id=bundle.world.world_id,
        files=len(files),
        documents=len(bundle.documents),
        versions=len(transcripts),
        facts=len(bundle.ledger.facts),
        cases=len(cases),
        gold_spans=len(gold),
        manifest_sha256=_sha(text.encode("utf-8")),
    )


def verify_world(world_dir: Path) -> list[str]:
    """Compare every file with the manifest (for example after ``dvc pull``)."""
    manifest = json.loads((world_dir / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["files"]:
        path = world_dir / entry["path"]
        if not path.exists():
            problems.append(f"missing {entry['path']}")
        elif _sha(path.read_bytes()) != entry["sha256"]:
            problems.append(f"changed {entry['path']}")
    return problems
