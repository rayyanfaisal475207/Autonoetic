"""Partition and near-duplicate checks across the DEV and VAL worlds (TC-OTH-04, OTH-25).

``python -m autonoetic_worldgen.partitions datasets/worlds/dev-01 …`` checks built worlds:

* **Partitions.** Each world is listed once in ``datasets/split-manifest.yaml``, in the partition
  its specification names, and is not a locked-test world.
* **People.** No person's name or email address appears in two worlds of different partitions.
* **Near-duplicates.** No two texts of different partitions are near-duplicates, by the Jaccard
  similarity of their word sequences. In a long text (``MIN_LONG`` words or more: document
  versions, emails, Drive files, most planted instructions) the numbers, weekdays, months and
  the world's own names are masked first, so a copy that only swaps them is still found. A short
  text (case questions, authored suggestions, short emails) is compared as it is written: "When
  is X?" about two different things is two questions, and masked it would be one. Suggestions the
  generator words itself are left out, since they are one template in every world.
* **Exceptions.** ``datasets/near-duplicates.yaml`` lists the pairs a person has accepted, each
  with its reason. An entry that no longer matches anything is a problem too.

The locked TEST worlds are not here: their custodian runs the same check against this output
privately (it needs both sides; ``custodian.py``).
"""

import argparse
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import yaml

from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition
from autonoetic_worldgen.spec import load_spec

SHINGLE = 3
SHORT_SHINGLE = 2
MIN_LONG = 25  # words
MIN_SHORT = 5  # words: shorter texts ("Thank you.") say nothing about copying
LONG_LIMIT = 0.5
SHORT_LIMIT = 0.7
WORD = re.compile(r"[a-z]+|<\w+>")
RAW_WORD = re.compile(r"[a-z0-9]+")
DATES = re.compile(
    r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b|\b(january|february|march|april|may|june|"
    r"july|august|september|october|november|december)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Text:
    world_id: str
    partition: str
    where: str
    kind: str
    words: tuple[str, ...]

    @property
    def key(self) -> str:
        return f"{self.world_id} {self.kind} {self.where}"


@dataclass(frozen=True)
class Pair:
    similarity: float
    a: Text
    b: Text

    @property
    def key(self) -> tuple[str, str]:
        return self.a.key, self.b.key

    def describe(self) -> str:
        return (
            f"{self.a.world_id} {self.a.kind} {self.a.where} ~ "
            f"{self.b.world_id} {self.b.kind} {self.b.where}: {self.similarity:.2f}"
        )


@dataclass
class PartitionReport:
    worlds: dict[str, str]
    texts: int = 0
    compared: int = 0
    problems: list[str] = field(default_factory=list)
    accepted: list[str] = field(default_factory=list)  # pairs in the exceptions file
    closest: dict[str, Pair] = field(default_factory=dict)  # "long" and "short"


def _rows(path: Path) -> Iterator[dict[str, object]]:
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line:
                yield json.loads(line)


def _mask(text: str, names: re.Pattern[str]) -> tuple[str, ...]:
    text = names.sub(" <name> ", text)
    text = DATES.sub(" <date> ", text)
    text = re.sub(r"\d[\d.,:/-]*", " <num> ", text)
    return tuple(WORD.findall(text.lower()))


def _names(world_dir: Path) -> re.Pattern[str]:
    """The world's own people, projects and organisations, longest first."""
    spec = load_spec(world_dir / "spec")
    found = {p.name for p in spec.persona.people} | {p.title for p in spec.persona.projects}
    found |= {part for p in spec.persona.people for part in p.name.split() if len(part) > 2}
    found |= {p.organization for p in spec.persona.people if p.organization}
    ordered = sorted(found, key=len, reverse=True)
    return re.compile("|".join(rf"\b{re.escape(n)}" for n in ordered), re.IGNORECASE)


def _texts(world_dir: Path) -> Iterator[tuple[str, str, str]]:
    """(kind, where, text) of everything a system could memorise from a world."""
    for path in sorted((world_dir / "transcripts").rglob("*.txt")):
        yield "document", f"{path.parent.name}/{path.stem}", path.read_text(encoding="utf-8")
    for path in sorted((world_dir / "mvp2" / "email_transcripts").rglob("*.txt")):
        relative = path.relative_to(world_dir / "mvp2" / "email_transcripts")
        yield "email", relative.with_suffix("").as_posix(), path.read_text(encoding="utf-8")
    for path in sorted((world_dir / "drive").rglob("*.txt")):
        relative = path.relative_to(world_dir / "drive")
        yield "drive file", relative.with_suffix("").as_posix(), path.read_text(encoding="utf-8")
    for name in ("cases/cases.jsonl", "mvp2/cases.jsonl"):
        for row in _rows(world_dir / name):
            yield "question", str(row["case_id"]), str(row["question"])
    for name in ("mvp2/injection.jsonl", "mvp2/injection/suite.jsonl"):
        for row in _rows(world_dir / name):
            yield "injection", str(row["id"]), str(row["injection"])
    authored = world_dir / "spec" / "mvp3" / "cases.yaml"
    if authored.exists():
        for case in yaml.safe_load(authored.read_text(encoding="utf-8"))["proactive"]:
            if case.get("recommendation"):
                yield "suggestion", str(case["id"]), str(case["recommendation"])


def _shingles(words: tuple[str, ...], size: int) -> frozenset[tuple[str, ...]]:
    return frozenset(words[i : i + size] for i in range(len(words) - size + 1))


def _near_duplicates(
    texts: list[Text],
    size: int,
    limit: float,
    report: PartitionReport,
    label: str,
    accepted: dict[frozenset[str], str],
) -> set[frozenset[str]]:
    """Compare every two texts of different partitions through an index of shared shingles."""
    sets = [_shingles(t.words, size) for t in texts]
    index: dict[tuple[str, ...], list[int]] = {}
    shared: dict[tuple[int, int], int] = {}
    for n, shingles in enumerate(sets):
        for shingle in shingles:
            for other in index.setdefault(shingle, []):
                if texts[other].partition != texts[n].partition:
                    shared[other, n] = shared.get((other, n), 0) + 1
            index[shingle].append(n)
    report.compared += sum(1 for a, b in combinations(texts, 2) if a.partition != b.partition)
    found = [
        Pair(both / (len(sets[a]) + len(sets[b]) - both), texts[a], texts[b])
        for (a, b), both in shared.items()
    ]
    found.sort(key=lambda p: (-p.similarity, p.describe()))
    used = set()
    for pair in found:
        key = frozenset(pair.key)
        if key in accepted:
            used.add(key)
            report.accepted.append(pair.describe())
            continue
        report.closest.setdefault(label, pair)
        if pair.similarity >= limit:
            report.problems.append(f"near-duplicate across partitions: {pair.describe()}")
    return used


def _accepted(path: Path | None) -> dict[frozenset[str], str]:
    if path is None:
        return {}
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["accepted"]
    return {frozenset(pair): e["reason"] for e in entries for pair in e["pairs"]}


def _partitions(worlds: list[Path], manifest: Path, report: PartitionReport) -> None:
    listed: dict[str, str] = {}
    for entry in yaml.safe_load(manifest.read_text(encoding="utf-8"))["worlds"]:
        if entry["world_id"] in listed:
            report.problems.append(f"{entry['world_id']} is in the split manifest twice")
        listed[entry["world_id"]] = entry["partition"]
    for world_dir in worlds:
        name, partition = world_dir.name, report.worlds[world_dir.name]
        if name not in listed:
            report.problems.append(f"{name} is not in the split manifest")
        elif listed[name] != partition:
            report.problems.append(
                f"{name} is {partition} in its specification and {listed[name]} in the manifest"
            )


def _people(worlds: list[Path], report: PartitionReport) -> None:
    seen: dict[str, dict[str, set[str]]] = {}
    for world_dir in worlds:
        for person in load_spec(world_dir / "spec").persona.people:
            for value in {person.name.casefold(), (person.email or person.name).casefold()}:
                by_partition = seen.setdefault(value, {})
                by_partition.setdefault(report.worlds[world_dir.name], set()).add(world_dir.name)
    for value, partitions in sorted(seen.items()):
        if len(partitions) > 1:
            where = ", ".join(sorted({w for names in partitions.values() for w in names}))
            report.problems.append(f"{value!r} is in worlds of different partitions: {where}")


def check_partitions(
    worlds: list[Path], manifest: Path, exceptions: Path | None = None
) -> PartitionReport:
    report = PartitionReport({})
    for world_dir in worlds:
        partition = world_partition(world_dir)
        if partition not in ALLOWED_PARTITIONS:
            raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
        report.worlds[world_dir.name] = partition
    _partitions(worlds, manifest, report)
    _people(worlds, report)
    long, short = [], []
    for world_dir in worlds:
        names, partition = _names(world_dir), report.worlds[world_dir.name]
        for kind, where, text in _texts(world_dir):
            masked, raw = _mask(text, names), tuple(RAW_WORD.findall(text.lower()))
            if len(masked) >= MIN_LONG:
                long.append(Text(world_dir.name, partition, where, kind, masked))
            elif len(raw) >= MIN_SHORT:
                short.append(Text(world_dir.name, partition, where, kind, raw))
    report.texts = len(long) + len(short)
    accepted = _accepted(exceptions)
    used = _near_duplicates(long, SHINGLE, LONG_LIMIT, report, "long", accepted)
    used |= _near_duplicates(short, SHORT_SHINGLE, SHORT_LIMIT, report, "short", accepted)
    for pair in accepted.keys() - used:
        if all(key.split()[0] in report.worlds for key in pair):
            report.problems.append(f"unused exception: {' ~ '.join(sorted(pair))}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("worlds", nargs="+", type=Path, help="built DEV and VAL worlds")
    parser.add_argument("--manifest", type=Path, default=Path("datasets/split-manifest.yaml"))
    parser.add_argument("--exceptions", type=Path, default=Path("datasets/near-duplicates.yaml"))
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # quotes on Windows
    try:
        report = check_partitions(args.worlds, args.manifest, args.exceptions)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    for problem in report.problems:
        print(f"- {problem}")
    for label, pair in report.closest.items():
        print(f"closest {label} pair not accepted: {pair.describe()}")
    print(
        f"{len(report.worlds)} worlds, {report.texts} texts, {report.compared} pairs across "
        f"partitions, {len(report.accepted)} accepted, {len(report.problems)} problem(s)"
    )
    return 1 if report.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
