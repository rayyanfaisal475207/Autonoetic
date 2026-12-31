"""M3-20: a model-free MVP 3 run is recorded as a condition D row the evaluation view reads."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.api.routes_eval import proactive
from sqlalchemy import text

from autonoetic_eval.mvp3 import conditions, run

pytestmark = pytest.mark.integration


def test_a_recorded_mvp3_run_shows_as_tiles_in_the_view(dev01_mvp3: Path, database: Any) -> None:
    entry = run.evaluate(dev01_mvp3, [conditions.Mvp3Condition.D])
    url = database.eval.url.render_as_string(hide_password=False)
    run_id = run.record(url, entry, datetime.now(UTC))

    with database.owner.connect() as conn:
        row = conn.execute(
            text(
                "SELECT r.condition, r.model_keys, r.metrics, d.dataset, d.partition"
                " FROM eval_runs r JOIN dataset_versions d ON d.id = r.dataset_version_id"
                " WHERE r.id::text = :i"
            ),
            {"i": run_id},
        ).one()
    assert row[0] == "D" and row[1] == {"models": "none (model-free)"}
    assert row[4] == "development"
    view = proactive(row[2])
    assert view is not None and view.invariants_passed is True
    assert {t.metric for t in view.tiles} == {"E14", "E17", "E18", "E19", "E20", "E22", "E23"}
    statuses = {t.metric: t.status for t in view.tiles}
    assert statuses["E18"] == "measured" and statuses["E22"] == "measured"
    assert statuses["E23"] == "measured"
    assert len(view.invariants) == 6
