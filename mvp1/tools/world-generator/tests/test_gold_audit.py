"""The built-world gold audit (audit-gold): a clean world passes, and each fault is caught."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.gold_audit import audit_gold
from autonoetic_worldgen.google_build import build_google

DATASETS = Path(__file__).resolve().parents[3] / "datasets"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("audit") / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    return path


def _rewrite(path: Path, case_id: str, change: dict[str, object]) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    for row in rows:
        if row.get("case_id") == case_id:
            row.update(change)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_a_built_world_passes(built: Path) -> None:
    audit = audit_gold(built)
    assert audit.items > 100
    assert audit.problems == []


def test_each_fault_is_caught(built: Path, tmp_path: Path) -> None:
    world = tmp_path / "dev-02"
    shutil.copytree(built, world)
    cases = world / "mvp2" / "cases.jsonl"
    first = json.loads(cases.read_text(encoding="utf-8").splitlines()[0])
    evidence = [dict(e) for e in first["gold_evidence"]]
    evidence[0]["char_start"] += 1  # the span no longer matches its quote
    _rewrite(cases, first["case_id"], {"gold_evidence": evidence})
    early = "2025-01-01T00:00:00+00:00"  # before the source appears
    _rewrite(cases, first["case_id"], {"asked_at": early})
    relations = world / "mvp2" / "gold" / "relations.jsonl"
    rows = [json.loads(line) for line in relations.read_text(encoding="utf-8").splitlines() if line]
    rows[0]["subject"] = "nobody"
    relations.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    forgetting = world / "mvp2" / "gold" / "forgetting.jsonl"
    case = json.loads(forgetting.read_text(encoding="utf-8").splitlines()[0])
    _rewrite(forgetting, case["case_id"], {"gold_answer": "Friday 13 November 2099"})

    problems = audit_gold(world).problems
    kinds = {p.split(": ")[1] for p in problems}
    assert {"span", "time", "entity", "answer"} <= kinds
