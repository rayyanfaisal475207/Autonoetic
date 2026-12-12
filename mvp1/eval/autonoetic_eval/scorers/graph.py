"""E05 graph quality on DS5b relation gold: relation precision and recall, status accuracy
(current, former, possible) and temporal validity accuracy.

Outputs: ``{"relations": [{"subject", "predicate", "object", "qualifier", "status",
"valid_from", "valid_to", "owner"}]}``, the relations the world model holds at the end of the
world. A relation matches gold on (subject, predicate, object, qualifier); the object of a
commitment is its action text, compared without case or spacing.

* precision, recall, F1 over those keys (target P ≥ 0.8, provisional);
* ``status_accuracy``: matched relations with the gold status;
* ``validity_accuracy``: matched relations whose ``valid_from`` and ``valid_to`` fall on the
  gold days (an open interval must stay open);
* ``owner_accuracy``: matched relations with the gold owner ("Ali's supervisor" vs "my
  supervisor").

Headline ``score``: F1.
"""

from datetime import datetime
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import norm, prf, ratio

METRIC = "E05"
GOLD = "mvp2/gold/relations.jsonl"
FIELDS = (
    "subject",
    "predicate",
    "object",
    "qualifier",
    "status",
    "valid_from",
    "valid_to",
    "owner",
)


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("relations")


def key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row["subject"]),
        str(row["predicate"]),
        norm(row["object"]),
        norm(row.get("qualifier") or ""),
    )


def _day(value: object) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value)).date().isoformat()


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    predicted: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in outputs.get("relations") or []:
        predicted.setdefault(key(row), row)
    expected = {key(r): r for r in rows}
    matched = [(expected[k], predicted[k]) for k in expected if k in predicted]
    found = prf(len(matched), len(predicted), len(expected))
    return {
        "score": found["f1"],
        "relations": len(expected),
        "predicted": len(predicted),
        "precision": found["precision"],
        "recall": found["recall"],
        "f1": found["f1"],
        "status_accuracy": ratio(
            sum(1 for g, p in matched if p.get("status") == g["status"]), len(expected)
        ),
        "validity_accuracy": ratio(
            sum(
                1
                for g, p in matched
                if _day(p.get("valid_from")) == _day(g["valid_from"])
                and _day(p.get("valid_to")) == _day(g["valid_to"])
            ),
            len(expected),
        ),
        "owner_accuracy": ratio(
            sum(1 for g, p in matched if p.get("owner") == g["owner"]), len(expected)
        ),
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"relations": [{f: r.get(f) for f in FIELDS} for r in rows]}


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"relations": []}
