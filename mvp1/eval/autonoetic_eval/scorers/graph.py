"""E05 graph quality on DS5b relation gold: relation precision and recall, status accuracy
(current, former, possible) and temporal validity accuracy.

Outputs: ``{"relations": [{"subject", "predicate", "object", "qualifier", "status",
"valid_from", "valid_to", "owner"}]}``, the relations the world model holds at the end of the
world. A relation matches gold on (subject, predicate, object), each predicted relation at
most one gold relation. The qualifier is a free-text label ("co-supervisor", "StudySync FYP
group") no extraction says word for word, so it only decides which of two gold relations
with the same subject, predicate and object a prediction is (``client sponsor`` or ``UAT
lead``). The object of a commitment is its action text, and an object gold names in words
("the web client") is text too: it matches when one side's content words are all in the
other's ("share the revision schedule" in "Maryam will share the
revision schedule with the study group").

* precision, recall, F1 over those keys (target P ≥ 0.8, provisional);
* ``status_accuracy``: matched relations with the gold status;
* ``validity_accuracy``: matched relations whose ``valid_from`` and ``valid_to`` fall on the
  gold days (an open interval must stay open);
* ``owner_accuracy``: matched relations with the gold owner ("Ali's supervisor" vs "my
  supervisor").

Headline ``score``: F1.

The score depends only on the set of predicted relations, never on their order (QUAL-06): the
graph lists relations by database IDs, which a new run draws afresh.

* Predictions with the same key are one relation's versions (the world model keeps a former
  version beside the current one). The latest stands for the relation: the latest
  ``valid_from``, then an open interval, then ``current`` before ``possible`` before
  ``former``.
* The predictions are sorted by their content before pairing, so a tie between two
  candidates always goes the same way.
"""

import re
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


_STATUS_RANK = {"former": 0, "possible": 1, "current": 2}


def _latest(row: dict[str, Any]) -> tuple[str, bool, int]:
    """Which of one relation's versions stands for it: the highest sorts last."""
    return (
        str(row.get("valid_from") or ""),
        not row.get("valid_to"),
        _STATUS_RANK.get(str(row.get("status")), -1),
    )


def _content(row: dict[str, Any]) -> tuple[str, ...]:
    return tuple(str(row.get(field) or "") for field in FIELDS)


def _day(value: object) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value)).date().isoformat()


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset({"a", "an", "the", "of", "for", "to", "on", "in", "at", "and", "is", "by"})


def _words(value: object) -> set[str]:
    return {w for w in _WORD.findall(str(value or "").casefold()) if w not in _STOP}


def _same_object(gold: dict[str, Any], given: dict[str, Any]) -> bool:
    if norm(gold["object"]) == norm(given["object"]):
        return True
    if gold["predicate"] != "commitment" and " " not in str(gold["object"]).strip():
        return False  # a world ID (a person, a project) is matched exactly
    a, b = _words(gold["object"]), _words(given["object"])
    return bool(a) and bool(b) and (a <= b or b <= a)


def _label_fit(gold: dict[str, Any], given: dict[str, Any]) -> float:
    a, b = _words(gold.get("qualifier")), _words(given.get("qualifier"))
    if norm(gold.get("qualifier") or "") == norm(given.get("qualifier") or ""):
        return 2.0
    return len(a & b) / len(a | b) if a and b else 0.0


def match(
    rows: list[dict[str, Any]], predicted: list[dict[str, Any]]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Gold and predicted relations paired one to one (see the module docstring): for each
    gold relation, the unused prediction with its subject, predicate and object that fits its
    qualifier best; the gold relations whose qualifier is matched exactly go first."""
    used: set[int] = set()
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    candidates = {
        id(g): [
            (i, p)
            for i, p in enumerate(predicted)
            if str(p["subject"]) == str(g["subject"])
            and str(p["predicate"]) == str(g["predicate"])
            and _same_object(g, p)
        ]
        for g in rows
    }
    order = sorted(
        rows, key=lambda g: -max((_label_fit(g, p) for _, p in candidates[id(g)]), default=-1)
    )
    for g in order:
        free = [(i, p) for i, p in candidates[id(g)] if i not in used]
        if not free:
            continue
        i, p = max(free, key=lambda item: _label_fit(g, item[1]))
        used.add(i)
        pairs.append((g, p))
    return pairs


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    unique: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in sorted(outputs.get("relations") or [], key=_content):
        kept = unique.get(key(row))
        if kept is None or _latest(row) > _latest(kept):
            unique[key(row)] = row
    predicted = sorted(unique.values(), key=_content)
    expected = {key(r): r for r in rows}
    matched = match(list(expected.values()), predicted)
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
