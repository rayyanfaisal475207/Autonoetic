"""Cypher lint (MVP2 3; mvp2/README.md A25, §10.3 ``python`` job). CI fails when:

1. a string that looks like Cypher appears anywhere outside ``GraphRepository``
   (``autonoetic/projection/graph/repository.py``);
2. a Cypher string inside the repository does not use ``$user_id`` (schema statements,
   ``CREATE CONSTRAINT`` / ``CREATE INDEX`` / ``SHOW ...``, are the only exception);
3. the ``neo4j`` driver is imported anywhere but the repository, so no other code can build
   and run a query at all.

It reads Python source with :mod:`ast`: string literals and f-strings are checked, docstrings
are not. Test code (``tests/`` folders) is not checked; the lint's own tests hold samples.

Run from ``mvp1``::

    uv run python -m autonoetic.projection.graph.cypher_lint
"""

import argparse
import ast
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

MVP1 = Path(__file__).resolve().parents[5]
DEFAULT_ROOTS = ("services/backend/autonoetic", "eval", "tools", "packages")
REPOSITORY = Path("autonoetic/projection/graph/repository.py")
SKIP_DIRS = frozenset({"tests", ".venv", "node_modules", "__pycache__", ".git", "build", "dist"})

# Upper-case Cypher clauses in shapes SQL does not use (SQL has no "MATCH (", no
# "CREATE INDEX ... FOR (", no relationship arrows).
CYPHER = re.compile(
    r"\b(?:OPTIONAL\s+)?MATCH\s*\("
    r"|\bMERGE\s*\("
    r"|\bCREATE\s*\(\s*\w*\s*:"
    r"|\bDETACH\s+DELETE\b"
    r"|\bCREATE\s+(?:CONSTRAINT|(?:RANGE\s+|TEXT\s+|POINT\s+|FULLTEXT\s+|VECTOR\s+|LOOKUP\s+)?INDEX)\b.*\bFOR\s*\("
    r"|\bSHOW\s+(?:CONSTRAINTS|INDEXES|DATABASES)\b"
    r"|\bCALL\s+(?:db|dbms|apoc|gds)\."
    r"|\bUNWIND\s+\$"
    r"|-\[\s*\w*\s*:\s*[A-Z_|]+[^\]]*\]-",
    re.DOTALL,
)
SCHEMA = re.compile(r"^\s*(?:CREATE\s+(?:CONSTRAINT|\w*\s*INDEX)|SHOW)\b")
USER_ID = re.compile(r"\$user_id\b")


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _strings(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Every string literal and f-string (with ``{}`` for the interpolated parts)."""
    skip = _docstring_nodes(tree)
    inside_fstring: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                inside_fstring.add(id(value))
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(value.value)
                else:
                    parts.append("{}")
            yield node.lineno, "".join(parts)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skip
            and id(node) not in inside_fstring
        ):
            yield node.lineno, node.value


def _imports_neo4j(tree: ast.AST) -> Iterator[int]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == "neo4j" for alias in node.names):
                yield node.lineno
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and (node.module or "").split(".")[0] == "neo4j"
        ):
            yield node.lineno


def check_source(source: str, path: Path, *, is_repository: bool) -> list[Finding]:
    tree = ast.parse(source, filename=str(path))
    findings: list[Finding] = []
    for line, text in _strings(tree):
        if not CYPHER.search(text):
            continue
        if not is_repository:
            findings.append(Finding(path, line, "Cypher outside GraphRepository"))
        elif not SCHEMA.match(text) and not USER_ID.search(text):
            findings.append(Finding(path, line, "graph query without $user_id"))
    if not is_repository:
        findings.extend(
            Finding(path, line, "neo4j driver imported outside GraphRepository")
            for line in _imports_neo4j(tree)
        )
    return findings


def python_files(roots: Iterable[Path]) -> Iterator[Path]:
    for root in roots:
        if root.is_file():
            yield root
            continue
        for path in sorted(root.rglob("*.py")):
            if not SKIP_DIRS.intersection(path.parts):
                yield path


def lint(roots: Iterable[Path]) -> list[Finding]:
    me = Path(__file__).resolve()
    findings: list[Finding] = []
    for path in python_files(roots):
        resolved = path.resolve()
        if resolved == me:
            continue
        is_repository = resolved.as_posix().endswith(REPOSITORY.as_posix())
        source = path.read_text(encoding="utf-8")
        findings.extend(check_source(source, path, is_repository=is_repository))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("paths", nargs="*", type=Path, help="files or folders (default: mvp1)")
    args = parser.parse_args(argv)
    roots = args.paths or [MVP1 / root for root in DEFAULT_ROOTS]
    findings = lint(roots)
    for finding in findings:
        print(finding, file=sys.stderr)
    checked = sum(1 for _ in python_files(roots))
    if findings:
        print(f"cypher-lint: {len(findings)} finding(s) in {checked} files", file=sys.stderr)
        return 1
    print(f"cypher-lint: {checked} files, no Cypher outside GraphRepository, all scoped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
