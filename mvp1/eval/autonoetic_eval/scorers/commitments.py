"""Commitment F1 (owner, action, due) on DS5b's commitment rows (MVP2 7; mvp2/README.md §12
"Commitments": F1 ≥ 0.7, provisional).

Outputs: ``{"commitments": [{"id", "commitment_id", "owner", "owner_uncertain", "due"}]}``,
every commitment the system holds at the end of the world: ``id`` is the system's own,
``commitment_id`` the world commitment (relation gold ``relation_id``) it stands for, or null
when it stands for none; ``owner`` a world person or null; ``due`` an ISO date or null.

A commitment matches a gold row on the key E21 uses for commitments (``scorers.brief``): the
owner (or an uncertain owner), the action and the due date. Here the action is the world
commitment itself, so a system's wording of it doesn't matter, only which commitment it is.
An uncertain owner is ``owner_uncertain`` true or no owner, on either side: a gold row whose
text names nobody, or names someone two people share, expects an uncertain owner.

* **precision, recall, F1** over the distinct keys (headline: F1). A commitment that stands for
  no world commitment has a key of its own, so it counts against precision;
* ``action_*``: the same with the action alone (what E02's quote match measures);
* ``owner``: for each gold row found, whether the owner is right (named and the gold's, or
  uncertain where the gold expects that), ``wrong`` (another person) or ``uncertain`` where
  the text names the owner; ``silent_assignments`` counts owners given where the text names
  nobody (REQ-4.12-08: must be 0);
* ``due_accuracy``: found rows with the gold due date (or none where the gold has none).

Gold rows are the commitments the app can read: stated in a document, or in an email it could
read (``Mvp2World.learned_at``). Drive-only rows are counted apart.
"""

from collections import Counter
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import prf, ratio

METRIC = "commitments"
GOLD = "mvp2/gold/relations.jsonl"
UNCERTAIN = "uncertain"


def readable(row: dict[str, Any], learned: set[str]) -> bool:
    for evidence in row["evidence"]:
        if evidence.get("kind") == "document":
            return True
        if evidence.get("kind") == "email" and str(evidence.get("source")) in learned:
            return True
    return False


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    learned = set(world.learned_at)
    return [
        r
        for r in world.gold("relations")
        if r["predicate"] == "commitment" and readable(r, learned)
    ]


def _owner(owner: object, uncertain: object) -> str:
    return UNCERTAIN if uncertain or not owner else str(owner)


def gold_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        _owner(row.get("owner"), row.get("owner_uncertain")),
        str(row["relation_id"]),
        str(row.get("due") or ""),
    )


def key(item: dict[str, Any]) -> tuple[str, str, str]:
    action = str(item.get("commitment_id") or f"none:{item.get('id')}")
    return (
        _owner(item.get("owner"), item.get("owner_uncertain")),
        action,
        str(item.get("due") or ""),
    )


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    given = outputs.get("commitments") or []
    expected = {gold_key(r) for r in rows}
    predicted = {key(c) for c in given}
    found = prf(len(expected & predicted), len(predicted), len(expected))
    actions = {str(r["relation_id"]) for r in rows}
    said = {key(c)[1] for c in given}
    action = prf(len(actions & said), len(said), len(actions))
    owner: Counter[str] = Counter()
    due_right = 0
    by_row: dict[str, list[dict[str, Any]]] = {}
    for item in given:
        if item.get("commitment_id"):
            by_row.setdefault(str(item["commitment_id"]), []).append(item)
    for row in rows:
        held = by_row.get(str(row["relation_id"]))
        if not held:
            continue
        want = gold_key(row)
        # The best of what the system holds for this row: the full key if any has it.
        best = next((c for c in held if key(c) == want), held[0])
        got = key(best)[0]
        if row.get("owner") is None:
            owner["nobody:" + ("kept_uncertain" if got == UNCERTAIN else "assigned")] += 1
        elif row.get("owner_uncertain"):
            owner["ambiguous:" + ("uncertain" if got == UNCERTAIN else "named")] += 1
        else:
            verdict = "uncertain" if got == UNCERTAIN else "correct" if got == want[0] else "wrong"
            owner["named:" + verdict] += 1
        due_right += int(str(best.get("due") or "") == want[2])
    matched_actions = len(actions & said)
    named = sum(v for k, v in owner.items() if k.startswith("named:"))
    return {
        "score": found["f1"],
        "commitments": len(rows),
        "predicted": len(predicted),
        "precision": found["precision"],
        "recall": found["recall"],
        "f1": found["f1"],
        "action_precision": action["precision"],
        "action_recall": action["recall"],
        "action_f1": action["f1"],
        "owner": dict(sorted(owner.items())),
        "owner_accuracy_named": ratio(owner["named:correct"], named),
        "silent_assignments": owner["nobody:assigned"],
        "due_accuracy": ratio(due_right, matched_actions),
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "commitments": [
            {
                "id": r["relation_id"],
                "commitment_id": r["relation_id"],
                "owner": None if r.get("owner_uncertain") else r.get("owner"),
                "owner_uncertain": bool(r.get("owner_uncertain") or not r.get("owner")),
                "due": r.get("due"),
            }
            for r in rows
        ]
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"commitments": []}
