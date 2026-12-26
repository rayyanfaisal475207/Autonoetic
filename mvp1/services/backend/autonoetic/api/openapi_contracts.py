"""Shared contracts in the OpenAPI document before any route serves them (MVP 3, M3-00).

Contracts come first (QUAL-07): the MVP 3 schemas (``schema_export.MVP3_API_COMPONENTS``) are
added to ``components.schemas`` so the generated TypeScript client has their types while the
routes that will serve them are still being built. A route that later returns one of them
reuses the same component.

A name the routes already define is kept only if it is the same schema; a different schema
under the same name fails the export instead of silently replacing either. FastAPI leaves out
``"default": null``, which says nothing the nullable type does not, so that alone is no
difference.
"""

from typing import Any

from autonoetic_contracts.schema_export import MVP3_API_COMPONENTS
from pydantic.json_schema import models_json_schema

REF_TEMPLATE = "#/components/schemas/{model}"


def contract_components() -> dict[str, Any]:
    """The contracts' schemas and every schema they reference, keyed by component name."""
    _, top = models_json_schema(
        [(model, "validation") for model in MVP3_API_COMPONENTS], ref_template=REF_TEMPLATE
    )
    defs: dict[str, Any] = top.get("$defs", {})
    return defs


def _without_null_defaults(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {
            key: _without_null_defaults(value)
            for key, value in schema.items()
            if not (key == "default" and value is None)
        }
    return [_without_null_defaults(v) for v in schema] if isinstance(schema, list) else schema


def add_contract_components(document: dict[str, Any]) -> dict[str, Any]:
    """Add the contract components to an OpenAPI ``document`` in place, and return it."""
    schemas: dict[str, Any] = document.setdefault("components", {}).setdefault("schemas", {})
    for name, schema in contract_components().items():
        existing = schemas.get(name)
        if existing is None:
            schemas[name] = schema
        elif _without_null_defaults(existing) != _without_null_defaults(schema):
            raise ValueError(
                f"OpenAPI component {name!r} differs between the routes and the contracts"
            )
    return document
