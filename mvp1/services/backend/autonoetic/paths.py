"""Where the versioned configuration and prompt files are (MVP3 R1).

Every loader's default file is ``config_path(<folder>, <file>)``: under ``AUTONOETIC_CONFIG_DIR``
when it is set (the container image sets ``/app/config``), otherwise under the checkout's
``mvp1/config``. A path from ``__file__`` alone would point inside the virtual environment once
the package is installed without ``--editable``, as it is in the image. Each loader's own
``AUTONOETIC_*`` path setting still overrides its file.

    python -m autonoetic.paths        # load-check every registered default (the image build)
"""

import importlib
import os
import sys
from pathlib import Path

ENV_CONFIG_DIR = "AUTONOETIC_CONFIG_DIR"
SOURCE_ROOT = Path(__file__).resolve().parents[3]  # mvp1 in a checkout

# The modules that read a file through ``config_path``. ``test_config_paths.py`` checks this
# list against the source, and ``main`` imports each to load-check its default in the image.
CONFIG_MODULES = (
    "autonoetic.auth.passwords",
    "autonoetic.auth.terms",
    "autonoetic.behaviour.config",
    "autonoetic.behaviour.templates",
    "autonoetic.briefing.config",
    "autonoetic.identity.policy",
    "autonoetic.llm_gateway.registry",
    "autonoetic.model_templates",
    "autonoetic.notifications.config",
    "autonoetic.planning.config",
    "autonoetic.planning.drift",
    "autonoetic.plans.config",
    "autonoetic.scheduling.config",
    "autonoetic.suggestions.generator",
    "autonoetic.suggestions.needs.config",
    "autonoetic.timing.config",
    "autonoetic.world_state.authority",
)

REGISTERED: list[Path] = []


def config_dir() -> Path:
    return Path(os.environ.get(ENV_CONFIG_DIR) or SOURCE_ROOT / "config")


def config_path(folder: str, name: str) -> Path:
    """A loader's default file, ``<config dir>/<folder>/<name>``; registered for the check."""
    path = config_dir() / folder / name
    REGISTERED.append(path)
    return path


def main() -> int:
    # Run as ``-m``, this module is ``__main__``: the loaders register in ``autonoetic.paths``.
    registered: list[Path] = importlib.import_module("autonoetic.paths").REGISTERED
    failed = []
    for module in CONFIG_MODULES:
        try:
            importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001 - a module that reads its file at import
            failed.append(f"{module}: {type(exc).__name__}: {exc}")
    for line in failed:
        print(f"cannot import {line}", file=sys.stderr)
    if failed:
        return 1
    missing = [p for p in registered if not p.is_file()]
    for path in missing:
        print(f"missing configuration file: {path}", file=sys.stderr)
    print(f"{len(registered) - len(missing)} of {len(registered)} configuration files present")
    # The prompt files: every file in the manifest is there and matches it.
    from autonoetic.llm_gateway.prompts import manifest, prompt_text, prompts_dir

    files = list(manifest().get("files", {}))
    bad = []
    for relative in files:
        prompt_id, name = relative.split("/", 1)
        try:
            prompt_text(prompt_id, name)
        except Exception as exc:  # noqa: BLE001 - reported, then the check fails
            bad.append(f"{relative}: {type(exc).__name__}")
    for line in bad:
        print(f"prompt file: {line}", file=sys.stderr)
    print(f"{len(files) - len(bad)} of {len(files)} prompt files present in {prompts_dir()}")
    return 1 if missing or bad or not registered or not files else 0


if __name__ == "__main__":
    raise SystemExit(main())
