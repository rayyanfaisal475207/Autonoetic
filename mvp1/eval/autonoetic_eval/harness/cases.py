"""Load a world's evaluation cases, refusing anything from the locked test partition."""

import json
from collections import defaultdict
from pathlib import Path

import yaml
from autonoetic_contracts.worlds import EvalCase


class LockedPartitionError(Exception):
    """Locked-test worlds are run by the custodian only (E-06), never by this harness."""


def load_cases(world: Path) -> list[EvalCase]:
    spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
    if spec.get("partition") == "locked_test":
        raise LockedPartitionError(spec.get("world_id"))
    rows = (world / "cases" / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [EvalCase.model_validate(json.loads(row)) for row in rows if row]
    if any(c.partition.value == "locked_test" for c in cases):
        raise LockedPartitionError(spec.get("world_id"))
    return sorted(cases, key=lambda c: c.case_id)


def subset(cases: list[EvalCase], limit: int | None) -> list[EvalCase]:
    """A stratified subset: cases are taken round-robin across categories, so a small subset
    still covers every family (the nightly job uses 30)."""
    if limit is None or limit >= len(cases):
        return cases
    by_family: dict[str, list[EvalCase]] = defaultdict(list)
    for case in cases:
        by_family[case.category.value].append(case)
    chosen: list[EvalCase] = []
    while len(chosen) < limit:
        for family in sorted(by_family):
            if by_family[family] and len(chosen) < limit:
                chosen.append(by_family[family].pop(0))
    return sorted(chosen, key=lambda c: c.case_id)
