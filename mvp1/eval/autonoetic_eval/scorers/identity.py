"""E04 entity resolution on DS5a ``identity_gold``: pairwise precision, recall and F1, B-cubed,
the false-merge rate, and the identity policy's bands.

Outputs: ``{"clusters": {mention_id: cluster label}, "bands": {pair_id: band}}``. A cluster
label is whatever the system calls the entity a mention resolved to; two mentions are merged
when they share one. ``bands`` (optional) is the policy's decision for each gold pair:
``merge`` (automatic), ``ask_user`` or ``distinct``.

* **Pairwise**, over the gold pairs: a pair the gold says is one person is a true positive
  when the system merged it, or asked the user about it (band ``ask_user``): the simulated user
  accepts an ask about one person and declines one about two (team decision of 2026-12-23:
  REQ-4.8-03 lets a name-only pair reach an ask at most). ``auto_pairwise_*`` count automatic
  merges only, the measure before that decision. A pair of different people the system
  merged is a **false merge**; the false-merge rate is false merges over gold
  different-person pairs (target ≤ 2%, provisional).
* **B-cubed**, over the gold mentions: each mention's precision and recall between its gold
  entity's mentions and its predicted cluster's. A mention with no prediction scores 0.
* **Bands**: accuracy of the policy's band against the gold band; ``ask_band_auto_merges``
  counts gold ``ask_user`` pairs the system merged automatically (a personal address must be
  asked about, §5.2).
* **Name-exact baseline** (the main plan's E04 baseline): merge every mention with the same
  display name.

Headline ``score``: pairwise F1.
"""

from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import mean, norm, prf, ratio

METRIC = "E04"
GOLD = "mvp2/gold/identity.jsonl"


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("identity")


def _mentions(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        for side in ("a", "b"):
            out.setdefault(str(row[side]["mention_id"]), row[side])
    return out


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    clusters: dict[str, str] = {str(k): str(v) for k, v in (outputs.get("clusters") or {}).items()}
    bands: dict[str, str] = dict(outputs.get("bands") or {})

    def merged(row: dict[str, Any]) -> bool:
        a, b = str(row["a"]["mention_id"]), str(row["b"]["mention_id"])
        return a in clusters and b in clusters and clusters[a] == clusters[b]

    same = [r for r in rows if r["same"]]
    different = [r for r in rows if not r["same"]]

    def asked(row: dict[str, Any]) -> bool:
        return bands.get(str(row["pair_id"])) == "ask_user"

    automatic = sum(1 for r in same if merged(r))
    accepted = sum(1 for r in same if not merged(r) and asked(r))
    false_merges = sum(1 for r in different if merged(r))  # a declined ask merges nothing
    pairwise = prf(automatic + accepted, automatic + accepted + false_merges, len(same))
    auto_pairwise = prf(automatic, automatic + false_merges, len(same))

    mentions = _mentions(rows)
    entity = {m: str(row["entity"]) for m, row in mentions.items()}
    precision: list[float] = []
    recall: list[float] = []
    for mention, gold_entity in entity.items():
        gold_cluster = {m for m, e in entity.items() if e == gold_entity}
        if mention not in clusters:
            precision.append(0.0)
            recall.append(0.0)
            continue
        predicted = {m for m in entity if clusters.get(m) == clusters[mention]}
        overlap = len(gold_cluster & predicted)
        precision.append(overlap / len(predicted))
        recall.append(overlap / len(gold_cluster))
    b3_precision, b3_recall = mean(precision), mean(recall)
    b3_f1 = (
        round(2 * b3_precision * b3_recall / (b3_precision + b3_recall), 4)
        if b3_precision + b3_recall
        else 0.0
    )
    banded = [r for r in rows if str(r["pair_id"]) in bands]
    ask = [r for r in rows if r["band"] == "ask_user"]
    return {
        "score": pairwise["f1"],
        "pairs": len(rows),
        "mentions": len(mentions),
        "pairwise_precision": pairwise["precision"],
        "pairwise_recall": pairwise["recall"],
        "pairwise_f1": pairwise["f1"],
        "accepted_asks": accepted,
        "auto_pairwise_precision": auto_pairwise["precision"],
        "auto_pairwise_recall": auto_pairwise["recall"],
        "auto_pairwise_f1": auto_pairwise["f1"],
        "bcubed_precision": b3_precision,
        "bcubed_recall": b3_recall,
        "bcubed_f1": b3_f1,
        "false_merges": false_merges,
        "false_merge_rate": ratio(false_merges, len(different)),
        "band_accuracy": ratio(
            sum(1 for r in banded if bands[str(r["pair_id"])] == r["band"]), len(rows)
        ),
        "ask_band_auto_merges": sum(
            1 for r in ask if bands.get(str(r["pair_id"])) == "merge" or (not bands and merged(r))
        ),
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "clusters": {m: row["entity"] for m, row in _mentions(rows).items()},
        "bands": {str(r["pair_id"]): r["band"] for r in rows},
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"clusters": {}, "bands": {}}


def name_exact_baseline(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge every mention that has the same display name (main plan, E04 baseline)."""
    clusters = {
        m: f"name:{norm(row['name'])}" if row.get("name") else f"mention:{m}"
        for m, row in _mentions(rows).items()
    }
    bands = {
        str(r["pair_id"]): "merge"
        if clusters[r["a"]["mention_id"]] == clusters[r["b"]["mention_id"]]
        else "distinct"
        for r in rows
    }
    return {"clusters": clusters, "bands": bands}
