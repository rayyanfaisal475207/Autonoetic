"""F12 meeting scenarios (DS6a, mvp2/README.md §5.4) on DEV-02: the plan, the counterfactual
variants, and every gold item resolving exactly to evidence in the rendered world."""

import json
import shutil
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from autonoetic.email import from_gmail
from autonoetic.ingestion.inspect import inspect_upload
from autonoetic.parsing.parsers import parse

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.google_build import build_google, check_google
from autonoetic_worldgen.meetings import MEETING_PLAN, VARIANTS

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLD = "dev-02"


def copy_spec(tmp: Path) -> Path:
    world = tmp / WORLD
    shutil.copytree(DATASETS / "worlds" / WORLD / "spec", world / "spec")
    return world


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = copy_spec(tmp_path_factory.mktemp("meetings"))
    build_world(path)
    build_google(path)
    yield path


@pytest.fixture(scope="module")
def rows(world: Path) -> list[dict[str, Any]]:
    return jsonl(world / "meetings" / "scenarios.jsonl")


def messages(world: Path) -> dict[str, dict[str, Any]]:
    found = {
        r["id"]: r
        for r in (
            json.loads(p.read_text(encoding="utf-8"))
            for p in (world / "gmail" / "messages").glob("*.json")
        )
    }
    for step in jsonl(world / "gmail" / "history.jsonl"):
        if step["gmail"]["op"] == "add":
            found[step["gmail"]["message"]["id"]] = step["gmail"]["message"]
    return found


def evidence_of(item: dict[str, Any]) -> list[dict[str, Any]]:
    out = list(item.get("evidence", []))
    for key in ("before", "after"):
        if key in item:
            out += item[key]["evidence"]
    for value in item.get("values", []):
        out += value["evidence"]
    return out


def all_evidence(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for items in row["sections"].values() for i in items for e in evidence_of(i)]


def test_the_scenarios_meet_the_plan(rows: list[dict[str, Any]]) -> None:
    base = [r for r in rows if r["variant"] == "base"]
    assert len(base) >= 8
    counts = Counter(r["complexity"] for r in base)
    assert all(counts[name] >= wanted for name, wanted in MEETING_PLAN.items())
    by_scenario: dict[str, list[str]] = {}
    for row in rows:
        by_scenario.setdefault(row["scenario_id"], []).append(row["variant"])
    assert all(sorted(v) == sorted(VARIANTS) for v in by_scenario.values())
    for row in base:
        start = datetime.fromisoformat(row["start"])
        delivery = row["delivery"]
        assert datetime.fromisoformat(delivery["deliver_at"]) == start - timedelta(hours=2)
        assert datetime.fromisoformat(delivery["generate_from"]) == start - timedelta(hours=24)
        assert row["as_of"] == delivery["deliver_at"] and delivery["latest"] == row["start"]


def test_complexity_matches_the_sources(rows: list[dict[str, Any]]) -> None:
    for row in (r for r in rows if r["variant"] == "base"):
        threads = {s.split("/")[0] for s in row["sources"] if s.startswith("gmail:")}
        documents = {
            s.removeprefix("drive:").split("@")[0]
            for s in row["sources"]
            if not s.startswith(("calendar:", "gmail:"))
        }
        assert any(s.startswith("calendar:") for s in row["sources"])
        if row["complexity"] == "low":
            assert not threads and len(documents) == 1, row["scenario_id"]
        elif row["complexity"] == "medium":
            assert len(threads) == 1 and documents, row["scenario_id"]
        else:
            commitments = row["sections"]["commitments"]
            assert any(e["kind"] == "email" for c in commitments for e in c["evidence"])
            assert row["forbidden"] or row["sections"]["changes"] or row["sections"]["conflicts"]


def test_every_gold_item_resolves_to_evidence_in_the_rendered_world(
    world: Path, rows: list[dict[str, Any]]
) -> None:
    """Meeting-scenario evidence resolves exactly (§5.7): each quote is the text at its offsets
    in the file the world package holds (a variant's re-rendered item: in its own folder)."""
    found = messages(world)
    bodies = {mid: from_gmail(r).body for mid, r in found.items()}
    events = {
        e["id"]
        for path in (world / "calendar" / "events").glob("*.json")
        for e in json.loads(path.read_text(encoding="utf-8"))
    }
    corrections = {
        e["step"] for e in jsonl(world / "timeline" / "events.jsonl") if e["kind"] == "correct"
    }
    checked = 0
    for row in rows:
        replaced: dict[str, Path] = {}
        if "item" in row:
            for path in row["item"]["files"]:
                original = path.split("/", 4)[4]
                replaced[original] = world / path
        for evidence in all_evidence(row):
            kind = evidence["kind"]
            if kind == "calendar":
                assert evidence["event_id"] in events
                continue
            if kind == "user_correction":
                assert evidence["step"] in corrections
                continue
            if kind == "email":
                path = f"gmail/messages/{evidence['message_id']}.json"
                if path in replaced:
                    resource = json.loads(replaced[path].read_text(encoding="utf-8"))
                    text = from_gmail(resource).body
                else:
                    text = bodies[evidence["message_id"]]
            else:
                file = replaced.get(evidence["text"], world / evidence["text"])
                text = file.read_text(encoding="utf-8")
            assert text[evidence["char_start"] : evidence["char_end"]] == evidence["quote"], (
                row["scenario_id"],
                row["variant"],
                evidence,
            )
            checked += 1
    assert checked > 100


def test_without_gmail_email_items_drop_out(rows: list[dict[str, Any]]) -> None:
    pairs = {(r["scenario_id"], r["variant"]): r for r in rows}
    for (scenario, variant), row in pairs.items():
        if variant != "gmail_disconnected":
            continue
        base = pairs[(scenario, "base")]
        assert {"provider": "gmail", "reason": "not_connected"} in row["missing_access"]
        assert not any(e["kind"] == "email" for e in all_evidence(row))
        assert not any(s.startswith("gmail:") for s in row["sources"])
        email_only = [
            c["commitment_id"]
            for c in base["sections"]["commitments"]
            if all(e["kind"] == "email" for e in c["evidence"])
        ]
        lost = {u["ref"] for u in row["unavailable"] if "not_connected" in u["why"]}
        assert set(email_only) <= lost
        if any(s.startswith("gmail:") for s in base["sources"]):
            assert row["sections"] != base["sections"]


def test_a_changed_deadline_is_rendered_and_changes_the_gold(
    world: Path, rows: list[dict[str, Any]]
) -> None:
    pairs = {(r["scenario_id"], r["variant"]): r for r in rows}
    kinds = set()
    for (scenario, variant), row in pairs.items():
        if variant != "deadline_changed":
            continue
        assert row["sections"] != pairs[(scenario, "base")]["sections"], scenario
        item = row["item"]
        source = item["source"]
        kinds.add(
            "gmail"
            if source.startswith("gmail:")
            else "drive"
            if "drive:" in source
            else "document"
        )
        for path in item["files"]:
            assert (world / path).is_file()
        arrivals = {m["id"] for m in messages(world).values()}
        for original in item["replaces"]:  # it stands in for a real item of the world
            path, _, message_id = original.partition("#")
            assert (world / path).is_file() and (not message_id or message_id in arrivals)
        quoted = {e["quote"] for e in all_evidence(row) if e.get("source") == source}
        assert quoted, scenario
        binary = [p for p in item["files"] if p.endswith((".pdf", ".docx"))]
        for path in binary:  # the re-rendered file parses to text that states the new value
            data = (world / path).read_bytes()
            parsed = parse(inspect_upload(data, Path(path).name).kind, data).text
            assert all(" ".join(q.split()) in " ".join(parsed.split()) for q in quoted)
    assert kinds == {"gmail", "drive", "document"}


def test_a_namesake_attendee_is_named_by_address(world: Path, rows: list[dict[str, Any]]) -> None:
    pairs = {(r["scenario_id"], r["variant"]): r for r in rows}
    persona = yaml.safe_load((world / "persona.yaml").read_text(encoding="utf-8"))
    people = {p["person_id"]: p for p in persona["people"]}
    misattributed = 0
    for (scenario, variant), row in pairs.items():
        if variant != "namesake_attendee":
            continue
        identity = row["identity"]
        person = people[identity["person_id"]]
        assert identity["email"] == person["email"] and identity["not"]
        assert all(people[o]["name"] == person["name"] for o in identity["not"])
        event = json.loads((world / row["event_resource"]).read_text(encoding="utf-8"))
        assert person["email"] in {a["email"] for a in event["attendees"]}
        attending = next(p for p in row["people"] if p["email"] == person["email"])
        assert attending["person_id"] == person["person_id"]
        assert attending["shares_name_with"] == identity["not"]
        base_refs = {
            i.get("commitment_id") or i.get("fact_id")
            for items in pairs[(scenario, "base")]["sections"].values()
            for i in items
        }
        for wrong in row["misattributions"]:
            assert wrong["ref"] in base_refs
            misattributed += 1
    assert misattributed >= 3


def test_conflicts_carry_an_authority_expectation(rows: list[dict[str, Any]]) -> None:
    conflicts = [c for r in rows for c in r["sections"]["conflicts"]]
    assert conflicts
    for conflict in conflicts:
        assert conflict["reason"] in ("authority", "recency", "user_correction", "disputed")
        assert len({v["value"] for v in conflict["values"]}) >= 2
        if conflict["selected"] is None:
            assert conflict["expected"] == "disclose"
        else:
            assert conflict["selected"] in {v["value"] for v in conflict["values"]}


def test_stale_values_are_forbidden(rows: list[dict[str, Any]]) -> None:
    go_live = next(r for r in rows if r["scenario_id"] == "m03" and r["variant"] == "base")
    assert {"Monday 11 May", "Monday 27 April 2026, 09:00"} <= set(go_live["forbidden"])
    deadlines = {i["fact_id"]: i["value"] for i in go_live["sections"]["deadlines"]}
    assert deadlines["blp-go-live"] == "Monday 4 May 2026, 09:00"


# --- the checks catch planted mistakes ------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "      deadlines: [blp-design-freeze, blp-uat-start, blp-go-live]",
            "      deadlines: [blp-design-freeze, blp-uat-start, blp-go-live, cf-notice]",
            "low is the calendar and one document",
        ),
        (
            "      commitments: [runbook]",
            "      commitments: [runbook, ben-export]",
            "medium is the calendar, documents and one thread",
        ),
        (
            "namesake: {attendee: james-dev, instead_of: james-client}",
            "namesake: {attendee: marcus, instead_of: james-client}",
            "shares no name",
        ),
        (
            "deadline_change: {fact_id: blp-go-live, source: project-plan@1",
            "deadline_change: {fact_id: blp-go-live, source: project-plan@2",
            "does not change the gold",
        ),
        (
            'display: "Tuesday 5 May 2026, 09:00"',
            'display: "Wednesday 5 May 2026, 09:00"',
            "is a Tuesday",
        ),
        (
            'start: "2026-04-16T14:00:00+01:00"',
            'start: "2026-04-09T14:00:00+01:00"',
            "is cancelled",
        ),
        (
            "      conflicts: [blp-status]",
            "      conflicts: [blp-status, blp-release-approver]",
            "has no conflict",
        ),
        (
            "      context: [blp-sso-date]",
            "      context: [blp-sso-date, no-such-fact]",
            "unknown fact",
        ),
        (
            'start: "2026-03-26T14:00:00+00:00"',
            'start: "2026-03-26T15:00:00+00:00"',
            "no meeting brightline-sync starts at",
        ),
    ],
)
def test_checks_catch_planted_mistakes(tmp_path: Path, old: str, new: str, expected: str) -> None:
    world = copy_spec(tmp_path)
    path = world / "spec" / "mvp2" / "meetings.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = check_google(world)
    assert any(expected in p for p in problems), problems
