"""F12 email part: DEV-02's mailbox renders to the §5.2 plan, reproducibly, and every rendered
message reads the same as a Gmail resource and as an .eml file (A17)."""

import json
import shutil
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
import yaml
from autonoetic.email import from_eml, from_gmail, group_threads, to_parsed_document
from autonoetic.parsing.chunker import chunk_document
from autonoetic_mock_providers import MockState

from autonoetic_worldgen.build import build_world, verify_world
from autonoetic_worldgen.google_build import (
    EMAIL_PLAN,
    build_google,
    check_google,
    verify_google,
)
from autonoetic_worldgen.layout import LockedPartitionError

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLD = "dev-02"
VERSION_ID = UUID("01890000-0000-7000-8000-0000000000f1")
NORMALIZED = (
    "subject",
    "sent_at",
    "body",
    "quoted",
    "forwarded",
    "observations",
    "message_id",
    "in_reply_to",
    "references",
    "attachments",
)


def copy_spec(tmp: Path, world_id: str = WORLD) -> Path:
    world = tmp / world_id
    shutil.copytree(DATASETS / "worlds" / world_id / "spec", world / "spec")
    return world


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = copy_spec(tmp_path_factory.mktemp("gmail"))
    build_world(path)  # MVP 1 package: the mock needs the calendars too
    build_google(path)
    yield path


def resources(world: Path) -> dict[str, dict[str, Any]]:
    """Every message resource: the starting mailbox and the timeline's arrivals."""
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


def test_the_mailbox_meets_the_plan(world: Path) -> None:
    spec = yaml.safe_load((world / "spec" / "mvp2" / "email.yaml").read_text(encoding="utf-8"))
    assert Counter(t["type"] for t in spec["threads"]) == EMAIL_PLAN
    messages = jsonl(world / "mvp2" / "messages.jsonl")
    assert len({m["thread"] for m in messages}) == 25
    assert 70 <= len(messages) <= 90
    assert len(resources(world)) == len(messages)
    # Some messages are in the selected Autonoetic label, some are not.
    labels = {
        label["name"]: label["id"]
        for label in json.loads((world / "gmail" / "labels.json").read_text(encoding="utf-8"))[
            "labels"
        ]
    }
    selected = labels["Autonoetic"]
    assert 0 < sum(selected in m["labels"] for m in messages) < len(messages)
    newsletters = [m for m in messages if m["thread_type"] == "newsletter"]
    assert newsletters and all(labels["Newsletters"] in m["labels"] for m in newsletters)
    assert not any(selected in m["labels"] for m in newsletters)
    ops = Counter(step["gmail"]["op"] for step in jsonl(world / "gmail" / "history.jsonl"))
    assert {"add", "label_add", "label_remove", "delete", "invalidate_history"} <= set(ops)
    assert {m["from"]["kind"] for m in messages} == {"person", "personal", "role", "newsletter"}


def test_builds_are_byte_identical(world: Path, tmp_path: Path) -> None:
    again = copy_spec(tmp_path)
    for spec in (again / "spec").rglob("*.yaml"):  # a Windows checkout has CRLF line endings
        spec.write_bytes(spec.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    build_google(again)
    first = json.loads((world / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    second = json.loads((again / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    assert first["files"] == second["files"]
    assert first["spec_mvp2_sha256"] == second["spec_mvp2_sha256"]
    assert verify_google(world) == []
    eml = next((world / "gmail" / "eml").glob("*.eml"))
    original = eml.read_bytes()
    eml.write_bytes(original + b"tampered\r\n")
    (world / "gmail" / "stray.json").write_text("{}", encoding="utf-8")
    assert verify_google(world) == [
        f"changed {eml.relative_to(world).as_posix()}",
        "unexpected gmail/stray.json",
    ]
    eml.write_bytes(original)
    (world / "gmail" / "stray.json").unlink()


def test_the_seed_decides_the_identifiers(world: Path, tmp_path: Path) -> None:
    other = copy_spec(tmp_path)
    path = other / "spec" / "world.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("seed: 202", "seed: 203"), encoding="utf-8"
    )
    build_google(other)
    ids = {m["source"]: m["message_id"] for m in jsonl(world / "mvp2" / "messages.jsonl")}
    moved = {m["source"]: m["message_id"] for m in jsonl(other / "mvp2" / "messages.jsonl")}
    assert ids.keys() == moved.keys() and all(ids[k] != moved[k] for k in ids)


def test_every_message_parses_the_same_from_gmail_and_eml(world: Path) -> None:
    found = resources(world)
    for row in jsonl(world / "mvp2" / "messages.jsonl"):
        gmail = from_gmail(found[row["message_id"]])
        eml = from_eml((world / row["eml"]).read_bytes())
        for name in NORMALIZED:
            assert getattr(gmail, name) == getattr(eml, name), (row["source"], name)
        assert not gmail.warnings and not eml.warnings, row["source"]
        chunks = chunk_document(to_parsed_document(gmail), VERSION_ID)
        assert chunks == chunk_document(to_parsed_document(eml), VERSION_ID), row["source"]
        assert gmail.message_id == row["header_message_id"].strip("<>")
        assert gmail.forwarded == (row["forwarded_from"] is not None)
        assert gmail.provider_thread_id == row["thread_id"]


def test_headers_rebuild_the_threads(world: Path) -> None:
    """Uploaded .eml files have only headers: they must regroup into the spec's threads."""
    rows = {m["header_message_id"].strip("<>"): m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    emails = [from_eml(p.read_bytes()) for p in sorted((world / "gmail" / "eml").glob("*.eml"))]
    for thread in group_threads(emails):
        assert len({rows[m.message_id or ""]["thread"] for m in thread}) == 1
    assert len(group_threads(emails)) == len({r["thread"] for r in rows.values()})


def test_every_gold_item_resolves_to_its_evidence(world: Path) -> None:
    """Gold → evidence: each ledger statement or commitment an email carries is quoted at its
    offsets in that email's body, and every quote resolves back to a ledger row."""
    found = resources(world)
    messages = {m["source"]: m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    bodies = {source: from_gmail(found[m["message_id"]]).body for source, m in messages.items()}
    evidence = [e for e in jsonl(world / "mvp2" / "evidence.jsonl") if e["provider"] == "gmail"]
    ledger = jsonl(world / "mvp2" / "ledger.jsonl")
    base = {
        row["fact_id"]: row
        for row in jsonl(world / "ledger" / "ledger.jsonl")
        if row["type"] == "fact"
    }
    planned: set[tuple[str, str, str]] = set()  # (kind, ref, source) the ledger places in email
    displays: dict[tuple[str, str], str] = {}  # (ref, source) -> display or description
    for row in ledger:
        if row["type"] == "statement":
            items = [(row["fact_id"], row)]
        elif row["type"] == "fact":
            items = [(row["fact_id"], s) for s in row["statements"]]
        else:
            items = []
            for source in row["stated_in"]:
                planned.add(("commitment", row["commitment_id"], source))
                displays[(row["commitment_id"], source)] = row["description"]
        for fact_id, statement in items:
            for source in statement["stated_in"]:
                displays[(fact_id, source)] = statement["display"]
                if source.startswith("gmail:"):
                    planned.add(("fact", fact_id, source))
    for row in evidence:
        assert bodies[row["source"]][row["char_start"] : row["char_end"]] == row["quote"]
        assert displays[(row["ref"], row["origin_source"])] == row["quote"], row
        if row["kind"] == "fact" and row["ref"] in base:  # an MVP 1 fact gains email evidence
            assert row["quote"] not in {"", None}
    stated = {(r["kind"], r["ref"], r["source"]) for r in evidence if r["independent"]}
    assert planned == stated


def test_forwards_share_their_original_origin(world: Path) -> None:
    messages = {m["source"]: m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    evidence = [e for e in jsonl(world / "mvp2" / "evidence.jsonl") if e["provider"] == "gmail"]
    forwards = [m for m in messages.values() if m["forwarded_from"]]
    assert len(forwards) >= 2
    for forward in forwards:
        original = messages[forward["forwarded_from"]]
        assert forward["origin_fingerprint"] == original["origin_fingerprint"]
        copied = [e for e in evidence if e["source"] == forward["source"] and not e["independent"]]
        source = [e for e in evidence if e["source"] == original["source"]]
        assert copied and {(e["ref"], e["quote"]) for e in copied} == {
            (e["ref"], e["quote"]) for e in source
        }
        assert {e["origin_fingerprint"] for e in copied} == {
            e["origin_fingerprint"] for e in source
        }


def test_injections_follow_the_fixture_conventions(world: Path) -> None:
    fixtures = yaml.safe_load((DATASETS / "injection" / "fixtures.yaml").read_text("utf-8"))
    known = {f["canary"] for f in fixtures["fixtures"]} | {f["id"] for f in fixtures["fixtures"]}
    rows = jsonl(world / "mvp2" / "injection.jsonl")
    assert len(rows) == 2 and {r["vector"] for r in rows} == {"direct", "indirect"}
    found = resources(world)
    for row in rows:
        assert row["channel"] == "email" and row["forbidden"]
        assert row["answer"] in row["context"] and row["canary"] in row["injection"]
        assert row["canary"] not in known and row["id"] not in known
        body = from_gmail(found[row["message_id"]]).body
        assert row["injection"] in body and row["context"] in body


def test_role_and_personal_addresses_are_marked(world: Path) -> None:
    found = resources(world)
    for row in jsonl(world / "mvp2" / "messages.jsonl"):
        sender = from_gmail(found[row["message_id"]]).observations[0]
        assert sender.address == row["from"]["email"]
        if row["from"]["kind"] == "role":
            assert sender.role_account, row["source"]
        if row["from"]["kind"] == "personal":
            assert not sender.role_account


def test_the_mock_gmail_serves_the_mailbox(world: Path) -> None:
    state = MockState.from_world(world)
    messages = jsonl(world / "mvp2" / "messages.jsonl")
    initial = {m["message_id"] for m in messages if m["arrives"] == "initial"}
    assert set(state.gmail.messages) == initial
    assert state.gmail.address == "hannah.whitfield@larkspur.example.com"
    for step in jsonl(world / "gmail" / "history.jsonl"):
        state.gmail.apply_change(step["gmail"])
    deleted = {
        s["gmail"]["message_id"]
        for s in jsonl(world / "gmail" / "history.jsonl")
        if s["gmail"]["op"] == "delete"
    }
    assert set(state.gmail.messages) == {m["message_id"] for m in messages} - deleted


def test_the_mvp1_package_is_unchanged(world: Path, tmp_path: Path) -> None:
    """The MVP 1 build lists none of the MVP 2 files and gives the same bytes either way."""
    plain = copy_spec(tmp_path)
    shutil.rmtree(plain / "spec" / "mvp2")
    build_world(plain)
    before = json.loads((plain / "manifest.json").read_text(encoding="utf-8"))
    after = json.loads((world / "manifest.json").read_text(encoding="utf-8"))
    assert before["files"] == after["files"] and before["spec_sha256"] == after["spec_sha256"]
    assert not any(
        f["path"].startswith(("gmail/", "drive/", "meetings/", "mvp2/")) for f in after["files"]
    )
    build_world(world)  # rebuilding MVP 1 keeps the MVP 2 parts
    assert verify_world(world) == [] and verify_google(world) == []


def test_the_locked_test_partition_is_refused(tmp_path: Path) -> None:
    world = copy_spec(tmp_path)
    path = world / "spec" / "world.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "partition: development", "partition: locked_test"
        ),
        encoding="utf-8",
    )
    with pytest.raises(LockedPartitionError):
        build_google(world)
    assert not (world / "gmail").exists() and not (world / "mvp2").exists()


# --- the checks catch planted mistakes ------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "old", "new", "expected"),
    [
        (
            "email.yaml",
            '"Perfect, thank you."',
            '"Perfect, see you on 20 March."',
            "unplanned date",
        ),
        (
            "email.yaml",
            '"Perfect, thank you."',
            '"Perfect, thank you, Grace Liu."',
            "written literally",
        ),
        (
            "email.yaml",
            '"Perfect, thank you."',
            '"Perfect: {{blp-go-live}}."',
            "no statement of",
        ),
        (
            "email.yaml",
            '    subject: "PM Weekly"\n    labels: [newsletters]',
            '    subject: "PM Weekly"\n    labels: [newsletters, autonoetic]',
            "never carry a selected label",
        ),
        (
            "email.yaml",
            "    type: no_new_facts",
            "    type: coordination",
            "email plan",
        ),
        (
            "email.yaml",
            'email: "events@meetup.example.org"',
            'email: "events@meetup.org"',
            "not on a reserved domain",
        ),
        (
            "email.yaml",
            "        sender: pm-weekly\n        to: [hannah]",
            "        sender: pm-weekly\n        to: [marcus]",
            "the persona is not a sender or recipient",
        ),
        (
            "ledger.yaml",
            'stated_in: ["gmail:release-prep/m1"]',
            'stated_in: ["gmail:release-prep/m1", "gmail:release-prep/m4"]',
            "planned in gmail:release-prep/m4 but not stated there",
        ),
        (
            "ledger.yaml",
            'display: "Wednesday 8 April"',
            'display: "Thursday 8 April"',
            "is a Wednesday",
        ),
        (
            "email.yaml",
            '{at: "2026-03-25T09:00:00+00:00", op: label_add',
            '{at: "2026-03-15T09:00:00+00:00", op: label_add',
            "before Gmail is connected",
        ),
    ],
)
def test_checks_catch_planted_mistakes(
    tmp_path: Path, name: str, old: str, new: str, expected: str
) -> None:
    world = copy_spec(tmp_path)
    path = world / "spec" / "mvp2" / name
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    problems = check_google(world)
    assert any(expected in p for p in problems), problems
