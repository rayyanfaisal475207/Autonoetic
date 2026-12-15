"""``custodian-build``: the supervisor builds a locked-test world (TEST-01 to TEST-03) privately.

Decision of 2026-12-14 (DS4): the custodian has no other way to build the locked test, so this
one command may read a world whose spec says ``partition: locked_test``. Everything else in the
generator (``check``, ``build``, ``build-google``, ``coverage``, the audit sheets, the DS3
layout files, the gold report, the seeding tool) keeps refusing locked worlds.

It refuses before reading anything unless:

* ``--custodian`` is given, and the spec says ``partition: locked_test`` (any other world goes
  through the ordinary commands);
* the spec folder and ``--out`` are outside every git work tree (so nothing lands in this
  repository's ``datasets/``, ``dvc.yaml``, ``dvc.lock`` or audit sheets), outside every DVC
  project, cache or remote (``files/md5`` stores and the remotes in this repository's DVC
  configuration), and outside Google Drive for Desktop folders ("My Drive", "Shared drives",
  "Google Drive", or a drive whose volume label is "Google Drive").

It copies the spec to ``<out>/<world_id>/spec`` and runs the ordinary pipeline there with the
same generator: the consistency check, the build and its verification, the DS2 coverage check,
and with ``--google`` the MVP 2 build with every §5.7 check and its verification. It never
seeds, pushes, writes audit sheets or touches DVC.

It prints only the world ID, counts, pass or fail, and the SHA-256 of each ``manifest.json``.
Problems, coverage flags and errors can quote the world, so they go to
``<out>/<world_id>/custodian-report.txt``, never to the terminal.

With ``--archive`` it packs ``<out>/<world_id>`` into ``<out>/<world_id>.7z`` with 7-Zip (AES-256,
header encryption on). 7-Zip itself asks for the password at the terminal, so the password
never passes through Python, a command line or a log. The plaintext folder is deleted only
after 7-Zip reports success.
"""

import argparse
import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from autonoetic_contracts.worlds import Partition

from autonoetic_worldgen import GENERATOR_VERSION

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_DVC_DIR = TOOL_DIR.parents[1] / ".dvc"  # mvp1/.dvc of the repository this tool runs from
DRIVE_FOLDER_NAMES = frozenset({"my drive", "shared drives", "google drive", "googledrive"})
DRIVE_VOLUME_LABEL = "google drive"
SEVEN_ZIP_PATHS = (
    Path("C:/Program Files/7-Zip/7z.exe"),
    Path("C:/Program Files (x86)/7-Zip/7z.exe"),
)
REPORT_NAME = "custodian-report.txt"


class CustodianRefusedError(Exception):
    """A custodian build that must not run (said before anything is read or written)."""


# --- where the world may live ---------------------------------------------------------------


def _ancestors(path: Path) -> list[Path]:
    resolved = path.resolve()
    return [resolved, *resolved.parents]


def _volume_label(path: Path) -> str | None:
    """The label of the Windows volume holding ``path`` (Drive for Desktop's is "Google
    Drive"); ``None`` elsewhere or if it can't be read."""
    if os.name != "nt":
        return None
    root = Path(path.resolve().anchor)
    buffer = ctypes.create_unicode_buffer(261)
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    ok = windll.kernel32.GetVolumeInformationW(
        str(root), buffer, len(buffer), None, None, None, None, 0
    )
    return buffer.value if ok else None


def _dvc_locations() -> list[Path]:
    """Local folders this repository's DVC configuration names: its cache and its remotes."""
    places = [REPO_DVC_DIR]
    for name in ("config", "config.local"):
        config = REPO_DVC_DIR / name
        if not config.is_file():
            continue
        for line in config.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in ("url", "dir"):
                value = value.strip()
                if value and "://" not in value:
                    places.append(Path(value))
    return places


def refusal_for(path: Path) -> str | None:
    """Why ``path`` may not hold a locked-test world, or ``None`` if it may."""
    chain = _ancestors(path)
    for folder in chain:
        if (folder / ".git").exists():
            return f"{path} is inside a git work tree ({folder})"
        if (folder / ".dvc").is_dir() or folder.name == ".dvc":
            return f"{path} is inside a DVC project ({folder})"
        if (folder / "files" / "md5").is_dir() and folder != chain[0]:
            return f"{path} is inside a DVC cache or remote ({folder})"
        if folder.name.casefold() in DRIVE_FOLDER_NAMES:
            return f"{path} is inside a Google Drive folder ({folder})"
    for place in _dvc_locations():
        try:
            resolved = place.resolve()
        except OSError:
            continue
        if resolved in chain:
            return f"{path} is inside this repository's DVC cache or remote ({resolved})"
    label = _volume_label(path)
    if label and label.casefold() == DRIVE_VOLUME_LABEL:
        return f"{path} is on the Google Drive for Desktop volume"
    return None


# --- the build ------------------------------------------------------------------------------


@dataclass
class CustodianResult:
    world_id: str
    lines: list[str] = field(default_factory=list)  # safe to print: IDs, counts, hashes
    report: list[str] = field(default_factory=list)  # may quote the world: the private file
    ok: bool = True

    def fail(self, step: str, details: list[str]) -> None:
        self.ok = False
        self.lines.append(f"{self.world_id}: {step}: FAILED, {len(details)} problem(s)")
        self.report.append(f"## {step}")
        self.report.extend(f"- {d}" for d in details)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _generator_commit() -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            cwd=TOOL_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def _read_world(spec_dir: Path) -> dict[str, object]:
    path = spec_dir / "world.yaml"
    if not path.is_file():
        raise CustodianRefusedError(f"no world.yaml in {spec_dir}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CustodianRefusedError(f"{path} is not a world specification")
    return data


def custodian_build(spec_dir: Path, out: Path, *, google: bool) -> CustodianResult:
    """Build one locked-test world into ``out``. Refuses (``CustodianRefusedError``) before
    reading the world when anything about it is wrong; otherwise returns what to print."""
    for place, what in ((spec_dir, "the spec folder"), (out, "--out")):
        reason = refusal_for(place)
        if reason:
            raise CustodianRefusedError(f"refused: {what}: {reason}")
    data = _read_world(spec_dir)
    if data.get("partition") != Partition.LOCKED_TEST.value:
        raise CustodianRefusedError(
            "refused: custodian-build is only for locked-test worlds (partition: locked_test); "
            "build other worlds with the ordinary commands"
        )
    world_id = str(data.get("world_id", ""))
    if not world_id or Path(world_id).name != world_id:
        raise CustodianRefusedError("refused: world.yaml has no usable world_id")
    world_dir = out / world_id
    if world_dir.exists():
        raise CustodianRefusedError(f"refused: {world_dir} already exists; choose a new --out")

    world_dir.mkdir(parents=True)
    shutil.copytree(spec_dir, world_dir / "spec")
    result = CustodianResult(world_id)
    commit = _generator_commit()
    result.lines.append(
        f"{world_id}: generator {GENERATOR_VERSION} at {commit or 'unknown commit'}"
    )
    _run_pipeline(world_dir, result, google=google, commit=commit)
    (world_dir / REPORT_NAME).write_text(
        "\n".join(result.report or ["No problems."]) + "\n", encoding="utf-8"
    )
    return result


def _step(result: CustodianResult, step: str, action: Callable[[], list[str]]) -> bool:
    """Run one step; its problems and errors go to the private report, never the terminal."""
    try:
        problems = action()
    except Exception as exc:  # noqa: BLE001 - errors may quote the world: report them privately
        problems = [f"{type(exc).__name__}", traceback.format_exc()]
    if problems:
        result.fail(step, problems)
        return False
    return True


def _run_pipeline(
    world_dir: Path, result: CustodianResult, *, google: bool, commit: str | None
) -> None:
    from autonoetic_worldgen.build import (  # noqa: PLC0415 - loaded inside custodian mode
        BuildError,
        build_world,
        check_world,
        verify_world,
    )
    from autonoetic_worldgen.coverage import check_coverage  # noqa: PLC0415
    from autonoetic_worldgen.google_build import (  # noqa: PLC0415
        build_google,
        check_google,
        verify_google,
    )
    from autonoetic_worldgen.spec import custodian_mode  # noqa: PLC0415

    wid = result.world_id

    def build() -> list[str]:
        try:
            report = build_world(world_dir, git_sha=commit)
        except BuildError as exc:
            return list(exc.problems)
        result.lines.append(
            f"{wid}: build ok: {report.documents} documents, {report.versions} versions, "
            f"{report.facts} facts, {report.cases} cases, {report.gold_spans} gold spans, "
            f"{report.files} files"
        )
        return verify_world(world_dir)

    def coverage() -> list[str]:
        report = check_coverage(world_dir)
        if report.open or report.unused:
            return [f.describe() for f in report.open] + [
                f"unused review entry: {e.doc} [{e.rule}] {e.match!r}" for e in report.unused
            ]
        result.lines.append(
            f"{wid}: coverage ok: {len(report.rejected)} flag(s) reviewed as not facts"
        )
        return []

    def build_mvp2() -> list[str]:
        try:
            report = build_google(world_dir, git_sha=commit)
        except BuildError as exc:
            return list(exc.problems)
        result.lines.append(
            f"{wid}: build-google ok: {report.threads} threads, {report.messages} messages, "
            f"{report.drive_files} Drive files, {report.scenarios} meeting scenarios, "
            f"{report.cases} cases, {report.injection_cases} injection cases, {report.files} files"
        )
        return verify_google(world_dir)

    with custodian_mode():
        steps: list[tuple[str, Callable[[], list[str]]]] = [
            ("check", lambda: check_world(world_dir / "spec")),
            ("build", build),
            ("coverage", coverage),
        ]
        if google:
            steps += [
                ("check-google", lambda: check_google(world_dir)),
                ("build-google", build_mvp2),
            ]
        for name, action in steps:
            if not _step(result, name, action):
                break
            if name == "check":
                result.lines.append(f"{wid}: check ok")
    for manifest in (world_dir / "manifest.json", world_dir / "mvp2" / "manifest.json"):
        if manifest.is_file():
            relative = manifest.relative_to(world_dir).as_posix()
            result.lines.append(f"{wid}: sha256 {relative} {_sha256(manifest)}")


# --- the archive ----------------------------------------------------------------------------


def find_7z() -> Path | None:
    found = shutil.which("7z") or shutil.which("7za")
    if found:
        return Path(found)
    return next((p for p in SEVEN_ZIP_PATHS if p.is_file()), None)


def archive_world(world_dir: Path, seven_zip: Path) -> Path:
    """Pack ``world_dir`` into ``<world_dir>.7z`` (AES-256, encrypted headers), then delete the
    plaintext. ``-p`` without a value makes 7-Zip ask for the password itself; ``-bsp0`` and
    the default log level keep file names off the terminal."""
    target = world_dir.with_suffix(".7z")
    if target.exists():
        raise CustodianRefusedError(f"refused: {target} already exists")
    command = [
        str(seven_zip),
        "a",
        "-t7z",
        "-mhe=on",
        "-mx=9",
        "-bsp0",
        "-p",
        str(target),
        str(world_dir),
    ]
    completed = subprocess.run(command, check=False)  # noqa: S603 - the custodian's own 7-Zip
    if completed.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(
            f"7-Zip failed (exit {completed.returncode}); the plaintext folder was kept"
        )
    shutil.rmtree(world_dir)
    return target


# --- command line ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m autonoetic_worldgen custodian-build",
        description="Build a locked-test world privately (the custodian only).",
    )
    parser.add_argument("spec_dir", type=Path, help="the world's spec folder (world.yaml …)")
    parser.add_argument("--out", type=Path, required=True, help="private output folder")
    parser.add_argument("--custodian", action="store_true", help="required: I am the custodian")
    parser.add_argument("--google", action="store_true", help="also build the MVP 2 parts")
    parser.add_argument("--archive", action="store_true", help="pack into an encrypted .7z")
    args = parser.parse_args(argv)
    if not args.custodian:
        print("refused: custodian-build needs --custodian", file=sys.stderr)
        return 2
    seven_zip = find_7z() if args.archive else None
    if args.archive and seven_zip is None:
        print("refused: --archive needs 7-Zip (7z) installed", file=sys.stderr)
        return 2
    try:
        result = custodian_build(args.spec_dir, args.out, google=args.google)
    except CustodianRefusedError as exc:
        print(exc, file=sys.stderr)
        return 2
    for line in result.lines:
        print(line)
    world_dir = args.out / result.world_id
    verdict = "PASS" if result.ok else "FAIL"
    print(f"{result.world_id}: {verdict}; details in {world_dir / REPORT_NAME}")
    if not result.ok:
        return 1
    if seven_zip is not None:
        try:
            target = archive_world(world_dir, seven_zip)
        except (CustodianRefusedError, RuntimeError) as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"{result.world_id}: archived to {target}; plaintext deleted")
    return 0
