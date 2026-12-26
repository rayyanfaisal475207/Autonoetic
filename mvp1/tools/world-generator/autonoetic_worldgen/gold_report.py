"""The §5.6 gold-set sizes across the DEV and VAL worlds (DS5/DS6; mvp2/README.md §5.6).

Each world's ``build-google`` checks its own share of every gold set. The §5.6 sizes are totals
across the DEV and VAL worlds, so this report reads the built worlds together:

    python -m autonoetic_worldgen.gold_report datasets/worlds/dev-01 datasets/worlds/dev-02 \\
        datasets/worlds/val-01 datasets/worlds/dev-03 datasets/worlds/val-02 \\
        datasets/worlds/val-03 datasets/worlds/val-04 \\
        --out datasets/audit/gold-sizes.md

It writes one table (each gold set per world, the total, the §5.6 target and whether it is met),
each set's breakdown, and the size of the samples two people annotate. It is model-free and
deterministic, refuses the locked test partition and any world whose MVP 2 files don't match
``mvp2/manifest.json``, and exits 1 when a size is short. The DVC stage ``gold-sizes`` runs it
after the worlds are built; git keeps the report.
"""

import argparse
import hashlib
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from autonoetic_worldgen.audit import AuditError
from autonoetic_worldgen.audit_mvp2 import SAMPLE_SHARE, _ds2_email, _load, _Mvp2World, _sample
from autonoetic_worldgen.email_gold import (
    COUNTED_KINDS,
    EMAIL_SPAN_TARGETS,
    NEW_WORLDS,
    email_target,
)
from autonoetic_worldgen.gold_sets import (
    CONFLICTS_MIN,
    FORGETTING,
    IDENTITY_PAIRS,
    LONGITUDINAL,
    RELATIONS_MIN,
    RERANK_PAIRS,
)
from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.meetings import MEETINGS_MIN

REPORT = "gold-sizes.md"


@dataclass(frozen=True)
class SizeRow:
    """One gold set: its count per world against the §5.6 targets."""

    gold_set: str
    unit: str
    counts: dict[str, int]
    target: int  # total across the worlds (§5.6)
    per_world: dict[str, int]  # each world's own minimum
    breakdown: str = ""

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def short(self) -> list[str]:
        problems = []
        if self.total < self.target:
            problems.append(f"{self.gold_set}: {self.total} {self.unit}, expected {self.target}")
        for world, minimum in self.per_world.items():
            if self.counts.get(world, 0) < minimum:
                problems.append(
                    f"{self.gold_set}: {world} has {self.counts.get(world, 0)} {self.unit}, "
                    f"expected {minimum}"
                )
        return problems


@dataclass(frozen=True)
class SampleRow:
    """A gold set's double-annotation sample: rows two people annotate, per world."""

    gold_set: str
    sampled: dict[str, int]
    of: dict[str, int]
    rule: str


@dataclass
class GoldReport:
    worlds: list[_Mvp2World]
    sizes: list[SizeRow] = field(default_factory=list)
    samples: list[SampleRow] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        return [p for row in self.sizes for p in row.short()]


def _counter(values: Any) -> str:
    counts = Counter(str(v) for v in values)
    return ", ".join(f"{k} {n}" for k, n in sorted(counts.items()))


def _per_world(worlds: list[_Mvp2World], minimum: int) -> dict[str, int]:
    return {w.world_id: minimum for w in worlds}


# --- the gold sets ------------------------------------------------------------------------------


def identity(worlds: list[_Mvp2World]) -> tuple[SizeRow, SampleRow]:
    rows = {w.world_id: w.rows("mvp2/gold/identity.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    size = SizeRow(
        "DS5a identity_gold",
        "mention pairs",
        {k: len(v) for k, v in rows.items()},
        IDENTITY_PAIRS * len(worlds),
        _per_world(worlds, IDENTITY_PAIRS),
        f"reasons: {_counter(r['reason'] for r in every)}; "
        f"same person {sum(r['same'] for r in every)}, "
        f"different {sum(not r['same'] for r in every)}; "
        f"bands: {_counter(r['band'] for r in every)}",
    )
    sample = SampleRow(
        "DS5a identity_gold",
        {w.world_id: len(_sample(w, rows[w.world_id], "pair_id", "reason")) for w in worlds},
        {k: len(v) for k, v in rows.items()},
        "`mvp2-identity.csv`: annotators A and B, then the agreed final column; Cohen's kappa",
    )
    return size, sample


def relations(worlds: list[_Mvp2World]) -> tuple[SizeRow, SampleRow]:
    rows = {w.world_id: w.rows("mvp2/gold/relations.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    size = SizeRow(
        "DS5b relation gold",
        "relations",
        {k: len(v) for k, v in rows.items()},
        RELATIONS_MIN * len(worlds),
        _per_world(worlds, RELATIONS_MIN),
        f"status: {_counter(r['status'] for r in every)}; "
        f"predicates: {_counter(r['predicate'] for r in every)}",
    )
    sample = SampleRow(
        "DS5b relation gold",
        {w.world_id: len(_sample(w, rows[w.world_id], "relation_id", "predicate")) for w in worlds},
        {k: len(v) for k, v in rows.items()},
        "`mvp2-relations.csv`: annotators A and B, then the agreed final column; Cohen's kappa",
    )
    return size, sample


def meetings(worlds: list[_Mvp2World]) -> tuple[SizeRow, SampleRow]:
    rows = {w.world_id: w.rows("meetings/scenarios.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    base = {k: [r for r in v if r["variant"] == "base"] for k, v in rows.items()}
    variants = [r for r in every if r["variant"] != "base"]
    size = SizeRow(
        "DS6a meeting gold",
        "scenarios",
        {k: len(v) for k, v in base.items()},
        MEETINGS_MIN * len(worlds),
        _per_world(worlds, MEETINGS_MIN),
        f"complexity: {_counter(r['complexity'] for r in every if r['variant'] == 'base')}; "
        f"{len(variants)} counterfactual variants ({_counter(r['variant'] for r in variants)}); "
        f"{len(every)} scenario rows with their variants",
    )
    high = {k: [r for r in v if r["complexity"] == "high"] for k, v in rows.items()}
    sample = SampleRow(
        "DS6a meeting gold (high complexity)",
        {k: len(v) for k, v in high.items()},
        {k: len(v) for k, v in rows.items()},
        "`mvp2-meetings.csv`: reviewers A and B for every high-complexity row (base and "
        "variants), then the agreed final column; one reviewer for the others",
    )
    return size, sample


def conflicts(worlds: list[_Mvp2World]) -> tuple[SizeRow, None]:
    rows = {w.world_id: w.rows("mvp2/gold/conflicts.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    return (
        SizeRow(
            "DS6b conflict set",
            "planted conflicts",
            {k: len(v) for k, v in rows.items()},
            CONFLICTS_MIN * len(worlds),
            _per_world(worlds, CONFLICTS_MIN),
            f"reason codes: {_counter(r['reason_code'] for r in every)}; "
            f"expected: {_counter(r['expected_behaviour'] for r in every)}",
        ),
        None,
    )


def forgetting(worlds: list[_Mvp2World]) -> tuple[SizeRow, None]:
    rows = {w.world_id: w.rows("mvp2/gold/forgetting.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    return (
        SizeRow(
            "DS6c forgetting set",
            "cases",
            {k: len(v) for k, v in rows.items()},
            FORGETTING * len(worlds),
            _per_world(worlds, FORGETTING),
            f"kinds: {_counter(r['kind'] for r in every)}; "
            f"expected: {_counter(r['expected_behaviour'] for r in every)}",
        ),
        None,
    )


def longitudinal(worlds: list[_Mvp2World]) -> tuple[SizeRow, None]:
    rows = {w.world_id: w.rows("mvp2/gold/longitudinal.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    learned = (
        s.partition(":")[0] if ":" in s else "document"
        for r in every
        for s in r["learned_from"][:1]
    )
    gaps = (r["asked_session"] - r["learned_session"] for r in every)
    return (
        SizeRow(
            "DS6d longitudinal set",
            "cases",
            {k: len(v) for k, v in rows.items()},
            LONGITUDINAL * len(worlds),
            _per_world(worlds, LONGITUDINAL),
            f"learned from: {_counter(learned)}; sessions between learning and asking: "
            f"{_counter(gaps)}",
        ),
        None,
    )


def rerank(worlds: list[_Mvp2World]) -> tuple[SizeRow, None]:
    rows = {w.world_id: w.rows("mvp2/gold/rerank.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    items = [i for r in every for side in ("first", "second") for i in r[side]["items"]]
    return (
        SizeRow(
            "DS6e reranking pairs",
            "repeated-query pairs",
            {k: len(v) for k, v in rows.items()},
            RERANK_PAIRS * len(worlds),
            _per_world(worlds, RERANK_PAIRS),
            f"{len(items)} graded items, relevance: {_counter(i['relevance'] for i in items)}",
        ),
        None,
    )


COUNTED = {str(k) for k in COUNTED_KINDS}


def email_spans(worlds: list[_Mvp2World]) -> tuple[SizeRow, SampleRow]:
    rows = {w.world_id: w.rows("mvp2/extraction.jsonl") for w in worlds}
    every = [r for found in rows.values() for r in found]
    targets = {w.world_id: email_target(w.world_id) for w in worlds}
    size = SizeRow(
        "DS2 extension (email)",
        "claim, commitment and date spans",
        {k: sum(r["kind"] in COUNTED for r in v) for k, v in rows.items()},
        sum(targets.values()),
        targets,
        f"kinds: {_counter(r['kind'] for r in every)} (entity spans are gold but not counted); "
        f"{len({(r['world_id'], r['doc_id']) for r in every})} fetched messages; targets "
        f"{EMAIL_SPAN_TARGETS['existing']} per existing world, {EMAIL_SPAN_TARGETS['new']} per "
        f"new world ({', '.join(w.upper() for w in NEW_WORLDS)})",
    )
    sample = SampleRow(
        "DS2 extension (email)",
        {w.world_id: _ds2_email(w)[2] for w in worlds},
        {k: len(v) for k, v in rows.items()},
        "`mvp2-ds2-spans.csv` and `mvp2-ds2-messages.csv`: annotators A and B, then the agreed "
        "final columns; Cohen's kappa",
    )
    return size, sample


SECTIONS: tuple[Callable[[list[_Mvp2World]], tuple[SizeRow, SampleRow | None]], ...] = (
    identity,
    relations,
    meetings,
    conflicts,
    forgetting,
    longitudinal,
    rerank,
    email_spans,
)


# --- report -------------------------------------------------------------------------------------


def gold_report(world_dirs: list[Path]) -> GoldReport:
    """Read the built worlds (each verified against its MVP 2 manifest) and size every set."""
    report = GoldReport([_load(d) for d in world_dirs])
    for section in SECTIONS:
        size, sample = section(report.worlds)
        report.sizes.append(size)
        if sample is not None:
            report.samples.append(sample)
    return report


def render(report: GoldReport) -> str:
    ids = [w.world_id for w in report.worlds]
    heads = [i.upper() for i in ids]
    lines = [
        "# Gold-set sizes (mvp2/README.md §5.6)",
        "",
        "Written by `python -m autonoetic_worldgen.gold_report` (DVC stage `gold-sizes`) from the "
        "built worlds; don't edit it by hand. Each world's `build-google` checks its own share; "
        "this report checks the totals.",
        "",
        "| World | `mvp2/manifest.json` SHA-256 | Generator |",
        "|---|---|---|",
    ]
    for world in report.worlds:
        sha = hashlib.sha256((world.world_dir / "mvp2" / "manifest.json").read_bytes())
        generator = world.manifest["generator"]
        lines.append(
            f"| {world.world_id.upper()} | `{sha.hexdigest()[:12]}…` | {generator['version']} "
            f"(MVP 2 renderer {generator['mvp2_renderer']}) |"
        )
    lines += [
        "",
        "## Sizes",
        "",
        "| Gold set | Unit | " + " | ".join(heads) + " | Total | Target | Met |",
        "|---|---|" + "---:|" * len(ids) + "---:|---:|---|",
    ]
    for row in report.sizes:
        minimum = sorted(set(row.per_world.values()))
        per_world = f" (≥ {minimum[0]} per world)" if len(minimum) == 1 else ""
        lines.append(
            f"| {row.gold_set} | {row.unit} | "
            + " | ".join(str(row.counts.get(i, 0)) for i in ids)
            + f" | {row.total} | {row.target}{per_world} | "
            + ("yes" if not row.short() else "**no**")
            + " |"
        )
    lines += ["", "## Breakdown", ""]
    lines += [f"- **{row.gold_set}**: {row.breakdown}" for row in report.sizes if row.breakdown]
    lines += [
        "",
        f"## Double annotation ({SAMPLE_SHARE:.0%} where §5.6 lists it)",
        "",
        "The samples are the rows of each world's audit sheets (`datasets/audit/<world>/`). "
        "People fill them; `audit-score-google` records agreement.",
        "",
        "| Gold set | " + " | ".join(heads) + " | Total | Share | Sheet |",
        "|---|" + "---:|" * len(ids) + "---:|---:|---|",
    ]
    for sample in report.samples:
        sampled, of = sum(sample.sampled.values()), sum(sample.of.values())
        share = f"{sampled / of:.0%}" if of else "–"
        lines.append(
            f"| {sample.gold_set} | "
            + " | ".join(f"{sample.sampled.get(i, 0)} of {sample.of.get(i, 0)}" for i in ids)
            + f" | {sampled} of {of} | {share} | {sample.rule} |"
        )
    problems = report.problems
    lines += [
        "",
        "## Result",
        "",
        "Every §5.6 size is met." if not problems else "**Short:**",
        *[f"- {p}" for p in problems],
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("worlds", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, help="where to write the report (default: print)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        report = gold_report(args.worlds)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    except AuditError as exc:
        print(exc, file=sys.stderr)
        return 1
    text = render(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"{len(report.sizes)} gold sets, {len(report.worlds)} worlds: {args.out}")
    else:
        print(text)
    for problem in report.problems:
        print(f"- {problem}", file=sys.stderr)
    return 1 if report.problems else 0


__all__ = ["REPORT", "GoldReport", "SampleRow", "SizeRow", "gold_report", "main", "render"]


if __name__ == "__main__":
    raise SystemExit(main())
