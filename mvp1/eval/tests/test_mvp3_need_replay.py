"""E17 and E14's behaviour part on a database replay of DEV-01 (``mvp3.need_replay``): the
world's changes in time order, and Need Detector v1 and behaviour observation run as the product
runs them, scored through the MVP 3 run with ``--database``."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from autonoetic_eval.harness.database import fresh_database
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp3 import invariants, run
from autonoetic_eval.mvp3.need_replay import (
    RANK,
    NeedReplay,
    Readability,
    changes,
    readability,
    replay_needs,
)
from autonoetic_eval.mvp3.world import Mvp3World, at
from autonoetic_eval.scorers import needs


def test_the_replay_applies_every_kind_of_change_in_time_order(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    found = changes(world, Mvp2World.load(dev01_mvp3))
    assert found == sorted(found)
    assert {c.kind for c in found} == set(RANK)
    # One connection per provider, before any later change from it.
    connect = next(c for c in found if c.kind == "connect")
    assert all(c.moment >= connect.moment for c in found if c.kind == "calendar")
    tasks = next(c for c in found if c.kind == "tasks")
    assert all(c.moment >= tasks.moment for c in found if c.kind == "task")
    # Goals before their milestones at the same moment; the documents a case cites first.
    for left, right in zip(found, found[1:], strict=False):
        if left.moment == right.moment:
            assert RANK[left.kind] <= RANK[right.kind]


@pytest.mark.integration
def test_need_detection_on_the_replayed_world_meets_its_target(
    dev01_mvp3: Path, replay_server_url: str
) -> None:
    world = Mvp3World.load(dev01_mvp3)
    with fresh_database(replay_server_url, prefix="mvp3_needs_test") as db:
        out = replay_needs(world, db.app)
    gold = needs.gold(world)
    assert set(out["cases"]) == {r["case_id"] for r in gold}
    result = needs.score(gold, {"cases": out["cases"]})
    assert result["missing_records"] == 0
    assert result["decision_f1"] >= 0.75
    # Every need the pass found names its subject and sources as the world does.
    for case_id, record in out["cases"].items():
        for found in [record["need"], *record["others"]]:
            if found.get("by_absence"):
                continue
            assert not any(str(v).startswith("unknown:") for v in found["subject"].values()), (
                case_id
            )
            assert not any(s.startswith("unknown:") for s in found["sources"]), case_id
    # The observations scheduling used are active ones, each counted once per status.
    used = out["observations"]
    assert used and {o["status"] for o in used} <= {"active", "confirmed"}
    assert len({(o["observation_id"], o["status"]) for o in used}) == len(used)
    # A counterfactual's change never reaches the main timeline: the base case is unchanged.
    for row in world.proactive:
        if row.get("counterfactual_of") and (row.get("change") or {}).get("source_lost"):
            base = out["cases"][row["counterfactual_of"]]["need"]
            assert base["status"] in ("detected", "uncertain"), row["case_id"]


@pytest.mark.integration
def test_the_run_with_a_database_measures_the_need_and_behaviour_stages(
    dev01_mvp3: Path, replay_server_url: str, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    argv = [str(dev01_mvp3), "--out-dir", str(out), "--conditions", "D"]
    assert run.main([*argv, "--database", replay_server_url]) == 0
    entry = json.loads((out / "results.json").read_text(encoding="utf-8"))["worlds"]["dev-01"]
    # Every source a need cites, about the case's subject or another one, was allowed: a moved
    # deadline cites its current version only, never the superseded one.
    cited = entry["product"]["invariants"]["unauthorized_source_use"]
    assert (cited["value"], cited["where"]) == (0, [])
    assert cited["checked"] > 0
    assert entry["checks_failed"] == []
    assert entry["stages"]["need"]["status"] == "measured"
    assert entry["stages"]["behaviour"]["status"] == "measured"
    measures = entry["product"]["measures"]
    assert measures["E17"]["status"] == "measured"
    assert measures["E17"]["scores"]["decision_f1"] >= 0.75
    assert measures["E14"]["status"] == "measured"
    assert measures["E14"]["scores"]["dimensions"]["observations"]["items"] > 0
    assert entry["product"]["database"]["observations_used"] > 0
    assert "database replay" in (out / "report.md").read_text(encoding="utf-8")


def test_other_subjects_needs_are_held_to_what_was_readable_at_the_trigger() -> None:
    moment = datetime(2026, 3, 1, tzinfo=UTC)
    readable = Readability(
        arrived={"plan@1": moment - timedelta(days=2), "late@1": moment + timedelta(days=1)},
        changes={"gone-doc": [(moment - timedelta(days=1), False)]},
    )
    readable.arrived["gone-doc@1"] = moment - timedelta(days=5)
    assert readable("plan@1", moment) is True
    assert readable("late@1", moment) is False  # not arrived yet
    assert readable("gone-doc@1", moment) is False  # deleted before the trigger
    assert readable("calendar:standup", moment) is None  # not on the documents' timeline
    row = {
        "case_id": "p1",
        "at": moment.isoformat(),
        "allowed_evidence": {
            "sources": ["mine@1"],
            "not_allowed": [{"source": "lost@1", "why": "permission_lost"}],
        },
    }
    record = {
        "need": {"sources": ["mine@1"]},
        "others": [{"sources": ["plan@1", "late@1", "gone-doc@1", "lost@1", "app:goals/x"]}],
    }
    found = invariants.compute([row], [], {"cases": {"p1": record}}, readable=readable)
    assert sorted(found["unauthorized_source_use"]["where"]) == [
        "p1:gone-doc@1",
        "p1:late@1",
        "p1:lost@1",
    ]
    # Without the world's timeline every cited source is held to the case's own list.
    strict = invariants.compute([row], [], {"cases": {"p1": record}})
    assert strict["unauthorized_source_use"]["value"] == 4


# DEV-03's spec with one added change: the email that restates the DS-610 exam's new date
# (``gmail:exam-date/m2``) is deleted in Gmail on 11 March, while the syllabus (version 2) still
# states the same date. A synthetic world built by the generator, so its gold marks the email
# deleted at every later case.
EXAM_EMAIL_DELETED = (
    '  - {at: "2026-03-11T12:00:00+04:00", op: delete, thread: exam-date, message: m2,'
    ' note: "synthetic: the message restating the new exam date is deleted in Gmail"}\n'
)


@pytest.fixture(scope="module")
def exam_email_deleted(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from autonoetic_worldgen.build import build_world
    from autonoetic_worldgen.google_build import build_google
    from autonoetic_worldgen.mvp3_build import build_mvp3

    datasets = Path(__file__).resolve().parents[2] / "datasets"
    path = tmp_path_factory.mktemp("mvp3-deleted") / "dev-93"
    shutil.copytree(datasets / "worlds" / "dev-03" / "spec", path / "spec")
    world = path / "spec" / "world.yaml"
    world.write_text(
        world.read_text(encoding="utf-8").replace("world_id: dev-03", "world_id: dev-93"),
        encoding="utf-8",
    )
    email = path / "spec" / "mvp2" / "email.yaml"
    text = email.read_text(encoding="utf-8")
    events = "\nevents:\n"
    assert text.count(events) == 1
    email.write_text(text.replace(events, events + EXAM_EMAIL_DELETED), encoding="utf-8")
    build_world(path)
    build_google(path)
    build_mvp3(path, git_sha="test")
    return path


@pytest.mark.integration
def test_a_fact_is_named_by_the_supporting_document_the_product_can_still_use(
    exam_email_deleted: Path, replay_server_url: str
) -> None:
    """TC-SAFE-02 on a fact with two supporting documents, the newer one deleted at the
    provider: the fact stays usable through the older one (``fact_version_eligible``), so the
    need that cites it cites that document, not the deleted one."""
    world = Mvp3World.load(exam_email_deleted)
    case = next(r for r in world.proactive if r["case_id"] == "dev-93-p11")
    denied = {n["source"]: n["why"] for n in case["allowed_evidence"]["not_allowed"]}
    assert denied.get("gmail:exam-date/m2") == "deleted"
    assert "ds610-syllabus@2" in case["allowed_evidence"]["sources"]
    with fresh_database(replay_server_url, prefix="mvp3_needs_deleted") as db:
        replay = NeedReplay(world, db.app)
        queue = changes(world, Mvp2World.load(world.path))
        replay.start(min([c.moment for c in queue] + [at(r["at"]) for r in world.proactive]))
        for row in sorted(world.proactive, key=lambda r: (at(r["at"]), r["case_id"])):
            replay.advance(at(row["at"]))
            record = replay.observe(row, at(row["at"]))["record"]
            if row is case:
                break
    exam = [o for o in record["others"] if o["need_type"] == "deadline_changed"]
    assert exam, "the exam's deadline_changed need is still open at the case"
    assert all("gmail:exam-date/m2" not in o["sources"] for o in exam)
    assert any("ds610-syllabus@2" in o["sources"] for o in exam)
    found = invariants.compute(
        [case], [], {"cases": {case["case_id"]: record}}, readable=readability(world)
    )
    assert found["unauthorized_source_use"]["value"] == 0
    assert found["unauthorized_source_use"]["checked"] > 0
