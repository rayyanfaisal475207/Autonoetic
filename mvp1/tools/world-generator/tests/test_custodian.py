"""custodian-build: the custodian's private build of a locked-test world (DS4, 2026-12-14).

Every locked world here is a throwaway: a copy of DEV-01's spec relabelled ``test-01`` /
``locked_test`` in a temporary folder. Nothing is written inside the repository.
"""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from autonoetic_worldgen import custodian
from autonoetic_worldgen.__main__ import main as worldgen_main
from autonoetic_worldgen.build import build_world, check_world
from autonoetic_worldgen.coverage import check_coverage
from autonoetic_worldgen.custodian import archive_world, refusal_for
from autonoetic_worldgen.google_build import build_google, refuse_locked
from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.seeding import SeedingRefusedError, make_plan
from autonoetic_worldgen.spec import custodian_mode, load_spec

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
SOURCE = DATASETS / "worlds" / "dev-01" / "spec"
# What the terminal may show: the world ID, counts, pass or fail, hashes and the report's path.
ALLOWED_LINE = re.compile(
    r"^test-01: ("
    r"generator \S+ at \S+( \S+)?"
    r"|check ok"
    r"|build ok: [\d\w ,]+"
    r"|coverage ok: \d+ flag\(s\) reviewed as not facts"
    r"|build-google ok: [\d\w ,]+"
    r"|sha256 (mvp2/)?manifest\.json [0-9a-f]{64}"
    r"|[\w-]+: FAILED, \d+ problem\(s\)"
    r"|(PASS|FAIL); details in .+custodian-report\.txt"
    r")$"
)


def locked_spec(tmp: Path) -> Path:
    """DEV-01's spec, relabelled as a locked-test world, outside the repository."""
    spec = tmp / "private" / "spec"
    shutil.copytree(SOURCE, spec)
    path = spec / "world.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("world_id: dev-01", "world_id: test-01")
    text = text.replace("partition: development", "partition: locked_test")
    path.write_text(text, encoding="utf-8")
    return spec


def spec_strings(spec: Path) -> set[str]:
    """Every text value of the spec long enough to be content (names, titles, sentences)."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif (
            isinstance(value, str)
            and len(value) >= 8
            and value != "test-01"
            and not re.fullmatch(r"[a-z_]+", value)  # vocabulary (kind: document), not content
        ):
            found.add(value)

    for path in spec.rglob("*.yaml"):
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    return found


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("custodian")
    spec = locked_spec(tmp)
    out = tmp / "out"
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = worldgen_main(
            ["custodian-build", str(spec), "--out", str(out), "--custodian", "--google"]
        )
    return {
        "code": code,
        "stdout": stdout.getvalue(),
        "stderr": stderr.getvalue(),
        "spec": spec,
        "world": out / "test-01",
    }


# --- the build ------------------------------------------------------------------------------


def test_the_custodian_builds_a_locked_world_through_the_whole_pipeline(
    built: dict[str, Any],
) -> None:
    assert built["code"] == 0, built["stdout"]
    world = built["world"]
    manifest = json.loads((world / "manifest.json").read_text(encoding="utf-8"))
    mvp2 = json.loads((world / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["partition"] == "locked_test" and manifest["world_id"] == "test-01"
    assert mvp2["partition"] == "locked_test"
    assert (world / "custodian-report.txt").read_text(encoding="utf-8") == "No problems.\n"
    lines = built["stdout"].splitlines()
    assert any(line.startswith("test-01: build-google ok") for line in lines)
    assert sum("sha256" in line for line in lines) == 2
    assert not (DATASETS / "worlds" / "test-01").exists()  # nothing in the repository


def test_only_ids_counts_and_hashes_reach_the_terminal(built: dict[str, Any]) -> None:
    printed = built["stdout"] + built["stderr"]
    assert built["stderr"] == ""
    for line in built["stdout"].splitlines():
        assert ALLOWED_LINE.match(line), line
    leaked = [s for s in spec_strings(built["spec"]) if s in printed]
    assert leaked == []


def test_the_build_matches_an_ordinary_build_of_the_same_spec(
    built: dict[str, Any], tmp_path: Path
) -> None:
    """Same generator, same pipeline: the files equal DEV-01's apart from the labels."""
    ordinary = tmp_path / "dev-01"
    shutil.copytree(SOURCE, ordinary / "spec")
    build_world(ordinary)
    ours = json.loads((built["world"] / "manifest.json").read_text(encoding="utf-8"))
    theirs = json.loads((ordinary / "manifest.json").read_text(encoding="utf-8"))
    assert ours["generator"]["version"] == theirs["generator"]["version"]

    def paths(manifest: dict[str, Any]) -> set[str]:
        files = manifest["files"]
        return set(files) if isinstance(files, dict) else {f["path"] for f in files}

    assert paths(ours) == paths(theirs)


def test_a_failing_check_goes_to_the_private_report_only(tmp_path: Path) -> None:
    spec = locked_spec(tmp_path)
    documents = spec / "documents.yaml"
    documents.write_text(
        documents.read_text(encoding="utf-8").replace("{{", "{{zz_missing_fact_", 1),
        encoding="utf-8",
    )
    stdout = subprocess_run(spec, tmp_path / "out")
    assert stdout.returncode == 1
    assert "zz_missing_fact_" not in stdout.stdout + stdout.stderr
    assert re.search(r"test-01: check: FAILED, \d+ problem\(s\)", stdout.stdout)
    report = (tmp_path / "out" / "test-01" / "custodian-report.txt").read_text(encoding="utf-8")
    assert "zz_missing_fact_" in report


def subprocess_run(spec: Path, out: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    """The real command line, as the custodian runs it."""
    return subprocess.run(  # noqa: S603 - the test's own interpreter and arguments
        [sys.executable, "-m", "autonoetic_worldgen", "custodian-build", str(spec)]
        + ["--out", str(out), "--custodian", *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


# --- refusals -------------------------------------------------------------------------------


def run(*argv: str) -> int:
    return worldgen_main(["custodian-build", *argv])


def test_without_the_custodian_flag_nothing_happens(tmp_path: Path) -> None:
    spec = locked_spec(tmp_path)
    assert run(str(spec), "--out", str(tmp_path / "out")) == 2
    assert not (tmp_path / "out").exists()


def test_only_locked_test_worlds_are_built_here(tmp_path: Path) -> None:
    spec = tmp_path / "private" / "spec"
    shutil.copytree(SOURCE, spec)  # still partition: development
    assert run(str(spec), "--out", str(tmp_path / "out"), "--custodian") == 2
    assert not (tmp_path / "out").exists()


def test_a_world_inside_the_repository_is_refused(tmp_path: Path) -> None:
    inside = DATASETS / "worlds" / "custodian-test-never-created"
    spec = locked_spec(tmp_path)
    assert run(str(spec), "--out", str(inside), "--custodian") == 2
    assert not inside.exists()
    reason = refusal_for(SOURCE) or ""
    assert "git work tree" in reason or "DVC project" in reason
    assert run(str(SOURCE), "--out", str(tmp_path / "out"), "--custodian") == 2


@pytest.mark.parametrize("folder", ["My Drive", "Shared drives", "Google Drive"])
def test_a_google_drive_folder_is_refused(tmp_path: Path, folder: str) -> None:
    spec = locked_spec(tmp_path)
    out = tmp_path / folder / "locked"
    assert run(str(spec), "--out", str(out), "--custodian") == 2
    assert not out.exists()
    assert "Google Drive" in (refusal_for(out) or "")


def test_dvc_projects_caches_and_remotes_are_refused(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / ".dvc").mkdir(parents=True)
    remote = tmp_path / "remote"
    (remote / "files" / "md5").mkdir(parents=True)
    assert "DVC project" in (refusal_for(project / "out") or "")
    assert "DVC cache or remote" in (refusal_for(remote / "out") or "")
    spec = locked_spec(tmp_path)
    assert run(str(spec), "--out", str(remote / "out"), "--custodian") == 2
    assert not (remote / "out").exists()


def test_an_existing_world_folder_is_never_overwritten(tmp_path: Path) -> None:
    spec = locked_spec(tmp_path)
    (tmp_path / "out" / "test-01").mkdir(parents=True)
    assert run(str(spec), "--out", str(tmp_path / "out"), "--custodian") == 2


def test_every_other_command_still_refuses_a_locked_world(tmp_path: Path) -> None:
    world = locked_spec(tmp_path).parent
    with pytest.raises(ValidationError, match="locked-test"):
        check_world(world / "spec")
    with pytest.raises(ValidationError, match="locked-test"):
        build_world(world)
    with pytest.raises(LockedPartitionError):
        build_google(world)
    with pytest.raises(LockedPartitionError):
        check_coverage(world)
    with pytest.raises(SeedingRefusedError, match="locked_test"):
        make_plan(world)  # the seeding tool
    for command in ("build-google", "check-google", "coverage", "audit-sheets"):
        assert worldgen_main([command, str(world)]) == 2
    assert not (world / "manifest.json").exists() and not (world / "gmail").exists()


def test_custodian_mode_ends_with_the_build_and_never_opens_seeding(tmp_path: Path) -> None:
    world = locked_spec(tmp_path).parent
    with custodian_mode():
        assert load_spec(world / "spec").world.partition.value == "locked_test"
        with pytest.raises(LockedPartitionError):
            refuse_locked(world)  # the seeding tool's guard stays strict
    with pytest.raises(ValidationError, match="locked-test"):
        load_spec(world / "spec")


# --- the archive ----------------------------------------------------------------------------


def test_the_archive_is_encrypted_and_the_plaintext_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = tmp_path / "test-01"
    (world / "spec").mkdir(parents=True)
    (world / "spec" / "world.yaml").write_text("world_id: test-01\n", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_7z(command: list[str], check: bool) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        Path(command[-2]).write_bytes(b"7z-archive")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake_7z)
    target = archive_world(world, Path("7z"))
    assert target == tmp_path / "test-01.7z" and target.read_bytes() == b"7z-archive"
    assert not world.exists()
    command = calls[0]
    assert {"a", "-t7z", "-mhe=on", "-p", "-bsp0"} <= set(command)
    assert [c for c in command if c.startswith("-p")] == ["-p"]  # 7-Zip asks; no password here


def test_a_failed_archive_keeps_the_plaintext(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = tmp_path / "test-01"
    world.mkdir()
    monkeypatch.setattr(
        subprocess, "run", lambda command, check: subprocess.CompletedProcess(command, 2)
    )
    with pytest.raises(RuntimeError, match="plaintext folder was kept"):
        archive_world(world, Path("7z"))
    assert world.exists()


def test_archive_without_7zip_is_refused_before_building(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(custodian, "find_7z", lambda: None)
    spec = locked_spec(tmp_path)
    assert run(str(spec), "--out", str(tmp_path / "out"), "--custodian", "--archive") == 2
    assert not (tmp_path / "out").exists()
