"""Every prompt version and the hash of what it sends (REQ-4.22-14).

Each (prompt ID, version) is rendered with fixed synthetic inputs through the code that builds
its messages, or, where the builder needs a whole evidence pack, taken as the template it
fills. The SHA-256 of that text is the version's hash. It covers the prompt files and any
wording the code adds, so a wording change made either way changes the hash.

    python -m autonoetic.llm_gateway.prompt_catalog write   # after adding a version
    python -m autonoetic.llm_gateway.prompt_catalog check [--base <main's manifest.json>]

``check`` fails when a file does not match the manifest, when the manifest is not current, or
(with ``--base``) when a version that is on main sends different wording: a wording change is
a new version. CI runs it with main's manifest.
"""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic.llm_gateway.prompts import MANIFEST, digest, prompts_dir, read_file

MANIFEST_VERSION = 1
_ANCHOR = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


def _messages(messages: list[Any]) -> str:
    return "\n\x1e\n".join(f"{m.role}\n{m.content}" for m in messages)


def _extraction(version: str, email_section: str = "off") -> str:
    from autonoetic.extraction.prompt import GLEAN_REQUEST, PromptChunk, build_messages

    messages = build_messages(
        title="T",
        chunks=[PromptChunk("C1", "x")],
        anchor=_ANCHOR,
        timezone="UTC",
        user_name="U",
        user_email="u@example.test",
        provenance="email" if email_section != "off" else "document",
        version=version,
        email_section=email_section,
    )
    return _messages(messages) + "\n\x1e\n" + GLEAN_REQUEST


def _values() -> str:
    from autonoetic.extraction.prompt import PromptChunk, build_value_messages

    chunks = [PromptChunk("C1", "x")]
    return _messages(build_value_messages(title="T", chunks=chunks, entities=[("e1", "t", "n")]))


def _relations(version: str) -> str:
    from autonoetic.extraction.prompt import PromptChunk
    from autonoetic.extraction.relations import build_relation_messages

    return _messages(
        build_relation_messages(
            title="T",
            chunks=[PromptChunk("C1", "x")],
            entities=[("e1", "t", "n")],
            version=version,
        )
    )


def _commitments() -> str:
    from autonoetic.extraction.commitments import build_commitment_messages
    from autonoetic.extraction.prompt import PromptChunk

    return _messages(
        build_commitment_messages(
            title="T",
            chunks=[PromptChunk("C1", "x")],
            entities=[("e1", "t", "n")],
            user_name="U",
            anchor=_ANCHOR,
            timezone="UTC",
        )
    )


def _answer(version: str) -> str:
    from autonoetic.answers.generate import SYSTEMS

    return SYSTEMS[version]


def _sufficiency() -> str:
    from autonoetic.answers.evidence import JUDGE_SYSTEM

    return JUDGE_SYSTEM


def _entailment(version: str) -> str:
    from autonoetic.answers.grounding import ENTAILMENT_SYSTEMS

    return ENTAILMENT_SYSTEMS[version]


def _brief(version: str) -> str:
    from autonoetic.briefs import prompt

    return prompt._PROMPTS[version]  # noqa: SLF001 - the template a version fills


def _meeting_brief() -> str:
    from autonoetic.briefs.generate import SYSTEM

    return SYSTEM


def _judge_brief(version: str) -> str:
    from autonoetic.briefs import judge

    template = judge._SYSTEM  # noqa: SLF001 - the template both versions send
    # v2 differs in which items it sends, not in its words: the kinds it leaves out are named.
    return template if version == "1" else f"{template}\n\x1enot judged: {judge.NOT_JUDGED}"


def _planning() -> str:
    from autonoetic.plans.decompose import INSTRUCTIONS

    return INSTRUCTIONS


def _guard() -> str:
    from autonoetic.agents.planner import GUARD

    return GUARD


def catalog() -> dict[str, dict[str, Callable[[], str]]]:
    """Prompt ID → version → its rendered wording. The IDs are those the gateway records."""
    from autonoetic.answers.generate import PROMPT_VERSIONS as ANSWER_VERSIONS
    from autonoetic.answers.grounding import JUDGE_PROMPT_VERSIONS
    from autonoetic.briefs.judge import JUDGE_BRIEF_PROMPT_VERSIONS
    from autonoetic.briefs.prompt import BRIEF_PROMPT_VERSIONS
    from autonoetic.extraction.prompt import PROMPT_VERSIONS as EXTRACTION_VERSIONS

    def bind(fn: Callable[..., str], *args: str) -> Callable[[], str]:
        return lambda: fn(*args)

    return {
        "memory-extraction": {v: bind(_extraction, v) for v in EXTRACTION_VERSIONS},
        # The email section (AUTONOETIC_EXTRACTION_EMAIL_SECTION) on each version it can join.
        "memory-extraction+email-section": {
            f"{v}+1": bind(_extraction, v, "1") for v in EXTRACTION_VERSIONS
        },
        "memory-extraction-values": {"1": _values},
        "memory-relations": {v: bind(_relations, v) for v in ("1", "2")},
        "memory-commitments": {"2": _commitments},
        "grounded-answer": {v: bind(_answer, v) for v in ANSWER_VERSIONS},
        "evidence-sufficiency": {"3": _sufficiency},
        "grounding-entailment": {v: bind(_entailment, v) for v in JUDGE_PROMPT_VERSIONS},
        "brief": {v: bind(_brief, v) for v in BRIEF_PROMPT_VERSIONS},
        "meeting-brief": {"1": _meeting_brief},
        "judge_brief": {v: bind(_judge_brief, v) for v in JUDGE_BRIEF_PROMPT_VERSIONS},
        "planning-milestones": {"1": _planning},
        "agent-guard": {"1": _guard},
    }


def file_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): digest(
            read_file(path.relative_to(root).as_posix(), root)
        )
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix in (".txt", ".json") and path.name != MANIFEST
    }


def version_hashes() -> dict[str, dict[str, str]]:
    return {
        pid: {v: digest(render()) for v, render in sorted(versions.items())}
        for pid, versions in sorted(catalog().items())
    }


def build_manifest(root: Path) -> dict[str, Any]:
    return {
        "manifest_version": MANIFEST_VERSION,
        "files": file_hashes(root),
        "prompts": version_hashes(),
    }


def manifest_digest(data: dict[str, Any]) -> str:
    """One hash for a whole manifest: what the deployment record names."""
    return digest(json.dumps(data["prompts"], sort_keys=True))


def changed_versions(base: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """``id@version`` on ``base`` (main) whose wording is different now."""
    out = []
    for pid, versions in base.get("prompts", {}).items():
        for version, sha in versions.items():
            now = current.get("prompts", {}).get(pid, {}).get(version)
            if now is not None and now != sha:
                out.append(f"{pid}@{version}")
    return out


def check(root: Path, base: dict[str, Any] | None) -> list[str]:
    problems = []
    stored = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    files = file_hashes(root)
    if stored.get("files") != files:
        problems.append(f"{MANIFEST}: the file hashes are not current (run write)")
    # Loading a module checks its files, so render only after the file check.
    current = {"files": files, "prompts": version_hashes()}
    if stored.get("prompts") != current["prompts"]:
        problems.append(f"{MANIFEST}: the version hashes are not current (run write)")
    if base is not None:
        for name in changed_versions(base, current):
            problems.append(
                f"{name}: its wording changed but its version did not. Keep the version as it "
                "is and add a new one"
            )
    return problems


def write(root: Path) -> dict[str, Any]:
    # The loader checks files against the manifest, so the file hashes are written first.
    path = root / MANIFEST
    stub = {"manifest_version": MANIFEST_VERSION, "files": file_hashes(root), "prompts": {}}
    path.write_text(json.dumps(stub, indent=2) + "\n", encoding="utf-8", newline="\n")
    from autonoetic.llm_gateway.prompts import manifest

    manifest.cache_clear()
    data = build_manifest(root)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return data


DEPLOYED = "prompts.deployed"


def deployment_details(data: dict[str, Any]) -> dict[str, Any]:
    """The audit row's details: the manifest's hash and each version with the start of its
    hash, as codes only (audit holds IDs and codes)."""
    versions = [
        f"{pid}@{version}:{sha[:12]}"
        for pid, by_version in sorted(data["prompts"].items())
        for version, sha in sorted(by_version.items())
    ]
    return {"manifest": manifest_digest(data), "versions": versions}


def record_deployment(engine: Any, at: datetime) -> bool:
    """Record the prompt versions this deployment sends (REQ-4.22-14), once per manifest: the
    bootstrap step calls it with the owner's engine, which can read the audit log. Returns
    whether a row was written."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from autonoetic.db.models import AuditLog
    from autonoetic.llm_gateway.prompts import manifest
    from autonoetic.policy.audit import Actor, write_audit

    details = deployment_details(manifest())
    with Session(engine) as session, session.begin():
        last = session.scalar(
            select(AuditLog.details)
            .where(AuditLog.action == DEPLOYED)
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
        if last is not None and last.get("manifest") == details["manifest"]:
            return False
        write_audit(
            session,
            at=at,
            actor=Actor.SYSTEM,
            action=DEPLOYED,
            user_id=None,
            target_type="prompt_manifest",
            target_id=details["manifest"][:64],
            details=details,
        )
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prompt_catalog")
    parser.add_argument("command", choices=("write", "check"))
    parser.add_argument("--base", type=Path, help="main's manifest.json, to compare versions")
    args = parser.parse_args(argv)
    root = prompts_dir()
    if args.command == "write":
        data = write(root)
        count = sum(len(v) for v in data["prompts"].values())
        print(f"{MANIFEST}: {len(data['files'])} files, {count} prompt versions")
        return 0
    base = None
    if args.base is not None and args.base.exists() and args.base.stat().st_size:
        base = json.loads(args.base.read_text(encoding="utf-8"))
    problems = check(root, base)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
