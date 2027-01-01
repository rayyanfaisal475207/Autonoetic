"""Versioned prompt files (REQ-4.22-14) and no secret in a prompt (REQ-4.22-07, TC-4.22-03).

MVP3 R1. The prompt wording lives in ``mvp1/prompts``; the manifest holds each file's hash and
each version's. A changed file stops the process at load; a version whose wording changed
fails CI against main's manifest.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from autonoetic_contracts.enums import DataClass

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.llm_gateway import (
    CallContext,
    Message,
    Outcome,
    PolicyBlockedError,
    RecordingAuditSink,
    UsageLog,
    build_gateway,
)
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.prompt_catalog import (
    catalog,
    changed_versions,
    check,
    deployment_details,
    manifest_digest,
)
from autonoetic.llm_gateway.prompts import (
    MANIFEST,
    PromptIntegrityError,
    digest,
    manifest,
    prompt_text,
    prompts_dir,
    read_file,
)

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def prompts_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "prompts"
    shutil.copytree(prompts_dir(), root)
    monkeypatch.setenv("AUTONOETIC_PROMPTS_DIR", str(root))
    manifest.cache_clear()
    yield root
    manifest.cache_clear()


def _cli(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "AUTONOETIC_PROMPTS_DIR": str(root)}
    return subprocess.run(  # noqa: S603 - this interpreter, fixed arguments
        [sys.executable, "-m", "autonoetic.llm_gateway.prompt_catalog", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_tc_4_22_14_the_shipped_manifest_is_current() -> None:
    assert (
        check(prompts_dir(), base=json.loads((prompts_dir() / MANIFEST).read_text("utf-8"))) == []
    )


def test_tc_4_22_14_every_recorded_prompt_id_has_versioned_files() -> None:
    from autonoetic.answers import evidence, generate, grounding
    from autonoetic.briefs import generate as brief_generate
    from autonoetic.briefs import judge, prompt
    from autonoetic.extraction import commitments, relations
    from autonoetic.extraction import prompt as extraction
    from autonoetic.plans import decompose

    ids = {
        extraction.PROMPT_ID,
        extraction.VALUE_PROMPT_ID,
        relations.RELATIONS_PROMPT_ID,
        commitments.COMMITMENTS_PROMPT_ID,
        generate.PROMPT_ID,
        evidence.JUDGE_PROMPT_ID,
        grounding.JUDGE_PROMPT_ID,
        prompt.BRIEF_PROMPT_ID,
        brief_generate.PROMPT_ID,
        judge.JUDGE_BRIEF_PROMPT_ID,
        decompose.PROMPT_ID,
    }
    versions = catalog()
    assert ids <= set(versions)
    for pid in ids:
        assert (prompts_dir() / pid).is_dir(), pid
    assert set(versions["grounded-answer"]) == set(generate.PROMPT_VERSIONS)
    assert set(versions["grounding-entailment"]) == set(grounding.JUDGE_PROMPT_VERSIONS)
    assert set(versions["memory-extraction"]) == set(extraction.PROMPT_VERSIONS)
    # Each version sends its own wording.
    rendered = {render() for render in versions["grounding-entailment"].values()}
    assert len(rendered) == len(grounding.JUDGE_PROMPT_VERSIONS)


def test_tc_4_22_14_the_code_sends_the_files_text() -> None:
    from autonoetic.answers.generate import SYSTEMS

    assert SYSTEMS["3"] == prompt_text("grounded-answer", "system-v3.txt")
    assert SYSTEMS["3"] == read_file("grounded-answer/system-v3.txt")
    assert not SYSTEMS["3"].endswith("\n")  # the file's final newline is not part of it


def test_tc_4_22_14_a_file_edited_without_the_manifest_does_not_load(prompts_copy: Path) -> None:
    target = prompts_copy / "grounded-answer" / "system-v2.txt"
    target.write_text(target.read_text("utf-8").replace("short claims", "brief claims"), "utf-8")
    with pytest.raises(PromptIntegrityError, match="needs a new version"):
        prompt_text("grounded-answer", "system-v2.txt")
    (prompts_copy / "grounded-answer" / "extra.txt").write_text("x\n", "utf-8")
    with pytest.raises(PromptIntegrityError, match="not in manifest.json"):
        prompt_text("grounded-answer", "extra.txt")
    assert "file hashes are not current" in " ".join(check(prompts_copy, base=None))


def test_tc_4_22_14_line_endings_do_not_change_a_hash(prompts_copy: Path) -> None:
    target = prompts_copy / "agent-guard" / "guard-v1.txt"
    text = target.read_bytes()
    target.write_bytes(text.replace(b"\n", b"\r\n"))
    assert prompt_text("agent-guard", "guard-v1.txt") == text.decode("utf-8").rstrip("\n")


def test_tc_4_22_14_ci_fails_a_wording_change_without_a_version_bump(prompts_copy: Path) -> None:
    main = json.loads((prompts_copy / MANIFEST).read_text("utf-8"))
    base = prompts_copy.parent / "main-manifest.json"
    base.write_text(json.dumps(main), "utf-8")
    target = prompts_copy / "grounded-answer" / "system-v2.txt"
    target.write_text(target.read_text("utf-8").replace("short claims", "brief claims"), "utf-8")

    # Regenerating the manifest is not enough: v2 is on main with other wording.
    assert _cli(prompts_copy, "write").returncode == 0
    result = _cli(prompts_copy, "check", "--base", str(base))
    assert result.returncode == 1
    assert "grounded-answer@2: its wording changed but its version did not" in result.stderr
    assert "grounded-answer@3" not in result.stderr  # v3 and v4 have their own files

    # Without main's manifest (a first run) only the files are checked.
    assert _cli(prompts_copy, "check").returncode == 0


def test_changed_versions_ignores_new_and_removed_versions() -> None:
    base = {"prompts": {"a": {"1": "x", "2": "y"}, "gone": {"1": "z"}}}
    current = {"prompts": {"a": {"1": "x", "2": "CHANGED", "3": "new"}}}
    assert changed_versions(base, current) == ["a@2"]


def test_the_deployment_record_holds_codes_only() -> None:
    data = manifest()
    details = deployment_details(data)
    assert details["manifest"] == manifest_digest(data) and len(details["manifest"]) == 64
    assert (
        "grounded-answer@2:" + data["prompts"]["grounded-answer"]["2"][:12] in details["versions"]
    )
    assert all(len(v) <= 128 for v in details["versions"])  # audit holds IDs and codes


# --- REQ-4.22-07, TC-4.22-03: no secret reaches a prompt -----------------------------------------


SECRET_FIELDS = [n for n, f in Settings.model_fields.items() if "SecretStr" in str(f.annotation)]


def _canary_settings() -> Settings:
    values = {name: f"canary-{name}-7f3a9c" for name in SECRET_FIELDS}
    return Settings(
        **values,
        database_url="postgresql+psycopg://autonoetic_api:canary-db-url-55aa@db:5432/autonoetic",
    )


def test_tc_4_22_03_every_secret_setting_is_known_to_the_gateway() -> None:
    settings = _canary_settings()
    secrets = settings.secret_values()
    for name in SECRET_FIELDS:
        assert f"canary-{name}-7f3a9c" in secrets, name
    assert "canary-db-url-55aa" in secrets
    assert Settings().secret_values() == [] or all(len(s) >= 8 for s in Settings().secret_values())


def test_tc_4_22_03_no_prompt_wording_holds_a_secret() -> None:
    secrets = _canary_settings().secret_values()
    for pid, versions in catalog().items():
        for version, render in versions.items():
            text = render()
            assert not any(s in text for s in secrets), f"{pid}@{version}"


def test_tc_4_22_03_a_real_answer_prompt_carries_no_secret() -> None:
    from autonoetic.answers.evidence import EvidencePackage
    from autonoetic.answers.generate import generate

    settings = _canary_settings()
    stub = StubAdapter()
    gateway = build_gateway(settings, clock=SimulatedClock(NOW), adapters={"stub": stub})
    ctx = CallContext.synthetic(purpose="answer", prompt_id="grounded-answer", prompt_version="2")
    generate(gateway, ctx, "When is the CS-401 midterm?", EvidencePackage(items=[]), time_point="t")
    sent = "\n".join(m.content for _, messages, _ in stub.requests for m in messages)
    assert sent and not any(s in sent for s in settings.secret_values())


def test_tc_4_22_03_the_gateway_refuses_a_prompt_that_carries_a_secret() -> None:
    settings = _canary_settings()
    stub, usage, audit = StubAdapter(), UsageLog(), RecordingAuditSink()
    gateway = build_gateway(
        settings, clock=SimulatedClock(NOW), adapters={"stub": stub}, usage=usage, audit=audit
    )
    leaked = f"my key is canary-llm_hosted_api_key-7f3a9c, {DataClass.SYNTHETIC}"
    ctx = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
    with pytest.raises(PolicyBlockedError, match="secret") as caught:
        gateway.generate(ctx, "answer", [Message("user", leaked)])
    assert caught.value.reason == "secret_in_prompt"
    with pytest.raises(PolicyBlockedError):
        gateway.embed(ctx, "embedding", ["canary-db-url-55aa"])
    assert stub.requests == []  # nothing was sent
    assert [r.outcome for r in usage.records] == [Outcome.BLOCKED, Outcome.BLOCKED]
    assert [r.reason for r in audit.records] == ["secret_in_prompt", "secret_in_prompt"]
    # The refusal never falls back and never counts against the model's circuit.
    assert all(s.failures == 0 for s in gateway.breakers.snapshot())
    assert digest("x") == digest("x")


# A made-up key, built at run time so no key-shaped literal is in the source (the secret
# scan) and with no real provider's prefix: 18 characters of letters and digits.
FAKE_KEY = "k" + "9Qz" * 5 + "x2"


@pytest.mark.parametrize(
    ("value", "guarded"),
    [
        ("postgres", False),  # a weak development password: a word
        ("autonoetic_api", True),  # 14 characters with a symbol
        ("passwordpassword", False),  # letters only, at any length
        ("s3cretpw", True),  # 8 characters, letters and digits
        ("abc-1234", True),
        ("1234567", False),  # too short
        ("12345678", False),  # 8 characters, one class
        ("123456789012", True),  # 12 characters
        ("correct horse battery", False),  # a phrase
        (FAKE_KEY, True),
        ("", False),
    ],
)
def test_tc_4_22_03_only_values_that_cannot_be_ordinary_text_are_guarded(
    value: str, guarded: bool
) -> None:
    from autonoetic.config.settings import guarded_secret

    assert guarded_secret(value) is guarded


def test_tc_4_22_03_a_weak_database_password_never_blocks_ordinary_text() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://postgres:postgres@db:5432/autonoetic",
        owner_database_url="postgresql+psycopg://postgres:postgres@db:5432/autonoetic",
        llm_hosted_api_key=FAKE_KEY,
    )
    assert "postgres" not in settings.secret_values()
    stub, usage = StubAdapter(), UsageLog()
    gateway = build_gateway(
        settings, clock=SimulatedClock(NOW), adapters={"stub": stub}, usage=usage
    )
    ctx = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
    text = "We moved the team's database to PostgreSQL; the postgres service runs on db-01."
    gateway.generate(ctx, "answer", [Message("user", text)])
    assert stub.requests and usage.records[-1].outcome is Outcome.OK

    # A real-looking key is still refused, wherever it sits in the text.
    with pytest.raises(PolicyBlockedError, match="secret"):
        gateway.generate(ctx, "answer", [Message("user", f"{text} key={FAKE_KEY}")])
    assert usage.records[-1].outcome is Outcome.BLOCKED
    assert usage.records[-1].reason == "secret_in_prompt"
