"""The prompt versions are recorded at deployment (REQ-4.22-14, MVP3 R1): the bootstrap step
writes one ``prompts.deployed`` audit row per manifest, with codes only."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from autonoetic.llm_gateway.prompt_catalog import DEPLOYED, manifest_digest, record_deployment
from autonoetic.llm_gateway.prompts import manifest
from tests.integration.helpers import Database

pytestmark = pytest.mark.integration

AT = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


def test_tc_4_22_14_the_deployment_records_its_prompt_versions_once(database: Database) -> None:
    with database.owner.begin() as conn:
        before = conn.scalar(
            text("SELECT count(*) FROM audit_log WHERE action = :a"), {"a": DEPLOYED}
        )
    first = record_deployment(database.owner, AT)
    again = record_deployment(database.owner, AT)
    with database.owner.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT actor, user_id, target_type, details FROM audit_log "
                "WHERE action = :a ORDER BY created_at DESC"
            ),
            {"a": DEPLOYED},
        ).all()
    assert (first or before) and not again  # one row per manifest, however often it starts
    assert len(rows) == max(before or 0, 1)
    actor, user_id, target_type, details = rows[0]
    assert (actor, user_id, target_type) == ("system", None, "prompt_manifest")
    assert details["manifest"] == manifest_digest(manifest())
    assert any(v.startswith("grounded-answer@2:") for v in details["versions"])
