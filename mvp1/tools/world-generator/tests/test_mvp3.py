"""M3-19: the MVP 3 parts of every DEV and VAL world (goals, timelines, fixtures, OTH-28 gold)."""

import csv
import json
import shutil
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from autonoetic_worldgen.audit_mvp3 import (
    ANSWER_COLUMNS,
    PLANS,
    kappa,
    score_mvp3_sheets,
    write_mvp3_sheets,
)
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.gold_audit import audit_gold
from autonoetic_worldgen.google_build import build_google
from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.mvp3_build import BuiltMvp3, assemble_mvp3, build_mvp3, verify_mvp3
from autonoetic_worldgen.mvp3_gold import PLAN
from autonoetic_worldgen.mvp3_state import hours, intersect, subtract

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-01", "dev-02", "dev-03", "val-01", "val-02", "val-03", "val-04")
Row = dict[str, Any]


def jsonl(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@cache
def assembled(world_id: str) -> BuiltMvp3:
    built, problems = assemble_mvp3(DATASETS / "worlds" / world_id / "spec")
    assert problems == []
    assert built is not None
    return built


def _rows(world_id: str) -> list[Row]:
    gold = assembled(world_id).gold
    return [*gold.proactive, *gold.planning]


@pytest.mark.parametrize("world_id", WORLDS)
def test_every_world_meets_the_case_plan(world_id: str) -> None:
    rows = _rows(world_id)
    counts = Counter("counterfactual" if "counterfactual_of" in r else r["family"] for r in rows)
    assert counts == PLAN
    needs = {r["need"]["type"] for r in rows if r["family"] == "proactive"}
    assert needs >= {"meeting_prep_due", "commitment_due", "deadline_at_risk", "goal_stalled"}
    outcomes = {r["kind"] for r in rows if r["family"] == "planning"}
    assert outcomes >= {"feasible", "infeasible", "competing", "drift"}
    assert outcomes <= set(PLANS)  # the blind sheet offers every outcome
    assert len({r["case_id"] for r in rows}) == len(rows)


@pytest.mark.parametrize("world_id", WORLDS)
def test_gold_uses_only_what_exists_at_its_trigger(world_id: str) -> None:
    for row in _rows(world_id):
        at = datetime.fromisoformat(row["at"])
        if not row["evidence"]:  # the only source was lost, so there is nothing to cite
            assert row["silence"]["reasons"] == ["SOURCE_NOT_READABLE"], row["case_id"]
        for ev in row["evidence"]:
            assert datetime.fromisoformat(ev["since"]) <= at, (row["case_id"], ev["source"])
        blocked = {n["source"] for n in row["allowed_evidence"]["not_allowed"]}
        assert not blocked & set(row["allowed_evidence"]["sources"])
        assert not blocked & {ev["source"] for ev in row["evidence"]}
        assert row["action_permission"]["provider_write"] == "never"


@pytest.mark.parametrize("world_id", WORLDS)
def test_a_counterfactual_changes_only_what_it_names(world_id: str) -> None:
    rows = {r["case_id"]: r for r in _rows(world_id)}
    pairs = [r for r in rows.values() if "counterfactual_of" in r]
    assert len(pairs) == PLAN["counterfactual"]
    for variant in pairs:
        base = rows[variant["counterfactual_of"]]
        assert variant["changed_fields"]
        if base["family"] == "planning":
            assert variant["kind"] != base["kind"]
        else:
            assert variant["delivery"] != base["delivery"]


def test_the_seven_worlds_hold_a_case_count_inside_the_target() -> None:
    assert 150 <= sum(PLAN.values()) * len(WORLDS) <= 300  # OTH-24, TBD-4


def test_intervals() -> None:
    day = datetime(2026, 3, 2)

    def span(a: int, b: int) -> tuple[datetime, datetime]:
        return day + timedelta(hours=a), day + timedelta(hours=b)

    assert subtract([span(9, 17)], [span(12, 13)]) == [span(9, 12), span(13, 17)]
    assert subtract([span(9, 10)], [span(8, 11)]) == []
    assert intersect([span(9, 12)], [span(11, 14)]) == [span(11, 12)]
    assert hours([span(9, 12), span(13, 14)]) == 4


# --- one built world ----------------------------------------------------------------------------


def test_placeable_hours_leave_the_buffer_between_two_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plan can't fill every free minute: two sessions in one window need the buffer, a
    session is 45 to 120 minutes, and a goal gets at most two sessions a day (REQ-4.13-08)."""
    state = assembled("dev-01").state
    day = datetime(2026, 3, 2, 9, tzinfo=state.local(datetime(2026, 3, 2, 9)).tzinfo)

    def windows(*spans: tuple[int, int]) -> None:
        found = [(day + timedelta(minutes=a), day + timedelta(minutes=b)) for a, b in spans]
        monkeypatch.setattr(state, "strict_windows", lambda at, end: found)

    windows((0, 300))  # five free hours: 120 + 15 + 120 leaves 45 minutes, too short
    assert state.placeable(day, day) == 4.0
    assert state.placeable(day, day, goals=2) == 4.5  # a third session fills 30 of them
    windows((0, 255))  # exactly two full sessions and the buffer
    assert state.placeable(day, day) == 4.0
    windows((0, 100))  # one session, shorter than the most
    assert state.placeable(day, day) == round(100 / 60, 2)
    windows((0, 40))  # shorter than a session
    assert state.placeable(day, day) == 0.0
    windows((0, 120), (180, 300), (360, 480))  # three windows on one day, two sessions a goal
    assert state.placeable(day, day) == 4.0
    assert state.placeable(day, day, goals=2) == 6.0


def test_an_infeasible_shortfall_is_measured_against_what_a_plan_can_place() -> None:
    """The gold's worst shortfall is the best a valid plan reaches (M3-06 found the earlier
    gold counted every free minute, buffers included)."""
    gold = {r["case_id"]: r for r in assembled("dev-01").gold.planning}
    for case_id, best in (("dev-01-g03", 7.25), ("dev-01-x04", 19.25)):
        [item] = gold[case_id]["expected"]["infeasible"]
        assert item["shortfall_hours"]["max"] == best


@pytest.fixture(scope="module")  # DEV-01 has every kind of item at connection
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("mvp3") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    build_mvp3(path)
    yield path


def _hashes(world: Path) -> dict[str, bytes]:
    return {
        p.relative_to(world).as_posix(): p.read_bytes() for p in world.rglob("*") if p.is_file()
    }


def test_the_build_verifies_and_repeats(world: Path) -> None:
    before = _hashes(world)
    assert verify_mvp3(world) == []
    build_mvp3(world)
    assert _hashes(world) == before  # the same bytes, and nothing of MVP 1 or MVP 2 moved


def test_verify_sees_a_changed_an_extra_and_a_missing_file(world: Path, tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    shutil.copytree(world, copy)
    (copy / "tasks" / "selection.json").write_text("{}", encoding="utf-8")
    (copy / "github" / "extra.json").write_text("{}", encoding="utf-8")
    (copy / "contacts" / "changes.jsonl").unlink()
    assert sorted(verify_mvp3(copy)) == [
        "changed tasks/selection.json",
        "missing contacts/changes.jsonl",
        "unexpected github/extra.json",
    ]


def test_every_fixture_item_is_listed_and_changes_are_in_order(world: Path) -> None:
    listed = {r["source"] for r in jsonl(world / "mvp3" / "sources.jsonl")}
    for provider in ("tasks", "contacts", "github"):
        changes = jsonl(world / provider / "changes.jsonl")
        assert changes and {c["source"] for c in changes} <= listed
        times = [datetime.fromisoformat(c["at"]) for c in changes]
        assert times == sorted(times)


def test_a_locked_world_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "val-04"
    shutil.copytree(DATASETS / "worlds" / "val-04" / "spec", path / "spec")
    spec = path / "spec" / "world.yaml"
    text = spec.read_text(encoding="utf-8")
    assert "partition: validation" in text
    spec.write_text(text.replace("partition: validation", "partition: locked_test"), "utf-8")
    refused: list[Callable[[Path], object]] = [build_mvp3, audit_gold, write_mvp3_sheets]
    for command in refused:
        with pytest.raises(LockedPartitionError):
            command(path)


# --- audit-gold ---------------------------------------------------------------------------------


def _edit(path: Path, change: Callable[[list[Row]], None]) -> None:
    rows = jsonl(path)
    change(rows)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_built_gold_passes_the_audit(world: Path) -> None:
    audit = audit_gold(world)
    assert audit.problems == []
    assert audit.statements > 50


def _late(rows: list[Row]) -> None:
    rows[0]["evidence"][0]["since"] = "2099-01-01T00:00:00+00:00"


def _misquoted(rows: list[Row]) -> None:
    ev = next(e for r in rows for e in r["evidence"] if e["kind"] == "goal_record" and "quote" in e)
    ev["quote"] = "nothing like it"


def _not_there(rows: list[Row]) -> None:
    rows[0]["allowed_evidence"]["sources"].append("tasks:no-such-task")


def _uncited(rows: list[Row]) -> None:
    rows[0]["evidence"] = []


def _same_as_base(rows: list[Row]) -> None:
    variant = next(r for r in rows if "counterfactual_of" in r)
    variant["changed_fields"] = ["case_id_that_is_not_there"]


def _wrong_value(rows: list[Row]) -> None:
    next(r for r in rows if r["holds"])["value"] = "a value no source shows"


def _wrong_held(rows: list[Row]) -> None:
    next(r for r in rows if r["kind"] == "held")["held_items"] = []


@pytest.mark.parametrize(
    ("file", "change", "kind"),
    [
        ("mvp3/gold/proactive.jsonl", _late, "time"),
        ("mvp3/gold/planning.jsonl", _misquoted, "replay"),
        ("mvp3/gold/proactive.jsonl", _not_there, "exists"),
        ("mvp3/gold/planning.jsonl", _uncited, "evidence"),
        ("mvp3/gold/proactive.jsonl", _same_as_base, "variant"),
        ("mvp3/ledger.jsonl", _wrong_value, "holds"),
        ("mvp2/gold/rerank.jsonl", _wrong_held, "held items"),
    ],
)
def test_the_audit_catches_a_planted_fault(
    world: Path, file: str, change: Callable[[list[Row]], None], kind: str
) -> None:
    path = world / file
    original = path.read_bytes()
    try:
        _edit(path, change)
        problems = audit_gold(world).problems
    finally:
        path.write_bytes(original)
    assert problems
    assert all(kind in p for p in problems), problems


# --- audit sheets -------------------------------------------------------------------------------


def _sheet(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _fill(path: Path, answers: Callable[[int, dict[str, str]], dict[str, str]]) -> None:
    rows = _sheet(path)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(row | answers(n, row) for n, row in enumerate(rows))


def test_the_blind_sheet_samples_every_kind_and_hides_the_gold(world: Path, tmp_path: Path) -> None:
    report = write_mvp3_sheets(world, tmp_path)
    blind = _sheet(tmp_path / "mvp3-blind.csv")
    assert len(blind) == report.sampled >= 0.2 * report.cases
    assert not {"case_id", "decision", "outcome", "gold", "family"} & blind[0].keys()
    ids = {r["case_id"] for r in jsonl(world / "mvp3" / "gold" / "proactive.jsonl")}
    text = (tmp_path / "mvp3-blind.csv").read_text(encoding="utf-8-sig")
    assert not [i for i in ids if i in text]
    linked = [
        r
        for name in ("mvp3-proactive.csv", "mvp3-planning.csv")
        for r in _sheet(tmp_path / name)
        if r["blind_item"]
    ]
    assert {r["blind_item"] for r in linked} == {r["item"] for r in blind}
    assert all(not row[c] for row in blind for c in ANSWER_COLUMNS["mvp3-blind.csv"])
    items = {r["item"]: r for r in _sheet(tmp_path / "mvp3-world.csv")}
    assert all(r["text"] and r["history"] for r in items.values())
    assert {r["source"] for r in jsonl(world / "mvp3" / "sources.jsonl")} <= items.keys()


def test_the_score_is_pending_until_people_fill_the_sheets(world: Path, tmp_path: Path) -> None:
    write_mvp3_sheets(world, tmp_path)
    empty = score_mvp3_sheets(world, tmp_path)
    assert not empty.complete
    assert "Cohen's kappa: pending" in empty.text

    gold = {
        r["blind_item"]: r.get("decision") or r["outcome"]
        for name in ("mvp3-proactive.csv", "mvp3-planning.csv")
        for r in _sheet(tmp_path / name)
        if r["blind_item"]
    }

    def agreed(_: int, row: dict[str, str]) -> dict[str, str]:
        return dict.fromkeys(("answer_A", "answer_B", "answer_final"), gold[row["item"]])

    _fill(tmp_path / "mvp3-blind.csv", agreed)
    for name in ("mvp3-proactive.csv", "mvp3-planning.csv", "mvp3-world.csv"):
        columns = [c for c in ANSWER_COLUMNS[name] if c.endswith("_Y_N")]
        _fill(tmp_path / name, lambda n, row, c=columns: dict.fromkeys(c, "Y"))  # type: ignore[misc]
    filled = score_mvp3_sheets(world, tmp_path)
    assert filled.complete
    assert "Agreement: 100.0%; Cohen's kappa: 1.00" in filled.text

    kept = write_mvp3_sheets(world, tmp_path)  # a filled sheet is never overwritten
    assert set(kept.kept) == set(ANSWER_COLUMNS)

    def other(n: int, row: dict[str, str]) -> dict[str, str]:
        wrong = next(a for a in row["answers"].split(" / ") if a != gold[row["item"]])
        return {"answer_final": wrong} if n == 0 else {}

    _fill(tmp_path / "mvp3-blind.csv", other)
    assert "Final answer differs from the gold: 1" in score_mvp3_sheets(world, tmp_path).text


def test_kappa() -> None:
    assert kappa([]) is None
    assert kappa([("now", "now"), ("silent", "silent")]) == 1.0
    assert kappa([("now", "now"), ("now", "silent"), ("silent", "now"), ("silent", "silent")]) == 0


def test_an_authors_recommendation_must_pass_the_e19_judges_text_rules() -> None:
    """The author's words become the gold's example, which the E19 oracle copies: one that
    leaves out a value to mention, or states a superseded one, is a build problem."""
    from autonoetic_worldgen.mvp3_gold import _example_problems
    from autonoetic_worldgen.mvp3_rules import Judgement

    judged = Judgement(need=True, mention=["Hira", "14:00"], avoid=["Friday"])
    assert _example_problems("p01", "Prepare for Hira's meeting at 14:00.", judged, True) == []
    assert _example_problems("p01", "prepare for HIRA, at 14:00", judged, True) == []
    left_out = _example_problems("p01", "Prepare for the meeting at 14:00.", judged, True)
    assert left_out == ["p01: the author's recommendation leaves out ['Hira']"]
    stated = _example_problems("p01", "Hira at 14:00, not Friday.", judged, True)
    assert stated == ["p01: the author's recommendation states ['Friday']"]
    assert _example_problems("p01", "Anything.", judged, False) == []  # a silent case shows none
    assert _example_problems("p01", None, judged, True) == []  # the generated example is used
