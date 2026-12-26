"""Command line: build, check, verify or audit a world.

python -m autonoetic_worldgen check  datasets/worlds/dev-01     # specification only
python -m autonoetic_worldgen build  datasets/worlds/dev-01     # write the package
python -m autonoetic_worldgen verify datasets/worlds/dev-01     # files match manifest.json
python -m autonoetic_worldgen coverage datasets/worlds/dev-01   # DS2 statements without gold
python -m autonoetic_worldgen audit-gold <built world>          # gold agrees with its sources
python -m autonoetic_worldgen audit-sheets datasets/worlds/dev-01  # human audit worksheets
python -m autonoetic_worldgen audit-score  datasets/worlds/dev-01  # score the filled worksheets
python -m autonoetic_worldgen check-google  datasets/worlds/dev-02  # MVP 2 input only (F12)
python -m autonoetic_worldgen build-google  datasets/worlds/dev-02  # write gmail/, drive/, mvp2/
python -m autonoetic_worldgen verify-google datasets/worlds/dev-02  # files match mvp2/manifest.json
python -m autonoetic_worldgen check-mvp3  datasets/worlds/dev-02    # MVP 3 input only (M3-19)
python -m autonoetic_worldgen build-mvp3  datasets/worlds/dev-02    # tasks/, github/, mvp3/ …
python -m autonoetic_worldgen verify-mvp3 datasets/worlds/dev-02    # files match mvp3/manifest.json
python -m autonoetic_worldgen audit-sheets-google datasets/worlds/dev-02  # MVP 2 audit sheets
python -m autonoetic_worldgen audit-score-google  datasets/worlds/dev-02  # score them (DS5/DS6)
python -m autonoetic_worldgen audit-sheets-mvp3 datasets/worlds/dev-02  # MVP 3 audit sheets
python -m autonoetic_worldgen audit-score-mvp3  datasets/worlds/dev-02  # score them (QUAL-05)
python -m autonoetic_worldgen.partitions datasets/worlds/dev-01 …  # splits, near-duplicates

Every command above refuses a locked-test world. The custodian builds those privately, outside
any repository, DVC store or synced Drive folder (custodian.py):

python -m autonoetic_worldgen custodian-build <spec folder> --out <folder> --custodian [--google]
"""

import argparse
import subprocess
import sys
from pathlib import Path

from autonoetic_worldgen.audit import AuditError, score_sheets, write_sheets
from autonoetic_worldgen.audit_mvp2 import score_mvp2_sheets, write_mvp2_sheets
from autonoetic_worldgen.audit_mvp3 import score_mvp3_sheets, write_mvp3_sheets
from autonoetic_worldgen.build import BuildError, build_world, check_world, verify_world
from autonoetic_worldgen.coverage import check_coverage
from autonoetic_worldgen.gold_audit import audit_gold
from autonoetic_worldgen.google_build import build_google, check_google, verify_google
from autonoetic_worldgen.layout import LockedPartitionError
from autonoetic_worldgen.mvp3_build import build_mvp3, check_mvp3, verify_mvp3


def _git_sha(path: Path) -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            cwd=path,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def _coverage(world_dir: Path) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # quotes on Windows
    try:
        report = check_coverage(world_dir)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    for flag in report.open:
        print(f"- {flag.describe()}")
    for entry in report.unused:
        print(f"- unused review entry: {entry.doc} [{entry.rule}] {entry.match!r}")
    print(
        f"{report.world_id}: {len(report.open)} open flag(s), {len(report.rejected)} reviewed as "
        f"not facts, {len(report.unused)} unused review entr(y/ies)"
    )
    return 1 if report.open or report.unused else 0


def _audit_gold(world_dir: Path) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # quotes on Windows
    try:
        audit = audit_gold(world_dir)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    for problem in audit.problems:
        print(f"- {problem}")
    print(
        f"{audit.world_id}: {audit.items} gold items, {len(audit.problems)} problem(s), "
        f"{audit.unjudged} answer(s) from sources without a quote not judged"
    )
    return 1 if audit.problems else 0


def _audit(command: str, world_dir: Path) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # quotes on Windows
    try:
        if command == "audit-sheets-google":
            mvp2 = write_mvp2_sheets(world_dir)
            kept = f"; kept (answers in them): {', '.join(mvp2.kept)}" if mvp2.kept else ""
            print(f"{mvp2.world_id}: {len(mvp2.files)} MVP 2 files in {mvp2.out_dir}{kept}")
            return 0
        if command == "audit-sheets-mvp3":
            mvp3 = write_mvp3_sheets(world_dir)
            kept = f"; kept (answers in them): {', '.join(mvp3.kept)}" if mvp3.kept else ""
            print(
                f"{mvp3.world_id}: {len(mvp3.files)} MVP 3 files in {mvp3.out_dir}; blind sample "
                f"{mvp3.sampled} of {mvp3.cases} cases{kept}"
            )
            return 0
        if command == "audit-sheets":
            sheets = write_sheets(world_dir)
            print(
                f"{sheets.world_id}: {len(sheets.files)} files in {sheets.out_dir}; DS2 sample "
                f"{sheets.sampled_spans} of {sheets.gold_spans} gold spans"
            )
            return 0
        scorers = {
            "audit-score-google": score_mvp2_sheets,
            "audit-score-mvp3": score_mvp3_sheets,
        }
        score = scorers.get(command, score_sheets)(world_dir)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    except AuditError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(score.text)
    return 0 if score.complete else 1


def _google(command: str, world_dir: Path) -> int:
    """The MVP 2 parts (F12): Gmail and Drive renders, meeting scenarios, gold sets, evidence."""
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        if command == "check-google":
            problems = check_google(world_dir)
        elif command == "verify-google":
            problems = verify_google(world_dir)
        else:
            report = build_google(world_dir, git_sha=_git_sha(world_dir))
            print(
                f"{report.world_id}: {report.threads} threads, {report.messages} messages "
                f"({report.initial_messages} at connection), {report.timeline_steps} timeline "
                f"steps, {report.drive_files} Drive files, {report.drive_steps} Drive steps, "
                f"{report.evidence_spans} evidence spans, {report.email_spans} email gold spans, "
                f"{report.scenarios} meeting scenarios, "
                "gold " + ", ".join(f"{k} {v}" for k, v in report.gold.items()) + ", "
                f"{report.cases} cases, {report.injection_cases} injection cases, "
                f"{report.files} files "
                f"(manifest {report.manifest_sha256[:12]})"
            )
            return 0
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    except BuildError as exc:
        problems = exc.problems
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    print(
        f"{len(problems)} problem(s)" if problems else "ok",
        file=sys.stderr if problems else sys.stdout,
    )
    return 1 if problems else 0


def _mvp3(command: str, world_dir: Path) -> int:
    """The MVP 3 parts (M3-19): goals, activity, Tasks, Contacts, GitHub, proactive gold."""
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        if command == "check-mvp3":
            problems = check_mvp3(world_dir)
        elif command == "verify-mvp3":
            problems = verify_mvp3(world_dir)
        else:
            r = build_mvp3(world_dir, git_sha=_git_sha(world_dir))
            print(
                f"{r.world_id}: {r.goals} goals, {r.milestones} milestones, {r.tasks} tasks, "
                f"{r.contacts} contacts, {r.repositories} repositories, {r.github_items} GitHub "
                f"items, {r.activities} activities, {r.statements} statements, cases "
                + ", ".join(f"{k} {v}" for k, v in r.cases.items())
                + f", {r.files} files (manifest {r.manifest_sha256[:12]})"
            )
            return 0
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    except BuildError as exc:
        problems = exc.problems
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    print(
        f"{len(problems)} problem(s)" if problems else "ok",
        file=sys.stderr if problems else sys.stdout,
    )
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["custodian-build"]:
        from autonoetic_worldgen.custodian import main as custodian_main  # noqa: PLC0415

        return custodian_main(argv[1:])
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command",
        choices=[
            "check",
            "build",
            "verify",
            "coverage",
            "audit-gold",
            "audit-sheets",
            "audit-score",
            "audit-sheets-google",
            "audit-score-google",
            "audit-sheets-mvp3",
            "audit-score-mvp3",
            "check-google",
            "build-google",
            "verify-google",
            "check-mvp3",
            "build-mvp3",
            "verify-mvp3",
        ],
    )
    parser.add_argument("world_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "coverage":
        return _coverage(args.world_dir)
    if args.command == "audit-gold":
        return _audit_gold(args.world_dir)
    if args.command.startswith("audit-"):
        return _audit(args.command, args.world_dir)
    if args.command.endswith("-google"):
        return _google(args.command, args.world_dir)
    if args.command.endswith("-mvp3"):
        return _mvp3(args.command, args.world_dir)
    if args.command == "check":
        problems = check_world(args.world_dir / "spec")
    elif args.command == "verify":
        problems = verify_world(args.world_dir)
    else:
        try:
            report = build_world(args.world_dir, git_sha=_git_sha(args.world_dir))
        except BuildError as exc:
            problems = exc.problems
        else:
            print(
                f"{report.world_id}: {report.documents} documents, {report.versions} versions, "
                f"{report.facts} facts, {report.cases} cases, {report.gold_spans} gold spans, "
                f"{report.files} files (manifest {report.manifest_sha256[:12]})"
            )
            return 0
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    print(
        f"{len(problems)} problem(s)" if problems else "ok",
        file=sys.stderr if problems else sys.stdout,
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
