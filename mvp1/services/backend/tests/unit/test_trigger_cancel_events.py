"""The SQL cancellation writes events in the schema version the contracts name (0056)."""

import importlib.util
from pathlib import Path

from autonoetic_contracts.events import EVENT_SCHEMA_VERSION

MIGRATION = (
    Path(__file__).parents[2] / "autonoetic/db/migrations/versions/0056_trigger_cancel_events.py"
)


def test_the_migration_writes_the_event_schema_version_of_the_contracts() -> None:
    spec = importlib.util.spec_from_file_location("m0056", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # A schema bump needs a migration that rewrites cancel_scheduled_notifications too.
    assert module.EVENT_SCHEMA_VERSION == EVENT_SCHEMA_VERSION
