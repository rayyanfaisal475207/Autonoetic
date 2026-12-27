"""The product's suggestion generator and ranker (M3-11) on gold upstream records.

The generator and ranker are pure (``autonoetic.suggestions.generator``, ``.ranker``), so the
replay runs them with no database and no model. Their upstream is the gold's, like the timing
stage's (:mod:`autonoetic_eval.mvp3.product_timing`): a case gets a suggestion where the gold
upstream makes one (condition D's reference record has one), and the product writes it. What
E19 then measures is the generator stage alone: given the right need and its evidence, is the
top candidate the right type and action, does it state the right values and only allowed ones?

The **evidence package** is built the way the product's ``suggestions.package`` builds it, from
what the case's need rests on: the gold evidence (one evidence ID per source, so the adapter's
``sources`` are the world's names) and the world's own records for titles (calendar events with
their later changes, goals and milestones, planned sessions, commitments). Times are formatted
with the product's ``when_text`` in the user's time zone; a stated value is the quote itself.
The meeting need's brief is the product's own (MVP 2), so the package has it.

Timing stays on the gold band (the timing stage is measured separately), so only E19 changes.
"""

import json
import uuid
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from functools import cached_property
from zoneinfo import ZoneInfo

from autonoetic.suggestions.detector import when_text
from autonoetic.suggestions.generator import (
    EvidencePackage,
    GeneratorConfig,
    Slot,
    default_config,
    generate,
)
from autonoetic.suggestions.ranker import NeedScore, candidate_set, rank
from autonoetic_contracts.proactive import NeedType

from autonoetic_eval.mvp3 import adapters
from autonoetic_eval.mvp3.product_timing import ProductTimingSystem
from autonoetic_eval.mvp3.records import Row
from autonoetic_eval.mvp3.replay import ReplayContext
from autonoetic_eval.mvp3.world import Mvp3World, at, jsonl

_NAMESPACE = uuid.UUID("0b8f7a52-3c1e-5e0b-9a6d-2f4c8e1d7b33")
CONFIG_VERSION = "eval-product-suggestions"


def evidence_id(source: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, source)


class ProductSuggestionSystem(ProductTimingSystem):
    """Condition D's records with the suggestion stage replaced by the product's generator and
    ranker, and the timing stage by the product's Timing Engine (both on gold upstream)."""

    def __init__(self, world: Mvp3World, generator: GeneratorConfig | None = None) -> None:
        super().__init__(world)
        self.generator = generator or default_config()
        self.name = "product:suggestions-v1+timing-v1"

    # --- the world's titles ---------------------------------------------------------------

    @cached_property
    def event_titles(self) -> dict[str, str]:
        """Each event's summary; an instance a later change renamed keeps its own."""
        out: dict[str, str] = {}
        for path in sorted((self.world.path / "calendar" / "events").glob("*.json")):
            for event in json.loads(path.read_text(encoding="utf-8")):
                if event.get("summary"):
                    out[str(event["id"])] = str(event["summary"])
        for change in jsonl(self.world.path / "calendar" / "changes.jsonl"):
            body = change.get("event") or {}
            if body.get("summary"):
                out[str(body["id"])] = str(body["summary"])
        return out

    @cached_property
    def goal_records(self) -> dict[tuple[str, str], Row]:
        """The latest version of each goal and milestone, by (record, id)."""
        out: dict[tuple[str, str], Row] = {}
        for r in self.world.goals:
            out[(str(r["record"]), str(r["id"]))] = r
        return out

    @cached_property
    def sessions(self) -> dict[str, Row]:
        return {
            str(r["id"]): r for r in self.world.app_records if r.get("record") == "planned_session"
        }

    @cached_property
    def commitments(self) -> dict[str, Row]:
        path = self.world.path / "mvp2" / "ledger.jsonl"
        if not path.is_file():
            return {}
        return {str(r["commitment_id"]): r for r in jsonl(path) if r.get("type") == "commitment"}

    def title(self, key: str, name: str) -> str | None:
        if key == "event":
            return self.event_titles.get(name) or self.event_titles.get(name.split("_", 1)[0])
        if key in ("goal", "other_goal"):
            found = self.goal_records.get(("goal", name))
            return str(found["title"]) if found else None
        if key == "milestone":
            found = self.goal_records.get(("milestone", name))
            return str(found["title"]) if found else None
        if key == "session":
            found = self.sessions.get(name)
            if found is None:
                return None
            goal = self.goal_records.get(("goal", str(found.get("goal"))))
            return f"your study session for {goal['title']}" if goal else "your study session"
        if key == "commitment":
            found = self.commitments.get(name)
            return str(found["description"]).rstrip(".") if found else None
        if key == "fact":
            return name.replace("-", " ")
        return None

    # --- the package ------------------------------------------------------------------------

    def _when(self, value: str, now: datetime) -> str:
        """A time as the product states it; a date-only due (or its end of day, local
        midnight) as the day, without a clock time."""
        if "T" in value:
            local = at(value).astimezone(self.world.zone)
            if local.time() != time(0):
                return when_text(local, now, self.world.timezone)
            value = (local.date() - timedelta(days=1)).isoformat()
        day = date.fromisoformat(value[:10])
        moment = datetime.combine(day, time(12), ZoneInfo(self.world.timezone))
        return when_text(moment, now, self.world.timezone, has_time=False)

    def package(self, row: Row, now: datetime) -> tuple[EvidencePackage, dict[uuid.UUID, str]]:
        evidence = list(row.get("evidence") or [])
        ids = {evidence_id(str(e["source"])): str(e["source"]) for e in evidence}
        every = tuple(ids)
        slots: dict[str, Slot] = {}

        def put(name: str, text: str | None, sources: Iterable[str] = ()) -> None:
            refs = tuple(dict.fromkeys(evidence_id(s) for s in sources)) or every
            if text and refs and name not in slots:
                slots[name] = Slot(text, refs)

        need_type = str(row["need"]["type"])
        subject: Row = row.get("subject") or {}
        keys = [k for k in ("event", "commitment", "milestone", "goal", "fact") if k in subject]
        if keys:
            put("subject", self.title(keys[0], str(subject[keys[0]])))
        if need_type == "schedule_conflict":
            second = "session" if "session" in subject else "other_goal"
            if second in subject:
                put("other", self.title(second, str(subject[second])))

        dates = [e for e in evidence if e.get("field") in ("start.dateTime", "start", "due",
                                                             "target_date")]  # fmt: skip
        titles = [e for e in evidence if e.get("field") == "summary"]
        for e in titles:
            put("subject", str(e["quote"]), [str(e["source"])])
        for e in dates:
            put("when", self._when(str(e["quote"]), now), [str(e["source"])])
        valid_until = row["need"].get("valid_until")
        if valid_until:
            put("when", self._when(str(valid_until), now))
            put("until", self._when(str(valid_until), now))
        put("until", slots["when"].text if "when" in slots else None)

        quotes = [e for e in evidence if e.get("kind") in ("document", "email")]
        if need_type == "contradiction_detected":
            values = " and ".join(str(e["quote"]) for e in quotes)
            put("values", values, [str(e["source"]) for e in quotes])
        elif quotes:
            put("value", str(quotes[-1]["quote"]), [str(quotes[-1]["source"])])
        if "value" not in slots and "when" in slots:
            put("value", slots["when"].text, [])
        if need_type == "commitment_due" and "commitment" in subject:
            found = self.commitments.get(str(subject["commitment"]))
            if found is not None:
                put("when", self._when(str(found["due"]), now))
                put("until", self._when(str(found["due"]), now))
                if found.get("owner") and not found.get("owner_uncertain"):
                    put("owner", "You", [str(s) for s in found.get("stated_in") or []] or [])
        if need_type == "meeting_prep_due":
            put("brief", "The brief")
        return EvidencePackage(need_type=need_type, slots=slots), ids

    def suggestion(self, row: Row, now: datetime) -> Row | None:
        package, sources = self.package(row, now)
        drafts = generate(package, self.generator)
        if not drafts:
            return None
        components = self.generator.components.get(NeedType(package.need_type))
        base = {
            "evidence": 1.0,
            "context": 1.0,
            "relevance": components.relevance if components else 0.5,
            "usefulness": components.usefulness if components else 0.5,
            "actionability": components.actionability if components else 0.5,
            "urgency": 0.5,
            "impact": components.impact if components else 0.5,
        }
        ranked = rank(
            drafts,
            package,
            NeedScore(components=base, need_confidence=1.0),
            duplicate=0.0,
            config=self.generator,
        )
        case = str(row["case_id"])
        cset = candidate_set(
            ranked,
            need_id=uuid.uuid5(_NAMESPACE, f"need:{case}"),
            candidate_ids=[uuid.uuid5(_NAMESPACE, f"{case}:{r.rank}") for r in ranked],
            created_at=now,
            config_version=CONFIG_VERSION,
        )
        record = adapters.suggestion_record(cset, adapters.MapRefs(sources=sources))
        record["as_question"] = ranked[0].draft.as_question
        return record

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        record = super().case(row, now, context)
        if record.get("suggestion"):
            record["suggestion"] = self.suggestion(row, now)
        record["suggestion_upstream"] = "gold"
        return record


__all__: list[str] = ["ProductSuggestionSystem", "evidence_id"]
