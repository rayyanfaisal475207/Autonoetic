"""Versioned prompt files (REQ-4.22-14, SDS 6.3).

The wording of every model prompt lives in ``mvp1/prompts/<prompt id>/<file>`` (set
``AUTONOETIC_PROMPTS_DIR`` to move it, as the container image does), not in code. The modules
that build messages load their parts from here and fill in the data.

``manifest.json`` beside the files holds:

* ``files``: the SHA-256 of each file. A file is checked against it when it is loaded, so a
  file edited without regenerating the manifest stops the process at import;
* ``prompts``: for each prompt ID and version, the SHA-256 of the wording that version sends
  (``prompt_catalog.py``). CI fails when the wording of a version on main changes: a wording
  change is a new version.

A text file holds its text and one final newline, which is not part of the text (editors and
the end-of-file hook add it). Hashes are over the text with ``\\n`` line ends, so a Windows
checkout hashes the same. The bootstrap step records the manifest at deployment
(``record_deployment``).
"""

import hashlib
import json
import os
from functools import cache
from pathlib import Path
from typing import Any

from autonoetic.paths import SOURCE_ROOT

ENV_DIR = "AUTONOETIC_PROMPTS_DIR"
DEFAULT_DIR = SOURCE_ROOT / "prompts"
MANIFEST = "manifest.json"


class PromptIntegrityError(RuntimeError):
    """A prompt file does not match the manifest, or is missing from it."""


def prompts_dir() -> Path:
    return Path(os.environ.get(ENV_DIR) or DEFAULT_DIR)


def digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def read_file(relative: str, root: Path | None = None) -> str:
    """A file's text with ``\\n`` line ends and its final newline removed."""
    text = ((root or prompts_dir()) / relative).read_text(encoding="utf-8")
    text = text.replace("\r\n", "\n")
    return text[:-1] if text.endswith("\n") else text


@cache
def manifest(root: Path | None = None) -> dict[str, Any]:
    path = (root or prompts_dir()) / MANIFEST
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _checked(prompt_id: str, name: str) -> str:
    relative = f"{prompt_id}/{name}"
    text = read_file(relative)
    expected = manifest().get("files", {}).get(relative)
    if expected is None:
        raise PromptIntegrityError(f"prompt file {relative} is not in {MANIFEST}")
    if digest(text) != expected:
        raise PromptIntegrityError(
            f"prompt file {relative} does not match {MANIFEST}: a wording change needs a new "
            "version (python -m autonoetic.llm_gateway.prompt_catalog write)"
        )
    return text


def prompt_text(prompt_id: str, name: str) -> str:
    """The text of ``<prompt id>/<name>``, checked against the manifest."""
    return _checked(prompt_id, name)


def prompt_table(prompt_id: str, name: str) -> dict[str, str]:
    """A JSON object of strings (for example, a predicate guide), in file order."""
    table = json.loads(_checked(prompt_id, name))
    if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
        raise PromptIntegrityError(f"prompt file {prompt_id}/{name}: expected an object of text")
    return table
