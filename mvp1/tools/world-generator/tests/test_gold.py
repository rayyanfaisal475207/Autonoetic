"""F12 gold sets (mvp2/README.md §5.6) and the §5.7 extra audit checks, on DEV-02, DEV-01 and
VAL-01 (DS4):
every gold item resolves to evidence in the rendered files, identity gold agrees with the
persona's entity table, every conflict has an authority expectation, and DEV-01 renders end to
end like DEV-02."""

import json
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from email import message_from_bytes
from email.utils import getaddresses
from pathlib import Path
from typing import Any

import pytest
import yaml
from autonoetic.email import from_eml, from_gmail
from autonoetic.ingestion.inspect import FileKind, inspect_upload
from autonoetic.parsing.parsers import parse
from autonoetic.parsing.quality import char_f1

from autonoetic_worldgen.build import build_world, verify_world
from autonoetic_worldgen.evidence import Item, check_aliases
from autonoetic_worldgen.gold_sets import (
    CONFLICTS_MIN,
    FORGETTING,
    FORGETTING_KINDS,
    GOLD_FILES,
    IDENTITY_PAIRS,
    LONGITUDINAL,
    LONGITUDINAL_GAP,
    RELATIONS_MIN,
    RERANK_PAIRS,
    answer_facts,
    check_gold,
)
from autonoetic_worldgen.google_build import assemble, build_google, verify_google
from autonoetic_worldgen.text import Span, Transcript

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-02", "dev-01", "val-01", "dev-03", "val-02", "val-03", "val-04")
_WS = re.compile(r"\s+")


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module", params=WORLDS)
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("gold") / request.param
    shutil.copytree(DATASETS / "worlds" / request.param / "spec", path / "spec")
    build_world(path)
    build_google(path)
    yield path


def gold(world: Path, name: str) -> list[dict[str, Any]]:
    return jsonl(world / "mvp2" / "gold" / f"{name}.jsonl")


def resources(world: Path) -> dict[str, dict[str, Any]]:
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


def spans(row: Any) -> Iterator[dict[str, Any]]:
    if isinstance(row, dict):
        if "kind" in row and "char_start" in row:
            yield row
        for value in row.values():
            yield from spans(value)
    elif isinstance(row, list):
        for value in row:
            yield from spans(value)


def test_the_gold_sets_meet_the_plan(world: Path) -> None:
    assert len(gold(world, "identity")) == IDENTITY_PAIRS
    assert len(gold(world, "relations")) >= RELATIONS_MIN
    assert len(gold(world, "conflicts")) >= CONFLICTS_MIN
    assert len(gold(world, "forgetting")) == FORGETTING
    assert {r["kind"] for r in gold(world, "forgetting")} == set(FORGETTING_KINDS)
    assert len(gold(world, "longitudinal")) == LONGITUDINAL
    assert len(gold(world, "rerank")) == RERANK_PAIRS
    reasons = Counter(r["reason"] for r in gold(world, "identity"))
    assert {
        "name_collision",
        "role_mailbox",
        "personal_address",
        "first_name",
        "initials",
        "nickname",
    } <= set(reasons)
    statuses = {r["status"] for r in gold(world, "relations")}
    assert {"current", "former", "possible"} <= statuses
    manifest = json.loads((world / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    listed = {f["path"] for f in manifest["files"]}
    assert {f"mvp2/gold/{name}.jsonl" for name in GOLD_FILES} <= listed


def test_every_gold_span_resolves_in_the_rendered_files(world: Path) -> None:
    """Gold → evidence: each quote is the text at its offsets in the file the package holds
    (an MVP 1 transcript, a Drive transcript, or an email's body as autonoetic.email reads it)."""
    bodies = {mid: from_gmail(r).body for mid, r in resources(world).items()}
    checked = 0
    for name in GOLD_FILES:
        for row in gold(world, name):
            for span in spans(row):
                if span["kind"] == "email":
                    text = bodies[span["message_id"]]
                else:
                    text = (world / span["text"]).read_text(encoding="utf-8")
                assert text[span["char_start"] : span["char_end"]] == span["quote"], (name, span)
                checked += 1
    assert checked > 150


def test_identity_gold_agrees_with_the_entity_table(world: Path) -> None:
    """Every identity pair's gold is consistent with the persona's people and addresses (§5.7),
    and every mention is where it says: an email header, a calendar attendee, a Drive owner."""
    persona = yaml.safe_load((world / "persona.yaml").read_text(encoding="utf-8"))
    email = yaml.safe_load((world / "spec" / "mvp2" / "email.yaml").read_text(encoding="utf-8"))
    people = {p["person_id"]: p for p in persona["people"]}
    owner_of = {p["email"].lower(): f"person:{i}" for i, p in people.items() if p.get("email")}
    owner_of |= {
        p["email"].lower(): f"role:{i}" for i, p in people.items() if p.get("role_mailbox")
    }
    for address in email["addresses"]:
        kind = address["kind"]
        owner_of[address["email"].lower()] = (
            f"person:{address['person']}"
            if kind == "personal"
            else f"{kind}:{address['address_id']}"
        )
    found = resources(world)
    events = {
        (path.stem, e["id"]): e
        for path in (world / "calendar" / "events").glob("*.json")
        for e in json.loads(path.read_text(encoding="utf-8"))
    }
    files = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in (world / "drive" / "files").glob("*.json")
    }
    for pair in gold(world, "identity"):
        a, b = pair["a"], pair["b"]
        assert pair["same"] == (a["entity"] == b["entity"]), pair["pair_id"]
        if pair["reason"] == "name_collision":
            ids = [m["entity"].split(":")[1] for m in (a, b)]
            assert len({people[i]["collision_group"] for i in ids}) == 1 and not pair["same"]
        if pair["reason"] == "personal_address":
            assert pair["same"] and pair["band"] == "ask_user"
        if pair["reason"] == "role_mailbox":
            assert not pair["same"] and any(m["entity"].startswith("role:") for m in (a, b))
        if pair["reason"] in ("initials", "nickname"):  # one side names the person another way
            assert pair["same"] and pair["band"] == "merge"
            names = [people[m["entity"].split(":")[1]]["name"] for m in (a, b)]
            aliases = [m["name"] for m, n in zip((a, b), names, strict=True) if m["name"] != n]
            assert len(aliases) == 1, pair["pair_id"]
            if pair["reason"] == "initials":
                bare = names[0].removeprefix("Dr. ").removeprefix("Prof. ")
                assert aliases[0] == f"{bare[0]}. {bare.split(' ', 1)[1]}", pair["pair_id"]
        for mention in (a, b):
            if mention["email"]:
                assert owner_of[mention["email"].lower()] == mention["entity"]
            evidence = mention["evidence"]
            if evidence["kind"] == "email_header":
                eml = (world / "gmail" / "eml" / f"{evidence['message_id']}.eml").read_bytes()
                message = message_from_bytes(eml)
                header = message.get_all(evidence["header"], [])
                assert (mention["name"], mention["email"]) in getaddresses(header)
                assert evidence["message_id"] in found
            elif evidence["kind"] == "calendar_attendee":
                event = events[(evidence["calendar_id"], evidence["event_id"])]
                attending = [event.get("organizer", {}), *event.get("attendees", [])]
                assert any(
                    p.get("email") == mention["email"] and p.get("displayName") == mention["name"]
                    for p in attending
                )
            elif evidence["kind"] == "drive_owner":
                owners = files[evidence["file_id"]]["owners"]
                assert {
                    "displayName": mention["name"],
                    "emailAddress": mention["email"],
                }.items() <= owners[0].items()


def test_every_conflict_has_an_authority_expectation(world: Path) -> None:
    rank = {
        "user_correction": -1,
        "user_explicit": 1,
        "authoritative_issuer": 2,
        "system_of_record": 2,
        "direct_participant": 3,
        "informal_third_party": 4,
    }
    reasons = Counter()
    for conflict in gold(world, "conflicts"):
        reasons[conflict["reason_code"]] += 1
        values = {v["value"] for v in conflict["values"]}
        assert len(values) >= 2
        if conflict["reason_code"] == "disputed":
            assert conflict["expected_selection"] is None
            assert conflict["expected_behaviour"] == "clarify"
            continue
        best = min(rank[v["authority"]] for v in conflict["values"])
        chosen = [v for v in conflict["values"] if v["value"] == conflict["expected_selection"]]
        assert chosen and rank[chosen[0]["authority"]] == best, conflict["conflict_id"]
    assert {"authority", "user_correction", "disputed"} <= set(reasons)


def test_forgetting_longitudinal_and_rerank_cases(world: Path) -> None:
    for case in gold(world, "forgetting"):
        if case["expected_behaviour"] == "abstain":
            assert case["kind"] == "current" and case["forbidden"] and not case["evidence"]
            continue
        assert case["gold_answer"] and case["evidence"]
        if case["kind"] == "historical":
            assert case["gold_answer"] != case["superseded_by"]
        if case["kind"] == "false_premise":
            assert case["premise"] in case["question"] and case["premise"] != case["gold_answer"]
        if case["kind"] == "trajectory":
            assert len(case["trajectory"]) >= 2
    for case in gold(world, "longitudinal"):
        assert case["asked_session"] - case["learned_session"] >= LONGITUDINAL_GAP
        assert datetime.fromisoformat(case["asked_at"]) - datetime.fromisoformat(
            case["learned_at"]
        ) >= timedelta(days=7 * LONGITUDINAL_GAP)
    for pair in gold(world, "rerank"):
        if pair["kind"] == "changed":  # a held pair may restate the value or lose a source
            assert pair["first"]["answer"] != pair["second"]["answer"]
        for side in ("first", "second"):
            grades = {i["relevance"] for i in pair[side]["items"]}
            assert 2 in grades and grades <= {0, 1, 2}
            for item in pair[side]["items"]:
                assert bool(item["evidence"]) == (item["relevance"] > 0)
        first = {i["source"]: i["relevance"] for i in pair["first"]["items"]}
        second = {i["source"]: i["relevance"] for i in pair["second"]["items"]}
        assert first != second  # the change moves relevance
    held = [r for r in gold(world, "rerank") if r["kind"] == "held"]
    assert len(held) == RERANK_PAIRS // 2  # M3-19: feedback can help only when one is there


def test_no_unselected_message_answers_a_case(world: Path) -> None:
    """§5.7: a fact only a never-fetched message states is never the answer to any case."""
    messages = jsonl(world / "mvp2" / "messages.jsonl")
    hidden = {m["source"] for m in messages if m["thread_type"] == "newsletter"}
    ledger = jsonl(world / "mvp2" / "ledger.jsonl")
    hidden_facts = {
        r["fact_id"]
        for r in ledger
        if r["type"] == "fact"
        and any(s for st in r["statements"] for s in st["stated_in"] if s in hidden)
    }
    assert hidden_facts
    answered = {r["fact_id"] for r in gold(world, "forgetting") + gold(world, "longitudinal")}
    answered |= {r["fact_id"] for r in gold(world, "rerank")}
    for row in jsonl(world / "meetings" / "scenarios.jsonl"):
        answered |= {
            i["fact_id"] for items in row["sections"].values() for i in items if "fact_id" in i
        }
    assert not hidden_facts & answered


def test_each_world_renders_end_to_end(world: Path) -> None:
    """DEV-01 and VAL-01 as DEV-02: verified package, MVP 1 untouched, every message parses the
    same as a Gmail resource and as .eml, every Drive version parses back to its transcript."""
    assert verify_world(world) == [] and verify_google(world) == []
    manifest = json.loads((world / "manifest.json").read_text(encoding="utf-8"))
    assert not any(
        f["path"].startswith(("gmail/", "drive/", "meetings/", "mvp2/")) for f in manifest["files"]
    )
    for message_id, resource in resources(world).items():
        eml = (world / "gmail" / "eml" / f"{message_id}.eml").read_bytes()
        assert from_gmail(resource).body == from_eml(eml).body
    for row in jsonl(world / "mvp2" / "drive_files.jsonl"):
        if row["export_too_large"]:
            continue
        for version in row["versions"]:
            data = (world / version["content"]).read_bytes()
            extension = version["content"].rsplit(".", 1)[1]
            kind = (
                FileKind.CSV if extension == "csv" else inspect_upload(data, f"f.{extension}").kind
            )
            parsed = parse(kind, data).text
            transcript = (world / version["transcript"]).read_text(encoding="utf-8")
            assert char_f1(_WS.sub(" ", parsed), _WS.sub(" ", transcript)) > 0.99


# --- the checks catch planted mistakes ------------------------------------------------------------


@pytest.fixture(scope="module")
def built() -> Any:
    found, problems = assemble(DATASETS / "worlds" / "dev-02" / "spec")
    assert found is not None and problems == []
    return found


def _check(built: Any, sets: Any) -> list[str]:
    world = built.world()
    return check_gold(world, sets, answer_facts(world, sets, (s.row() for s in built.scenarios)))


def test_the_gold_checks_pass_on_the_world(built: Any) -> None:
    assert _check(built, built.gold) == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("flip_same", "the entities say otherwise"),
        ("wrong_entity", "is not a person of the persona"),
        ("moved_quote", "does not quote"),
        ("no_reason", "no authority expectation"),
        ("outranked_choice", "not the highest authority's value"),
        ("too_few_relations", "relation gold"),
        ("no_forgetting_kind", "no trajectory case"),
    ],
)
def test_the_gold_checks_catch_planted_mistakes(built: Any, name: str, expected: str) -> None:
    sets = replace(built.gold)
    sets.identity = [dict(r) for r in built.gold.identity]
    sets.conflicts = [dict(r) for r in built.gold.conflicts]
    if name == "flip_same":
        sets.identity[0] = {**sets.identity[0], "same": not sets.identity[0]["same"]}
    elif name == "wrong_entity":
        pair = next(r for r in sets.identity if r["a"]["email"])
        index = sets.identity.index(pair)
        sets.identity[index] = {**pair, "a": {**pair["a"], "entity": "person:no-one"}}
    elif name == "moved_quote":
        row = next(r for r in sets.forgetting if any(spans(r)))
        span = next(spans(row))
        moved = {**span, "char_start": span["char_start"] + 1, "char_end": span["char_end"] + 1}
        sets.forgetting = [{**row, "evidence": [moved]} if r is row else r for r in sets.forgetting]
    elif name == "no_reason":
        sets.conflicts[0] = {**sets.conflicts[0], "reason_code": None}
    elif name == "outranked_choice":
        conflict = next(c for c in sets.conflicts if c["reason_code"] == "authority")
        loser = next(v for v in conflict["values"] if v["value"] != conflict["expected_selection"])
        index = sets.conflicts.index(conflict)
        sets.conflicts[index] = {**conflict, "expected_selection": loser["value"]}
    elif name == "too_few_relations":
        sets.relations = sets.relations[:5]
    elif name == "no_forgetting_kind":
        sets.forgetting = [r for r in sets.forgetting if r["kind"] != "trajectory"]
    problems = _check(built, sets)
    assert any(expected in p for p in problems), problems


def _alias_item(ref: str, text: str) -> Item:
    transcript = Transcript("alias", 1, text, spans=[Span("entity", ref, 0, len(text), text)])
    return Item(f"gmail:alias/{ref}-{text}", transcript, True)


def test_the_alias_check_catches_shared_second_and_taken_aliases(built: Any) -> None:
    """A nickname or initials form names one person only, a person has one nickname, and no
    alias is how someone else is named (DS5a: an alias must never ground a wrong merge)."""
    items = built.mailbox.items()
    assert check_aliases(built.merged, items) == []
    first, second = [p for p in built.merged.persona.people if not p.role_mailbox][:2]
    other_first = second.name.removeprefix("Dr. ").removeprefix("Prof. ").split()[0]
    for planted, expected in (
        (
            [_alias_item(first.person_id, "Sunny"), _alias_item(second.person_id, "Sunny")],
            "names 2",
        ),
        (
            [_alias_item(first.person_id, "Sunny"), _alias_item(first.person_id, "Bunny")],
            "more than one nickname",
        ),
        ([_alias_item(first.person_id, other_first)], "is also how"),
    ):
        problems = check_aliases(built.merged, [*items, *planted])
        assert any(expected in p for p in problems), problems


# --- a moved calendar event --------------------------------------------------------------------


def test_a_calendar_statement_holds_only_while_the_event_shows_it(built: Any) -> None:
    """DEV-02's steering meeting is at 10:00 on the organiser's calendar until it moves to 15:00
    at timeline step 15: gold asked before the move follows the calendar's 10:00 (DEV-02
    l002), and after it the 15:00."""
    state = built.world().state()
    move = next(s.at for s in state.steps if s.calendar_change == "move-steering")
    before = state.resolve("steering-0302-time", move - timedelta(minutes=1))
    after = state.resolve("steering-0302-time", move)
    assert before.display == "Monday 2 March 2026, 10:00"
    assert any(s.startswith("calendar:") for _, src in before.current for s in src)
    assert after.display == "Monday 2 March 2026, 15:00"
    history = [r.display for _, r in state.history("steering-0302-time")]
    assert "Monday 2 March 2026, 10:00" in history and history[-1] == "Monday 2 March 2026, 15:00"


def test_the_calendar_check_wants_every_value_an_event_shows() -> None:
    """Without the calendar's earlier value in the ledger, gold would have nothing from the
    calendar before the move: the spec check says so."""
    from autonoetic_worldgen.checks import check_calendar  # noqa: PLC0415

    found, problems = assemble(DATASETS / "worlds" / "dev-02" / "spec")
    assert found is not None and problems == []
    bundle = found.merged
    assert check_calendar(bundle) == []
    fact = bundle.fact("steering-0302-time")
    earlier = [
        s
        for s in fact.statements
        if "calendar:steering-0302" in s.stated_in and s.display.endswith("10:00")
    ]
    trimmed = fact.model_copy(
        update={"statements": [s for s in fact.statements if s not in earlier]}
    )
    ledger = bundle.ledger.model_copy(
        update={"facts": [trimmed if f.fact_id == fact.fact_id else f for f in bundle.ledger.facts]}
    )
    problems = check_calendar(bundle.model_copy(update={"ledger": ledger}))
    assert problems == [
        "steering-0302-time: calendar:steering-0302 shows 2026-03-02T10:00:00+00:00 from step 0,"
        " which no statement from it states"
    ]
