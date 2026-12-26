"""MVP 3 contracts in the OpenAPI document, and the workers' event version rule (M3-00)."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.events import (
    EventEnvelope,
    EventType,
    UnsupportedSchemaVersionError,
)
from autonoetic_contracts.schema_export import MVP3_API_COMPONENTS

from autonoetic.api.app import create_app
from autonoetic.api.openapi_contracts import add_contract_components, contract_components
from autonoetic.config import Settings
from autonoetic.workers.runtime import handle_event, handle_graph_event


def test_the_openapi_document_carries_the_mvp3_contracts() -> None:
    schemas = create_app(Settings(environment="test")).openapi()["components"]["schemas"]
    for model in MVP3_API_COMPONENTS:
        assert model.__name__ in schemas
    assert schemas["PlanProposal"]["properties"]["sessions"]["items"] == {
        "$ref": "#/components/schemas/PlanSession"
    }
    # The brief's milestone keeps its name; the goal's milestone is GoalMilestone.
    assert "Milestone" in schemas and "GoalMilestone" in schemas


def test_the_document_is_built_once() -> None:
    app = create_app(Settings(environment="test"))
    assert app.openapi() is app.openapi()


def test_a_component_clash_fails_the_export() -> None:
    document: dict[str, Any] = {"components": {"schemas": {"Goal": {"type": "string"}}}}
    with pytest.raises(ValueError, match="'Goal' differs"):
        add_contract_components(document)


def test_identical_components_are_shared() -> None:
    same = contract_components()["TemporalPrecision"]
    document: dict[str, Any] = {"components": {"schemas": {"TemporalPrecision": same}}}
    assert add_contract_components(document)["components"]["schemas"]["TemporalPrecision"] is same


def test_a_route_that_returns_a_contract_shares_its_component() -> None:
    """The goal routes return ``Goal``: FastAPI's schema of it is the contract's (M3-05)."""
    schemas = create_app(Settings(environment="test")).openapi()["components"]["schemas"]
    assert schemas["GoalSummaryOut"]["properties"]["goal"] == {"$ref": "#/components/schemas/Goal"}
    assert schemas["Goal"]["required"] == contract_components()["Goal"]["required"]


def _envelope_json(schema_version: str) -> str:
    event = EventEnvelope.create(
        event_id=UUID("0190f5c9-0000-7000-8000-000000000003"),
        event_type=EventType.FACT_VERSION_CREATED,
        user_id=UUID("0190f5c9-0000-7000-8000-000000000001"),
        aggregate_type="fact",
        aggregate_id=UUID("0190f5c9-0000-7000-8000-000000000002"),
        aggregate_version=1,
        occurred_at=datetime(2026, 12, 26, tzinfo=UTC),
    )
    return json.dumps(event.model_dump(mode="json") | {"schema_version": schema_version})


@pytest.mark.parametrize("task", [handle_event, handle_graph_event])
def test_workers_refuse_an_unknown_major_without_retrying(task: Any) -> None:
    assert UnsupportedSchemaVersionError in task.dont_autoretry_for
    with pytest.raises(UnsupportedSchemaVersionError):
        task.run(_envelope_json("2.0"))  # refused before any store is opened
