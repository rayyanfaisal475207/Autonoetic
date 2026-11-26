"""The shared ext-contract fixtures (extension plan module M02) validate as they claim."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.schema_export import EXT_CONTRACTS

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "ext"


def _load_builder() -> Any:
    spec = importlib.util.spec_from_file_location(
        "build_ext_fixtures", ROOT / "scripts" / "build_ext_fixtures.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixtures() -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*.json"))]


def test_committed_fixtures_are_current() -> None:
    assert _load_builder().main(["--check"]) == 0


def test_fixture_set_covers_the_plan() -> None:
    ids = {f["id"] for f in _fixtures()}
    required = {
        "metadata-only-visit",
        "full-processing-visit",
        "private-level-event",
        "metadata-with-readable-text",
        "forbidden-password-field",
        "stale-consent-epoch",
        "revoked-device",
        "duplicate-batch",
        "content-without-metadata",
        "content-tombstoned",
        "content-oversized",
        "feedback-save",
        "disconnect-stop-collection",
        "disconnect-stop-and-exclude",
        "disconnect-stop-and-delete",
        "deletion-item",
        "deletion-site",
        "deletion-period",
        "deletion-all",
        "token-unsupported-contract",
    }
    assert required <= ids, required - ids


@pytest.mark.parametrize("item", _fixtures(), ids=lambda f: f["id"])
def test_fixture_validates_as_declared(item: dict[str, Any]) -> None:
    assert item["contract"] in EXT_CONTRACTS
    assert item["expect"]["schema"] in {"valid", "invalid"}
    assert item["expect"]["ajv"] in {"valid", "invalid"}
    if item["expect"]["code"] is not None:
        ErrorCode(item["expect"]["code"])
    adapter: TypeAdapter[Any] = TypeAdapter(EXT_CONTRACTS[item["contract"]])
    if item["expect"]["schema"] == "valid":
        adapter.validate_python(item["payload"])
    else:
        with pytest.raises(ValidationError):
            adapter.validate_python(item["payload"])
