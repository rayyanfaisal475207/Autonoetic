"""Which MVP 3 stage the run can score from the product, and which is ``not_available``.

A stage whose module is not on ``main`` has its scorer (tested on hand-made records) and its
adapter (tested against the M3-00 contract), and the run marks it ``not_available``: no number
is reported for the product, and nothing stands in for it. The reference systems (condition D
and its ablations) are scored for every measure regardless, so the plumbing is always checked.

A ``database`` stage reads the user's tables: it is measured when the run replays each world into
a fresh database (``--database``), and ``needs_database`` otherwise, so the model-free run and CI
are unchanged.

``modules`` names the package each stage lands in; when one appears on ``main`` without its
stage being wired here, the run says so (``unwired``), so a landed module is never silently
left out.
"""

from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any


@dataclass(frozen=True)
class Stage:
    name: str
    owner: str  # the WORK_PLAN module
    metrics: tuple[str, ...]
    modules: tuple[str, ...]  # the backend package(s) it lands in
    product: str  # "model_free": the run drives it; "database": needs a database replay; "none"
    note: str


STAGES = (
    Stage(
        "need",
        "M3-10",
        ("E17",),
        ("autonoetic.suggestions.needs",),
        "database",
        "Need Detector v1 runs on a database replay of the world (mvp3.need_replay, --database):"
        " every case's pass at its moment, as the scheduler's tick runs it; without a database"
        " the stage needs one",
    ),
    Stage(
        "suggestion",
        "M3-11",
        ("E19",),
        ("autonoetic.suggestions.generator", "autonoetic.suggestions.ranker"),
        "model_free",
        "the pure generator and ranker run on gold upstream records (mvp3.product_suggestions);"
        " the gates read the user's tables and are tested on the database",
    ),
    Stage(
        "timing",
        "M3-12",
        ("E18", "E20", "E14"),
        ("autonoetic.timing.engine",),
        "model_free",
        "the pure Timing Engine runs on gold upstream records (mvp3.product_timing)",
    ),
    Stage(
        "notifications",
        "M3-13",
        ("E20",),
        ("autonoetic.notifications.schedule", "autonoetic.notifications.policy"),
        "model_free",
        "the pure delivery policy (mode budgets, one per topic in 24 h, the insight cap) runs on"
        " the Timing Engine's decisions (mvp3.product_notifications); the durable schedule and"
        " revalidation at delivery read the user's tables and are tested on the database",
    ),
    Stage(
        "planning",
        "M3-06, M3-08",
        ("E22", "E14"),
        ("autonoetic.planning",),
        "model_free",
        "the pure planning engine (M3-06) runs on the gold planning cases"
        " (mvp3.product_planning), with M3-09's check-ins and conflicts (mvp3.product_drift);"
        " the Planning Agent's tools (M3-08) read the user's tables and are tested on the"
        " database",
    ),
    Stage(
        "drift",
        "M3-09",
        ("E23",),
        ("autonoetic.planning.drift", "autonoetic.goals.drift"),
        "model_free",
        "the pure drift rules and goal competitions run on the world's goals, activity and"
        " refused plan suggestions (mvp3.product_drift); the need rules, check-in job and"
        " answers read the user's tables and are tested on the database",
    ),
    Stage(
        "behaviour",
        "M3-07",
        ("E14",),
        ("autonoetic.behaviour",),
        "database",
        "the observation service recomputes on the same replay before each case's pass, and"
        " the observations scheduling may use then are recorded with their status (E14's"
        " observations); without a database the stage needs one",
    ),
)

# Each measure, and the stages a product number for it needs.
MEASURES: dict[str, tuple[str, ...]] = {
    "E14": ("timing", "planning", "behaviour"),
    "E17": ("need",),
    "E18": ("timing",),
    "E19": ("suggestion",),
    "E20": ("timing", "notifications"),
    # E22's drift and competing cases need M3-09's check-ins and conflicts (the drift stage).
    # E23 is all M3-09's.
    "E22": ("planning", "drift"),
    "E23": ("drift",),
}


def _present(module: str) -> bool:
    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def availability(*, database: bool = False) -> dict[str, Any]:
    """Each stage's status. ``database``: the run replays the worlds into a database, so the
    stages that read the user's tables are measured too."""
    out: dict[str, Any] = {}
    for stage in STAGES:
        on_main = all(_present(m) for m in stage.modules)
        if stage.product == "model_free" and on_main:
            status = "measured"
        elif stage.product == "database" and on_main:
            status = "measured" if database else "needs_database"
        elif on_main:
            status = "unwired"
        else:
            status = "not_available"
        out[stage.name] = {
            "owner": stage.owner,
            "metrics": list(stage.metrics),
            "on_main": on_main,
            "status": status,
            "note": stage.note,
        }
    return out


def product_status(metric: str, stages: dict[str, Any]) -> str:
    """``measured`` when every stage the product number needs is measured, ``partial`` when
    some are, ``not_available`` when none is."""
    statuses = [stages[s]["status"] for s in MEASURES[metric]]
    if all(s == "measured" for s in statuses):
        return "measured"
    if any(s == "measured" for s in statuses):
        return "partial"
    return "not_available"
