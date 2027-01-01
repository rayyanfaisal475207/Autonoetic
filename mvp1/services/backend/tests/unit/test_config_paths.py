"""Configuration and prompt files reach the container image (MVP3 R1).

Every loader takes its default file from ``autonoetic.paths.config_path``, under one root
the image sets; the Dockerfile copies the whole ``config/`` tree and the prompts. CI also
runs ``python -m autonoetic.paths`` inside the built image.
"""

import re
import subprocess
import sys
from pathlib import Path

from autonoetic import paths

BACKEND = Path(__file__).resolve().parents[2]
DOCKERFILE = BACKEND / "Dockerfile"
PACKAGE = BACKEND / "autonoetic"


def _uses_config_path() -> set[str]:
    found = set()
    for path in PACKAGE.rglob("*.py"):
        if path.name == "paths.py" and path.parent == PACKAGE:
            continue
        if re.search(r"\bconfig_path\(", path.read_text("utf-8")):
            module = path.relative_to(BACKEND).with_suffix("").as_posix().replace("/", ".")
            found.add(module)
    return found


def test_every_module_that_reads_a_config_file_is_checked() -> None:
    assert _uses_config_path() == set(paths.CONFIG_MODULES)


def test_no_loader_finds_its_file_from_its_own_location() -> None:
    # Once installed without --editable (the image), __file__ is inside the virtual env.
    offenders = [
        str(path.relative_to(BACKEND))
        for path in PACKAGE.rglob("*.py")
        if re.search(r'parents\[\d\]\s*/\s*"(config|prompts)"', path.read_text("utf-8"))
    ]
    assert offenders == []


def test_the_image_copies_all_of_config_and_the_prompts_and_sets_the_roots() -> None:
    text = DOCKERFILE.read_text("utf-8")
    assert re.search(r"^COPY config config$", text, re.M)
    assert re.search(r"^COPY prompts prompts$", text, re.M)
    assert "COPY --from=build /app/config /app/config" in text
    assert "COPY --from=build /app/prompts /app/prompts" in text
    assert re.search(r"^ENV AUTONOETIC_CONFIG_DIR=/app/config$", text, re.M)
    assert re.search(r"^ENV AUTONOETIC_PROMPTS_DIR=/app/prompts$", text, re.M)
    # Nothing copies config/ folder by folder, so a new folder can't be left out.
    assert not re.search(r"^COPY config/", text, re.M)
    dockerignore = (BACKEND.parents[1] / ".dockerignore").read_text("utf-8").split()
    assert not {"config", "prompts", "config/**", "prompts/**"} & set(dockerignore)


def test_every_default_file_exists_in_the_checkout() -> None:
    result = subprocess.run(  # noqa: S603 - this interpreter, fixed arguments
        [sys.executable, "-m", "autonoetic.paths"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "configuration files present" in result.stdout


def test_the_root_can_be_moved(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(paths.ENV_CONFIG_DIR, str(tmp_path))
    assert paths.config_dir() == tmp_path
    assert paths.config_path("models", "registry.yaml") == tmp_path / "models" / "registry.yaml"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "autonoetic.paths"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
        env={**__import__("os").environ, paths.ENV_CONFIG_DIR: str(tmp_path)},
    )
    assert result.returncode == 1  # an empty root: the check fails
