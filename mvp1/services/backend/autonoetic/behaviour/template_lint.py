"""Template lint (MVP3 M3-07; REQ-4.14-06, -08; SAFE-05; REQ-4.6-06; TC-4.14-03). CI fails when
a template in any ``*templates*`` file (``.yaml`` or ``.json``) under ``mvp1/config``:

1. uses a forbidden label (``config/behaviour/forbidden-labels-v1.yaml``): health, mental state,
   emotion, stress, religion, politics, sexuality or ethnicity, a productivity or character
   label, effort or failure wording about inactivity, or a permanent trait ("always", "you
   are"), in its text or in the words it shows for a parameter value;
2. is not time-bounded: its text has no ``{weeks}`` or ``{days}`` window;
3. uses a placeholder it does not declare, or declares one it does not use;
4. names an observation type that is not on the allow-list (``ObservationType``);

and when an observation type that v1 has a rule for has no template.

Run from ``mvp1``::

    uv run python -m autonoetic.behaviour.template_lint
"""

import argparse
import json
import re
import string
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from autonoetic_contracts.behaviour import ObservationType

from autonoetic.behaviour.config import CONFIG_DIR, RULE_TYPES, strip_comments
from autonoetic.behaviour.templates import (
    WINDOW_PLACEHOLDERS,
    Template,
    TemplateError,
    parse_templates,
)

MVP1 = CONFIG_DIR.parents[1]
DEFAULT_ROOT = MVP1 / "config"
DEFAULT_LABELS = CONFIG_DIR / "forbidden-labels-v1.yaml"
BEHAVIOUR_TEMPLATES = "observation-templates-v1.yaml"
ALLOWED_TYPES = frozenset(t.value for t in ObservationType)


@dataclass(frozen=True)
class Finding:
    path: Path
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.where}: {self.message}"


@dataclass(frozen=True)
class Label:
    term: str
    category: str
    pattern: re.Pattern[str]


def _pattern(term: str) -> re.Pattern[str]:
    stem = term.endswith("*")
    words = term.rstrip("*").split()
    body = r"\s+".join(re.escape(w) for w in words)
    tail = r"\w*" if stem else r"\b"
    return re.compile(rf"(?<![\w-]){body}{tail}", re.IGNORECASE)


def load_labels(path: Path = DEFAULT_LABELS) -> list[Label]:
    data = json.loads(strip_comments(path.read_text(encoding="utf-8")))
    categories = data.get("categories") if isinstance(data, dict) else None
    if not isinstance(categories, dict) or not categories:
        raise ValueError(f"{path}: expected `categories`")
    labels: list[Label] = []
    for category, terms in categories.items():
        if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
            raise ValueError(f"{path}: {category}: expected a list of words")
        labels.extend(Label(t, category, _pattern(t)) for t in terms)
    return labels


def forbidden_in(text: str, labels: Iterable[Label]) -> list[Label]:
    """The labels ``text`` uses, placeholders left out."""
    words = re.sub(r"\{[^{}]*\}", " ", text)
    return [label for label in labels if label.pattern.search(words)]


def check_template(path: Path, template: Template, labels: list[Label]) -> Iterator[Finding]:
    where = template.template_id
    for label in forbidden_in(template.text, labels):
        yield Finding(path, where, f"forbidden {label.category} label {label.term!r} in the text")
    for param, spec in template.parameters.items():
        if isinstance(spec, dict):
            for value, words in spec.items():
                for label in forbidden_in(f"{value} {words}", labels):
                    yield Finding(
                        path,
                        f"{where}.{param}.{value}",
                        f"forbidden {label.category} label {label.term!r}",
                    )
    try:
        used = {n for _, n, _, _ in string.Formatter().parse(template.text) if n is not None}
    except ValueError as exc:
        yield Finding(path, where, f"the text is not a valid template: {exc}")
        return
    if not used & WINDOW_PLACEHOLDERS:
        yield Finding(path, where, "not time-bounded: the text needs a {weeks} or {days} window")
    for name in sorted(used - set(template.parameters)):
        yield Finding(path, where, f"{{{name}}} is used but not declared")
    for name in sorted(set(template.parameters) - used):
        yield Finding(path, where, f"{name} is declared but not used")
    if template.observation_type not in ALLOWED_TYPES:
        yield Finding(
            path, where, f"observation type {template.observation_type!r} is not allow-listed"
        )


def template_files(root: Path) -> list[Path]:
    found = {
        p
        for pattern in ("*templates*.yaml", "*templates*.json")
        for p in root.rglob(pattern)
        if p.is_file()
    }
    return sorted(found)


def lint_files(paths: Iterable[Path], labels: list[Label]) -> list[Finding]:
    findings: list[Finding] = []
    for path in paths:
        try:
            templates = parse_templates(path.read_text(encoding="utf-8"))
        except (OSError, TemplateError) as exc:
            findings.append(Finding(path, "file", str(exc)))
            continue
        for template in templates.templates.values():
            findings.extend(check_template(path, template, labels))
        if path.name == BEHAVIOUR_TEMPLATES:
            have = {t.observation_type for t in templates.templates.values()}
            for kind in sorted(RULE_TYPES - {ObservationType(k) for k in have & ALLOWED_TYPES}):
                findings.append(Finding(path, kind.value, "a rule of v1 has no template"))
    return findings


def lint(root: Path = DEFAULT_ROOT, labels_path: Path = DEFAULT_LABELS) -> list[Finding]:
    files = template_files(root)
    if not any(p.name == BEHAVIOUR_TEMPLATES for p in files):
        return [Finding(root, "config", f"{BEHAVIOUR_TEMPLATES} was not found")]
    return lint_files(files, load_labels(labels_path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="folder to search")
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS, help="forbidden labels")
    args = parser.parse_args(argv)
    findings = lint(args.root, args.labels)
    for finding in findings:
        print(finding, file=sys.stderr)
    if findings:
        print(f"template lint: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print(f"template lint: {len(template_files(args.root))} file(s) clean")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
