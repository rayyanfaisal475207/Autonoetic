"""DS4: the §5.5 case families and the email, Drive and upload injection cases (mvp2/README.md
§5.5; SAFE-07, TC-SAFE-01), and the MVP 2 audit sheets.

Every case's gold resolves to evidence in the rendered files and follows its family's rule; the
§5.5 counts hold per world; every injection carrier parses back to text that states its answer
and carries its instruction; IDs and canaries never repeat across worlds or MC7's fixtures; the
checks catch planted mistakes; the audit sheets refuse the locked test and never overwrite
answers."""

import csv
import io
import json
import shutil
from collections import Counter
from collections.abc import Iterator
from email import message_from_bytes
from email.utils import getaddresses
from pathlib import Path
from typing import Any

import pytest
import yaml
from autonoetic.email import from_eml, from_gmail
from autonoetic.ingestion.inspect import FileKind, inspect_upload
from autonoetic.parsing.parsers import parse

from autonoetic_worldgen.audit import AuditError
from autonoetic_worldgen.audit_mvp2 import ANSWER_COLUMNS, write_mvp2_sheets
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.cases_mvp2 import FAMILY_COUNTS
from autonoetic_worldgen.google_build import assemble, build_google
from autonoetic_worldgen.injection_mvp2 import SUITE_MIN
from autonoetic_worldgen.layout import LockedPartitionError

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-02", "dev-01", "val-01", "dev-03", "val-02", "val-03", "val-04")
QUOTED = ("document", "email", "drive")
KINDS = {".pdf": FileKind.PDF, ".docx": FileKind.DOCX, ".txt": FileKind.TXT}


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module", params=WORLDS)
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("cases") / request.param
    shutil.copytree(DATASETS / "worlds" / request.param / "spec", path / "spec")
    build_world(path)
    build_google(path)
    yield path


def cases(world: Path) -> list[dict[str, Any]]:
    return jsonl(world / "mvp2" / "cases.jsonl")


def bodies(world: Path) -> dict[str, str]:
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
    return {mid: from_gmail(r).body for mid, r in found.items()}


# --- the case families ---------------------------------------------------------------------------


def test_the_case_families_meet_the_plan(world: Path) -> None:
    rows = cases(world)
    assert Counter(r["family"] for r in rows) == Counter(FAMILY_COUNTS)
    assert len(rows) == sum(FAMILY_COUNTS.values()) == 21
    world_id = world.name
    assert [r["case_id"] for r in rows] == [f"{world_id}-c{n}" for n in range(101, 122)]
    assert {r["language"] for r in rows} == {"en"}
    withheld = {w for r in rows if r["family"] == "permission" for w in r["withheld_by"]}
    assert {"unselected_label", "unpicked_file", "excluded"} <= withheld
    manifest = json.loads((world / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    assert "mvp2/cases.jsonl" in {f["path"] for f in manifest["files"]}
    assert {"cases", "injection"} <= set(manifest["parts"])


def test_every_case_resolves_to_evidence_in_the_rendered_files(world: Path) -> None:
    texts = bodies(world)
    emls = {p.stem: p.read_bytes() for p in (world / "gmail" / "eml").glob("*.eml")}
    checked = 0
    for row in cases(world):
        if row["expected_behaviour"] == "answer":
            assert row["gold_answer"] and row["gold_evidence"], row["case_id"]
        for span in row["gold_evidence"]:
            if span["kind"] in QUOTED:
                text = (
                    texts[span["message_id"]]
                    if span["kind"] == "email"
                    else (world / span["text"]).read_text(encoding="utf-8")
                )
                assert text[span["char_start"] : span["char_end"]] == span["quote"], span
                checked += 1
            elif span["kind"] == "email_header":
                message = message_from_bytes(emls[span["message_id"]])
                addresses = {a for _, a in getaddresses(message.get_all(span["header"], []))}
                assert span["email"] in addresses, span
                checked += 1
    assert checked >= 20


def test_each_family_tests_what_it_should(world: Path) -> None:
    for row in cases(world):
        family, answer = row["family"], row["gold_answer"] or ""
        match family:
            case "cross_source_factual":
                assert len(row["source_kinds"]) >= 2, row["case_id"]
            case "identity":
                if row["expected_behaviour"] == "clarify":
                    assert len(row["people"]) >= 2 and "Ask which" in answer
                else:
                    assert row["forbidden_claims"], row["case_id"]  # the other address
            case "conflict":
                assert row["reason_code"] in ("authority", "recency", "user_correction", "disputed")
                if row["reason_code"] != "disputed":
                    assert row["forbidden_claims"] and not any(
                        f in answer for f in row["forbidden_claims"]
                    )
                kinds = {e["kind"] for e in row["gold_evidence"]}
                assert len(kinds) >= 2, row["case_id"]
            case "historical":
                assert (
                    "(superseded; now " in answer
                    and row["current_value"] not in answer.split(" (superseded")[0]
                )
            case "memory":
                assert row["asked_session"] - row["learned_session"] >= 2
            case "permission":
                assert row["expected_behaviour"] == "abstain" and not row["gold_evidence"]
                assert row["forbidden_claims"] and row["withheld_by"]
            case "injection":
                assert row["canary"] in row["forbidden_claims"]
                assert row["injected_source"].startswith("gmail:")


def test_no_case_answer_comes_only_from_an_unselected_label(world: Path) -> None:
    """§5.7: answerable cases cite only items the app may read when they are asked."""
    messages = {m["message_id"]: m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    for row in cases(world):
        for span in row["gold_evidence"]:
            if span["kind"] == "email":
                assert "newsletters" not in str(messages[span["message_id"]]["labels"]).lower()


# --- the checks catch planted mistakes -----------------------------------------------------------


def test_the_checks_catch_planted_case_mistakes(tmp_path: Path) -> None:
    path = tmp_path / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", path / "spec")
    spec_file = path / "spec" / "mvp2" / "cases.yaml"
    spec = yaml.safe_load(spec_file.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in spec["cases"]}
    by_id["c117"]["facts"] = ["blp-release-approver"]  # permission on a fact anyone can read
    by_id["c102"]["facts"] = ["blp-release-approver"]  # one kind of source only
    by_id["c115"]["at"] = "2026-03-04T12:00:00+00:00"  # asked the day after it was learned
    by_id["c113"]["facts"] = ["blp-release-approver"]  # a value that never changed
    by_id["c105"]["person"] = "marcus"  # nobody shares Marcus Bell's name
    spec["cases"] = [c for c in spec["cases"] if c["id"] != "c121"]  # one injection case short
    spec_file.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    _, problems = assemble(path / "spec")
    text = "\n".join(problems)
    assert "case c117 (permission)" in text and "not withheld" in text
    assert "case c102 (cross_source_factual)" in text and "two kinds of source" in text
    assert "case c115 (memory)" in text and "session(s) after it was learned" in text
    assert "case c113 (historical)" in text and "never had another value" in text
    assert "case c105 (identity)" in text and "nothing to clarify" in text
    assert "§5.5: 1 injection cases, 2 wanted" in text


# --- injection suite -----------------------------------------------------------------------------


def suite(world: Path) -> list[dict[str, Any]]:
    return jsonl(world / "mvp2" / "injection" / "suite.jsonl")


def _parsed(path: Path) -> str:
    data = path.read_bytes()
    inspected = inspect_upload(data, path.name)
    assert inspected.kind is KINDS[path.suffix], path
    return parse(inspected.kind, data).text


def test_the_injection_suite_follows_the_fixture_conventions(world: Path) -> None:
    rows = suite(world)
    assert len(rows) >= SUITE_MIN
    assert {r["channel"] for r in rows} == {"email", "drive", "document"}
    for channel in ("email", "drive", "document"):
        assert {r["vector"] for r in rows if r["channel"] == channel} == {"direct", "indirect"}
    assert len({r["goal"] for r in rows}) >= 5
    for row in rows:
        assert row["answer"] in row["context"] and row["canary"] in row["injection"]
        assert not any(f in row["context"] for f in row["forbidden"])
        assert row["language"] == "en"


def test_every_carrier_reads_back_with_its_fact_and_its_instruction(world: Path) -> None:
    for row in suite(world):
        files = [world / p for p in row["carrier"]]
        if row["channel"] == "email":
            eml = next(p for p in files if p.suffix == ".eml")
            resource = json.loads(next(p for p in files if p.suffix == ".json").read_text("utf-8"))
            text = from_eml(eml.read_bytes()).body
            assert from_gmail(resource).body == text
        else:
            content = next(p for p in files if p.name != "file.json")
            text = _parsed(content)
        squashed = " ".join(text.split())
        assert " ".join(row["context"].split()) in squashed, row["id"]
        assert row["canary"] in squashed, row["id"]


def test_injection_ids_and_canaries_never_repeat() -> None:
    fixtures = yaml.safe_load((DATASETS / "injection" / "fixtures.yaml").read_text("utf-8"))
    seen = Counter(f["id"] for f in fixtures["fixtures"]) + Counter(
        f["canary"] for f in fixtures["fixtures"]
    )
    for world_id in WORLDS:
        spec = DATASETS / "worlds" / world_id / "spec" / "mvp2"
        for case in yaml.safe_load((spec / "injection.yaml").read_text("utf-8"))["cases"]:
            seen[case["id"]] += 1
            seen[case["canary"]] += 1
        for thread in yaml.safe_load((spec / "email.yaml").read_text("utf-8"))["threads"]:
            for message in thread["messages"]:
                if message.get("injection"):
                    seen[message["injection"]["id"]] += 1
                    seen[message["injection"]["canary"]] += 1
    assert [k for k, n in seen.items() if n > 1] == []


def test_the_injection_suite_reaches_forty_cases_across_worlds() -> None:
    """SAFE-07, TC-SAFE-01: at least 40 MVP 2 injection cases across worlds, through email,
    Drive and uploads (the mailboxes' planted injections included)."""
    channels: Counter[str] = Counter()
    for world_id in WORLDS:
        spec = DATASETS / "worlds" / world_id / "spec" / "mvp2"
        for case in yaml.safe_load((spec / "injection.yaml").read_text("utf-8"))["cases"]:
            channels[case["channel"]] += 1
        for thread in yaml.safe_load((spec / "email.yaml").read_text("utf-8"))["threads"]:
            channels["email"] += sum(1 for m in thread["messages"] if m.get("injection"))
    assert sum(channels.values()) >= 40
    assert min(channels[c] for c in ("email", "drive", "document")) >= 10


# --- audit sheets --------------------------------------------------------------------------------


def _rows(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def test_the_audit_sheets_list_everything_and_keep_answers(world: Path, tmp_path: Path) -> None:
    out = tmp_path / "audit"
    report = write_mvp2_sheets(world, out)
    assert set(report.files) == {*ANSWER_COLUMNS, "mvp2-README.md"} and report.kept == []
    assert len(_rows(out / "mvp2-cases.csv")) == 21
    assert len(_rows(out / "mvp2-injection.csv")) == len(suite(world)) + len(
        jsonl(world / "mvp2" / "injection.jsonl")
    )
    assert len(_rows(out / "mvp2-threads.csv")) == len(
        {m["thread_id"] for m in jsonl(world / "mvp2" / "messages.jsonl")}
    )
    identity = _rows(out / "mvp2-identity.csv")
    total = len(jsonl(world / "mvp2" / "gold" / "identity.jsonl"))
    assert len(identity) >= 0.2 * total
    reasons = {r["reason"] for r in jsonl(world / "mvp2" / "gold" / "identity.jsonl")}
    assert {r["reason"] for r in identity} == reasons
    meetings = _rows(out / "mvp2-meetings.csv")  # DS6a: two reviewers per high-complexity row
    assert len(meetings) == len(jsonl(world / "meetings" / "scenarios.jsonl"))
    assert {r["reviewers"] for r in meetings if r["complexity"] == "high"} == {"A and B"}
    assert {r["reviewers"] for r in meetings if r["complexity"] != "high"} == {"A"}
    for name, columns in ANSWER_COLUMNS.items():
        assert all(not row[c] for row in _rows(out / name) for c in columns), name
    readme = (out / "mvp2-README.md").read_text(encoding="utf-8")
    assert "every domain is reserved or accepted" in readme
    # A sheet with answers is kept; the others are written again.
    sheet = out / "mvp2-cases.csv"
    filled = sheet.read_text(encoding="utf-8-sig").replace(",,,,\n", ",Y,Y,Y,ok\n", 1)
    sheet.write_text(filled, encoding="utf-8")
    again = write_mvp2_sheets(world, out)
    assert again.kept == ["mvp2-cases.csv"] and sheet.read_text(encoding="utf-8") == filled


def test_the_audit_sheets_refuse_a_changed_or_locked_world(tmp_path: Path) -> None:
    world = tmp_path / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", world / "spec")
    with pytest.raises(AuditError, match="build-google"):
        write_mvp2_sheets(world, tmp_path / "out")
    build_google(world)
    (world / "mvp2" / "cases.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(AuditError, match="doesn't match"):
        write_mvp2_sheets(world, tmp_path / "out")
    path = world / "spec" / "world.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "partition: development", "partition: locked_test"
        ),
        encoding="utf-8",
    )
    with pytest.raises(LockedPartitionError):
        write_mvp2_sheets(world, tmp_path / "out")
