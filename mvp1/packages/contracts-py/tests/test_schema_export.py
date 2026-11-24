import json
from pathlib import Path

from autonoetic_contracts import CONTRACTS_VERSION
from autonoetic_contracts.schema_export import PUBLIC_CONTRACTS, check, render, write

COMMITTED = Path(__file__).resolve().parents[2] / "contracts-ts" / "schemas"


def test_render_is_deterministic() -> None:
    assert render() == render()


def test_every_public_contract_is_exported() -> None:
    files = render()
    index = json.loads(files["index.json"])
    assert index["contracts_version"] == CONTRACTS_VERSION
    assert len(index["schemas"]) == len(PUBLIC_CONTRACTS)
    for name in PUBLIC_CONTRACTS:
        schema = json.loads(files[f"{name}.schema.json"])
        assert schema["$id"].endswith(name)


def test_committed_schemas_have_no_drift() -> None:
    assert check(COMMITTED) == []


def test_check_detects_drift(tmp_path: Path) -> None:
    write(tmp_path)
    assert check(tmp_path) == []
    (tmp_path / "fact-proposal.schema.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "unexpected.json").write_text("{}\n", encoding="utf-8")
    assert check(tmp_path) == ["fact-proposal.schema.json", "unexpected.json"]
