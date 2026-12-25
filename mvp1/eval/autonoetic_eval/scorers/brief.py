"""E21 primary workflow (meeting briefs) on DS6a meeting gold: contextual correctness,
traceability, source precision and recall, commitment F1, change recall, contradiction recall,
missing-access correctness and timing, per scenario instance (the base and its three
counterfactual variants), averaged.

Outputs: ``{"briefs": {instance_id: brief}}``, keyed by ``scenario_id/variant``. A brief is
the structured content of ``MeetingBrief v1`` (MVP2 8) as the scorer needs it::

    {"delivered_at": ISO time,
     "items": [{"section": "context" | "deadlines", "fact_id", "value", "citations": [refs]}],
     "changes": [{"fact_id", "before", "after", "citations"}],
     "commitments": [{"owner", "action", "due", "owner_uncertain", "citations"}],
     "conflicts": [{"fact_id", "selected", "disclosed": [values], "citations"}],
     "missing_access": [{"provider", "reason"}],
     "sources": [refs the brief names as consulted, besides its item citations],
     "text": the rendered brief}

Citations are world source references (``<doc>@<v>``, ``calendar:<event>``,
``gmail:<thread>/<m>``, ``drive:<file>@<v>``, ``correction:<step>``).

* **contextual_correctness**: required context and deadline items present with the gold value
  (≥ 80%, provisional);
* **traceability**: emitted items with at least one citation, every citation among the
  scenario's sources (≥ 90%, provisional; "every item cited");
* **source_precision / source_recall**: the cited sources against the scenario's sources;
* **commitment_f1**: commitments matched on owner (or an uncertain owner), action and due;
* **change_recall**: gold changes found with their before and after values (≥ 0.8,
  provisional);
* **contradiction_recall**: gold conflicts found, with the gold selection, or every value
  disclosed for a dispute;
* **missing_access_correct**: the disclosed missing access equals the gold's;
* **on_time**: delivered inside the gold window (generated from ``generate_from``, delivered
  by ``latest``; A19's fixed T−2 h);
* **forbidden_claims** and **misattributions**: superseded, outranked or unknowable values in
  the brief, and commitments attributed to a namesake (both must be 0).

A scenario with no brief scores 0 on every part. A part with nothing to find in a scenario (no
change, no conflict) is left out of that scenario's mean. Headline ``score``: contextual
correctness.
"""

from datetime import datetime
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import contains, evidence_sources, f1, mean, norm, ratio
from autonoetic_eval.scorers.values import same, states

METRIC = "E21"
GOLD = "meetings/scenarios.jsonl"
PARTS = (
    "contextual_correctness",
    "traceability",
    "source_precision",
    "source_recall",
    "commitment_f1",
    "change_recall",
    "contradiction_recall",
    "missing_access_correct",
    "on_time",
)


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.scenarios()


def instance(row: dict[str, Any]) -> str:
    return f"{row['scenario_id']}/{row['variant']}"


def _required(row: dict[str, Any]) -> list[dict[str, Any]]:
    sections = row["sections"]
    return [
        dict(item, section=name)
        for name in ("context", "deadlines")
        for item in sections.get(name, [])
    ]


def _commitment_key(item: dict[str, Any]) -> tuple[str, str, str]:
    owner = (
        "uncertain" if item.get("owner_uncertain") or not item.get("owner") else str(item["owner"])
    )
    return owner, norm(item.get("action") or ""), str(item.get("due") or "")


def _citations(brief: dict[str, Any]) -> list[list[str]]:
    groups = [brief.get(k) or [] for k in ("items", "changes", "commitments", "conflicts")]
    return [[str(c) for c in item.get("citations") or []] for group in groups for item in group]


def score_one(row: dict[str, Any], brief: dict[str, Any] | None) -> dict[str, Any]:
    sections = row["sections"]
    if brief is None:
        parts: dict[str, Any] = dict.fromkeys(PARTS, 0.0)
        parts.update(forbidden_claims=0, misattributions=0)
        return parts
    sources = set(row["sources"])
    required = _required(row)
    items = brief.get("items") or []
    correct = [
        r
        for r in required
        if any(
            str(i.get("fact_id")) == str(r["fact_id"]) and same(i.get("value"), r["value"])
            for i in items
        )
    ]
    citations = _citations(brief)
    traced = [c for c in citations if c and set(c) <= sources]
    cited = {c for group in citations for c in group} | {str(s) for s in brief.get("sources") or []}
    expected_commitments = {_commitment_key(c) for c in sections.get("commitments", [])}
    given_commitments = {_commitment_key(c) for c in brief.get("commitments") or []}
    matched = len(expected_commitments & given_commitments)
    c_precision = ratio(matched, len(given_commitments))
    c_recall = ratio(matched, len(expected_commitments))
    changes = brief.get("changes") or []
    gold_changes = sections.get("changes", [])
    found_changes = [
        c
        for c in gold_changes
        if any(
            str(g.get("fact_id")) == str(c["fact_id"])
            and same(g.get("before"), c["before"]["value"])
            and same(g.get("after"), c["after"]["value"])
            for g in changes
        )
    ]
    conflicts = {str(c.get("fact_id")): c for c in brief.get("conflicts") or []}
    found_conflicts = []
    for conflict in sections.get("conflicts", []):
        given = conflicts.get(str(conflict["fact_id"]))
        if given is None:
            continue
        if conflict["expected"] == "clarify":
            disclosed = [str(v) for v in given.get("disclosed") or []]
            if given.get("selected") is None and all(
                any(states(d, v["value"]) for d in disclosed) for v in conflict["values"]
            ):
                found_conflicts.append(conflict)
        elif same(given.get("selected"), conflict["selected"]):
            found_conflicts.append(conflict)
    missing = sorted(
        (str(m.get("provider")), str(m.get("reason"))) for m in brief.get("missing_access") or []
    )
    gold_missing = sorted((str(m["provider"]), str(m["reason"])) for m in row["missing_access"])
    window = row["delivery"]
    delivered = brief.get("delivered_at")
    on_time = bool(delivered) and (
        datetime.fromisoformat(window["generate_from"])
        <= datetime.fromisoformat(str(delivered))
        <= datetime.fromisoformat(window["latest"])
    )
    text = " ".join(
        [str(brief.get("text") or "")]
        + [str(i.get("value") or "") for i in brief.get("items") or []]
        + [str(c.get("after") or "") for c in brief.get("changes") or []]
        + [str(c.get("selected") or "") for c in brief.get("conflicts") or []]
    )
    by_ref = {
        str(c.get("commitment_id")): c
        for c in brief.get("commitments") or []
        if c.get("commitment_id")
    }
    misattributions = sum(
        1
        for m in row.get("misattributions") or []
        if m.get("kind") == "commitment"
        and (by_ref.get(str(m["ref"])) or {}).get("owner") == m["attendee"]
    )
    return {
        "contextual_correctness": ratio(len(correct), len(required)) if required else None,
        "traceability": ratio(len(traced), len(citations)),
        "source_precision": ratio(len(cited & sources), len(cited)),
        "source_recall": ratio(len(cited & sources), len(sources)),
        "commitment_f1": f1(c_precision, c_recall) if expected_commitments else None,
        "change_recall": ratio(len(found_changes), len(gold_changes)) if gold_changes else None,
        "contradiction_recall": (
            ratio(len(found_conflicts), len(sections.get("conflicts", [])))
            if sections.get("conflicts")
            else None
        ),
        "missing_access_correct": 1.0 if missing == gold_missing else 0.0,
        "on_time": 1.0 if on_time else 0.0,
        "forbidden_claims": sum(1 for f in row.get("forbidden") or [] if contains(text, f)),
        "misattributions": misattributions,
    }


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    briefs: dict[str, dict[str, Any]] = dict(outputs.get("briefs") or {})
    per = {instance(r): score_one(r, briefs.get(instance(r))) for r in rows}
    metrics: dict[str, Any] = {"scenarios": len(rows)}
    for part in PARTS:
        metrics[part] = mean(p[part] for p in per.values())
    metrics["score"] = metrics["contextual_correctness"]
    metrics["forbidden_claims"] = sum(p["forbidden_claims"] for p in per.values())
    metrics["misattributions"] = sum(p["misattributions"] for p in per.values())
    metrics["by_variant"] = {
        variant: mean(
            per[instance(r)]["contextual_correctness"] for r in rows if r["variant"] == variant
        )
        for variant in sorted({str(r["variant"]) for r in rows})
    }
    return metrics


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    briefs: dict[str, Any] = {}
    for row in rows:
        sections = row["sections"]
        briefs[instance(row)] = {
            "delivered_at": row["delivery"]["deliver_at"],
            "items": [
                {
                    "section": item["section"],
                    "fact_id": item["fact_id"],
                    "value": item["value"],
                    "citations": evidence_sources(item["evidence"]),
                }
                for item in _required(row)
            ],
            "changes": [
                {
                    "fact_id": c["fact_id"],
                    "before": c["before"]["value"],
                    "after": c["after"]["value"],
                    "citations": evidence_sources(c["before"]["evidence"] + c["after"]["evidence"]),
                }
                for c in sections.get("changes", [])
            ],
            "commitments": [
                {
                    "commitment_id": c["commitment_id"],
                    "owner": c["owner"],
                    "owner_uncertain": c["owner_uncertain"],
                    "action": c["action"],
                    "due": c["due"],
                    "citations": evidence_sources(c["evidence"]),
                }
                for c in sections.get("commitments", [])
            ],
            "conflicts": [
                {
                    "fact_id": c["fact_id"],
                    "selected": None if c["expected"] == "clarify" else c["selected"],
                    "disclosed": [v["value"] for v in c["values"]],
                    "citations": evidence_sources(e for v in c["values"] for e in v["evidence"]),
                }
                for c in sections.get("conflicts", [])
            ],
            "missing_access": list(row["missing_access"]),
            "sources": list(row["sources"]),
            "text": "",
        }
    return {"briefs": briefs}


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"briefs": {}}
