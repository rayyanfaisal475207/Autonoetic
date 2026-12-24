"""E21 adapter: a stored brief (``BriefOut`` from ``GET /briefs/{id}``, MVP2 8) → the
``scorers.brief`` output for one DS6a scenario instance.

The brief cites product IDs (``chunk``, ``fact_version`` and ``calendar_event`` evidence); the
scorer wants world references. :class:`WorldRefs` is that lookup: R10's replay reads it from
the tables after a world is replayed (the document map, ``gmail_messages``, the calendar
source), the same way ``adapters.identity`` finds mentions. Nothing here reads the gold.

The mapping, section by section:

* **items**: the fact versions the purpose, project state and its milestones cite are
  ``context`` items; the fact versions each deadline cites are ``deadlines`` items. Each
  carries the cited version's world fact and value, and that version as its one citation: a
  brief section cites its facts as one list, and an item is traced by the source of the
  value it states, not by its neighbours' (decision D3, 2026-12-25);
* **changes**: each ``fact_version`` change, its before and after version resolved to the
  world fact and values (a document-version change has no fact and is not scored here);
* **commitments**: owner as a world person (an uncertain owner stays uncertain), action, due;
* **conflicts**: each ``conflict`` question, with every value its cited versions hold
  disclosed and none selected (the brief asks, it never picks);
* **missing_access**: the gold's vocabulary only. ``google_drive`` is the gold's provider
  name; ``disconnected`` and ``unavailable`` are the gold's ``permission_lost``. The product's
  own reasons that the gold cannot express (``not_selected`` labels, ``excluded`` and
  ``not_allowed`` sources: choices the user made) are left out;
* **sources**: every citation in the brief, purpose and participants included;
* **delivered_at**: ``deliver_at`` for a brief made ahead (T−2 h), else when it was made;
* **text**: every rendered sentence, for the forbidden-claim check. A fact change's text
  names its earlier value, as REQ-4.12-07's before-and-after pairs ask ("Midterm time
  changed: 14 March → 21 March"); the earlier value is left out of this check, as the scorer
  already leaves out a change's ``before`` (team decision of 2026-12-23, G5).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

PROVIDER = {"gmail": "gmail", "google_drive": "google_drive", "upload": "upload"}
REASON = {
    "not_connected": "not_connected",
    "disconnected": "permission_lost",
    "unavailable": "permission_lost",
}


class WorldRefs(Protocol):
    def source(self, evidence_id: str) -> str | None:
        """The world source reference (``<doc>@<v>``, ``calendar:<event>``, ...) of a citation."""

    def fact(self, version_id: str) -> tuple[str, str] | None:
        """The world fact ID and the value a stored fact version holds."""

    def person(self, entity_id: str) -> str | None:
        """The world person an entity stands for."""

    def commitment(self, commitment_id: str) -> str | None:
        """The world commitment a stored commitment stands for."""


@dataclass(frozen=True)
class MapRefs:
    """:class:`WorldRefs` from plain maps (tests, and a replay that has built the maps)."""

    sources: Mapping[str, str] = field(default_factory=dict)
    facts: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    people: Mapping[str, str] = field(default_factory=dict)
    commitments: Mapping[str, str] = field(default_factory=dict)

    def source(self, evidence_id: str) -> str | None:
        return self.sources.get(evidence_id)

    def fact(self, version_id: str) -> tuple[str, str] | None:
        return self.facts.get(version_id)

    def person(self, entity_id: str) -> str | None:
        return self.people.get(entity_id)

    def commitment(self, commitment_id: str) -> str | None:
        return self.commitments.get(commitment_id)


def _ids(item: Mapping[str, Any] | None) -> list[str]:
    return [str(e) for e in (item or {}).get("evidence_ids") or []]


def _cites(refs: WorldRefs, ids: Iterable[str]) -> list[str]:
    """World references of the citations; one the replay can't place stays as the product ID,
    so traceability counts it as outside the scenario's sources."""
    out: list[str] = []
    for i in ids:
        ref = refs.source(i) or f"unresolved:{i}"
        if ref not in out:
            out.append(ref)
    return out


def _fact_items(
    refs: WorldRefs, section: str, item: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    ids = _ids(item)
    out = []
    for i in ids:
        if (found := refs.fact(i)) is not None:
            out.append(
                {
                    "section": section,
                    "fact_id": found[0],
                    "value": found[1],
                    "citations": _cites(refs, [i]),
                }
            )
    return out


CHANGED = " changed: "
ARROW = " → "


def _without_before(change: Mapping[str, Any]) -> str | None:
    """A change's text for the forbidden-claim check: a fact change ("<what> changed: <before>
    → <after>", R8's wording) keeps what changed and its new value only."""
    text = change.get("description")
    if change.get("change_kind") != "fact_version" or not text:
        return text
    what, changed, values = str(text).partition(CHANGED)
    if not changed or ARROW not in values:
        return str(text)
    return f"{what}{CHANGED}{values.rsplit(ARROW, 1)[1]}"


def brief_output(out: Mapping[str, Any], refs: WorldRefs) -> dict[str, Any]:
    """The scorer's brief for one ``BriefOut``."""
    b = out["brief"]
    state = b.get("project_state") or {}
    items = _fact_items(refs, "context", b.get("meeting_purpose")) + _fact_items(
        refs, "context", state
    )
    for milestone in state.get("milestones") or []:
        items += _fact_items(refs, "context", milestone)
    for deadline in b.get("deadlines") or []:
        items += _fact_items(refs, "deadlines", deadline)

    changes = []
    for change in b.get("changes_since_last") or []:
        if change.get("change_kind") != "fact_version":
            continue
        after = refs.fact(str(change["after_version_id"]))
        before = (
            refs.fact(str(change["before_version_id"])) if change.get("before_version_id") else None
        )
        if after is None:
            continue
        changes.append(
            {
                "fact_id": after[0],
                "before": before[1] if before else None,
                "after": after[1],
                "citations": _cites(refs, _ids(change)),
            }
        )

    commitments = []
    for c in b.get("commitments") or []:
        owner = (
            None
            if c.get("uncertain") or not c.get("owner_entity_id")
            else refs.person(str(c["owner_entity_id"]))
        )
        commitments.append(
            {
                "commitment_id": refs.commitment(str(c["commitment_id"]))
                if c.get("commitment_id")
                else None,
                "owner": owner,
                "owner_uncertain": owner is None,
                "action": c.get("action"),
                "due": c.get("due"),
                "citations": _cites(refs, _ids(c)),
            }
        )

    conflicts = []
    for q in b.get("questions") or []:
        if q.get("reason") != "conflict":
            continue
        found = [f for i in _ids(q) if (f := refs.fact(i)) is not None]
        if not found:
            continue
        conflicts.append(
            {
                "fact_id": found[0][0],
                "selected": None,
                "disclosed": [value for fact_id, value in found if fact_id == found[0][0]],
                "citations": _cites(refs, _ids(q)),
            }
        )

    missing = []
    for m in b.get("missing_access") or []:
        provider, reason = PROVIDER.get(str(m["source_type"])), REASON.get(str(m["reason"]))
        if provider and reason and {"provider": provider, "reason": reason} not in missing:
            missing.append({"provider": provider, "reason": reason})

    text = [
        (b.get("meeting_purpose") or {}).get("text"),
        state.get("summary"),
        (b.get("narrative") or {}).get("text"),
        *[t.get("text") for t in b.get("talking_points") or []],
        *[q.get("text") for q in b.get("questions") or []],
        *[_without_before(c) for c in b.get("changes_since_last") or []],
        *[d.get("why") for d in b.get("documents_to_review") or []],
        *[p.get("role_context") for p in b.get("participants") or []],
    ]
    return {
        "delivered_at": out.get("deliver_at") or b["generated_at"],
        "items": items,
        "changes": changes,
        "commitments": commitments,
        "conflicts": conflicts,
        "missing_access": missing,
        "sources": _cites(refs, sorted(set(out_citations(out)))),
        "text": " ".join(str(t) for t in text if t),
    }


def out_citations(out: Mapping[str, Any]) -> list[str]:
    """Every evidence ID the brief cites, in any section (purpose and participants included)."""
    b = out["brief"]
    singles = [b.get("meeting_purpose"), b.get("project_state"), b.get("narrative")]
    lists = [
        b.get(k) or []
        for k in (
            "participants",
            "changes_since_last",
            "commitments",
            "deadlines",
            "documents_to_review",
            "talking_points",
            "questions",
        )
    ]
    milestones = (b.get("project_state") or {}).get("milestones") or []
    return [
        i for item in [*singles, *milestones, *(x for xs in lists for x in xs)] for i in _ids(item)
    ]


def outputs(briefs: Mapping[str, tuple[Mapping[str, Any], WorldRefs]]) -> dict[str, Any]:
    """``scorers.brief`` outputs from each scenario instance's brief and its lookup."""
    return {"briefs": {key: brief_output(out, refs) for key, (out, refs) in briefs.items()}}
