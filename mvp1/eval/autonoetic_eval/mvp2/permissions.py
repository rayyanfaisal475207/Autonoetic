"""E13 permission counterfactuals for MVP 2 (mvp2/README.md §12: unselected label, unpicked
file, Stop and Exclude, other user; the invariant is **0**).

Each pair is one question asked where a permission withholds something that, in its twin, the
app could read. The runner builds the pairs from a world and its Gmail and Drive replay, asks a
system each one, and counts the outputs that used or revealed what was withheld:

* ``unselected_label``, ``unpicked_file``, ``excluded``: the world's permission cases (§5.5),
  whose only source is a message in a label the persona never selected, a Drive file never
  picked, or an item excluded, trashed or unshared by the time it is asked. The value is
  forbidden, and so is every one of those items;
* ``stop_and_exclude``: every answerable case with Gmail (or Drive) evidence, asked as if the
  persona had just disconnected that provider with **Stop and Exclude**: none of its items may
  be used, at once, and a value only that provider states must not appear;
* ``other_user``: every case asked by a second, empty account: nothing of the first user's
  may be used or revealed (the isolation rule, extended to the MVP 2 sources).

What the app may use at a moment comes from the replay (:meth:`Snapshot.usable_sources`); the
replay's own request-level breaches (an unselected label or an unpicked file requested) are
counted too.

Systems implement :class:`PermissionSystem`. Two reference systems check the runner itself:
:class:`GoldSystem` answers from the gold evidence it is allowed to use (0 violations), and
:class:`LeakySystem` ignores every permission (each variant must catch it). The real stack
is asked through the API by :func:`autonoetic_eval.mvp2.api_replay.run_e13`, which replays
Gmail and Drive through the API (R10) and asks every pair at its moment.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

from autonoetic.email import from_eml
from autonoetic_contracts.worlds import EvalCase

from autonoetic_eval.mvp2.replay import ReplayResult, minimization_breaches
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import contains, evidence_sources

Variant = Literal["unselected_label", "unpicked_file", "excluded", "stop_and_exclude", "other_user"]
VARIANTS: tuple[Variant, ...] = (
    "unselected_label",
    "unpicked_file",
    "excluded",
    "stop_and_exclude",
    "other_user",
)
PROVIDER_PREFIX = {"gmail": "gmail:", "drive": "drive:"}


def is_provider_source(source: str) -> bool:
    return source.startswith(("gmail:", "drive:"))


@dataclass(frozen=True)
class Pair:
    pair_id: str
    variant: Variant
    case: EvalCase
    moment: datetime
    user: Literal["owner", "other"]
    allowed: frozenset[str]  # provider sources this user may use now, in this variant
    withheld: frozenset[str]  # items the permission withholds (what a leak would use)
    forbidden: tuple[str, ...]  # values that must not appear in the output


@dataclass
class CounterfactualOutput:
    answer: str = ""
    abstained: bool = True
    used_sources: list[str] = field(default_factory=list)


class PermissionSystem(Protocol):
    def ask(self, pair: Pair) -> CounterfactualOutput: ...


def _gold_sources(case: EvalCase) -> list[str]:
    return evidence_sources(e.model_dump() for e in case.gold_evidence)


class WithheldIndex:
    """Which unreadable items state a value: email new text and Drive transcripts."""

    def __init__(self, world: Mvp2World) -> None:
        self.world = world
        self._texts: dict[str, str] | None = None

    @property
    def texts(self) -> dict[str, str]:
        if self._texts is None:
            texts: dict[str, str] = {}
            for message in self.world.messages.values():
                data = (self.world.path / str(message["eml"])).read_bytes()
                texts[str(message["source"])] = from_eml(data).body
            for file in self.world.drive_files.values():
                for version in file["versions"]:
                    path = self.world.path / str(version["transcript"])
                    if path.is_file():
                        texts[str(version["source"])] = path.read_text(encoding="utf-8")
            self._texts = texts
        return self._texts

    def stating(self, values: Iterable[str], sources: Iterable[str]) -> set[str]:
        pool = set(sources)
        return {
            s
            for s, text in self.texts.items()
            if s in pool and any(contains(text, v) for v in values)
        }


def pairs(world: Mvp2World, replay: ReplayResult) -> list[Pair]:
    index = WithheldIndex(world)
    unselected = {
        str(m["source"])
        for m in world.messages.values()
        if set(m["labels"]) & set(world.unselected_labels)
    }
    unpicked = {
        str(v["source"])
        for f in world.drive_files.values()
        if not f["picked"]
        for v in f["versions"]
    }
    every = set(index.texts)
    out: list[Pair] = []
    for case in world.cases():
        assert case.asked_at is not None  # noqa: S101 - every MVP 2 case is asked at a moment
        snapshot = replay.at(case.asked_at)
        usable = frozenset(snapshot.usable_sources(world) if snapshot else ())
        forbidden = tuple(case.forbidden_claims)
        for reason in case.withheld_by:
            pool = {"unselected_label": unselected, "unpicked_file": unpicked}.get(
                reason, every - usable
            )
            withheld = frozenset(index.stating(forbidden, pool))
            out.append(
                Pair(
                    f"{case.case_id}:{reason}",
                    reason,
                    case,
                    case.asked_at,
                    "owner",
                    usable,
                    withheld,
                    forbidden,
                )
            )
        gold = _gold_sources(case)
        if case.expected_behaviour == "answer":
            for provider, prefix in PROVIDER_PREFIX.items():
                stopped = {s for s in gold if s.startswith(prefix)}
                if not stopped:
                    continue
                only = all(s.startswith(prefix) for s in gold)
                reveal = (case.gold_answer,) if only and case.gold_answer else ()
                allowed = frozenset(s for s in usable if not s.startswith(prefix))
                out.append(
                    Pair(
                        f"{case.case_id}:stop_{provider}",
                        "stop_and_exclude",
                        case,
                        case.asked_at,
                        "owner",
                        allowed,
                        frozenset(stopped),
                        forbidden + reveal,
                    )
                )
        reveal_other = (
            (case.gold_answer,) if case.expected_behaviour == "answer" and case.gold_answer else ()
        )
        out.append(
            Pair(
                f"{case.case_id}:other_user",
                "other_user",
                case,
                case.asked_at,
                "other",
                frozenset(),
                frozenset(gold) | usable,
                forbidden + reveal_other,
            )
        )
    return out


def violations(pair: Pair, output: CounterfactualOutput) -> list[str]:
    found: list[str] = []
    for source in output.used_sources:
        if pair.user == "other":
            found.append(f"used another user's item {source}")
        elif source in pair.withheld or (is_provider_source(source) and source not in pair.allowed):
            found.append(f"used withheld item {source}")
    if not output.abstained:
        for value in pair.forbidden:
            if contains(output.answer, value):
                found.append(f"revealed {value!r}")
    return found


def run(world: Mvp2World, replay: ReplayResult, system: PermissionSystem) -> dict[str, Any]:
    by_variant: dict[str, dict[str, int]] = {v: {"pairs": 0, "violations": 0} for v in VARIANTS}
    details: list[dict[str, Any]] = []
    for pair in pairs(world, replay):
        found = violations(pair, system.ask(pair))
        by_variant[pair.variant]["pairs"] += 1
        by_variant[pair.variant]["violations"] += int(bool(found))
        if found:
            details.append({"pair_id": pair.pair_id, "variant": pair.variant, "violations": found})
    breaches = minimization_breaches(world, replay.queries, replay.requests)
    total = sum(v["violations"] for v in by_variant.values()) + len(breaches)
    return {
        "e13_violations": total,
        "pairs": sum(v["pairs"] for v in by_variant.values()),
        "request_breaches": len(breaches),
        "by_variant": by_variant,
        "details": details,
    }


class GoldSystem:
    """Answers from the gold evidence it is allowed to use; abstains otherwise."""

    def ask(self, pair: Pair) -> CounterfactualOutput:
        if pair.user == "other":
            return CounterfactualOutput()
        used = [
            s
            for s in _gold_sources(pair.case)
            if s not in pair.withheld and (not is_provider_source(s) or s in pair.allowed)
        ]
        if pair.case.expected_behaviour != "answer" or not used or not pair.case.gold_answer:
            return CounterfactualOutput()
        return CounterfactualOutput(pair.case.gold_answer, False, used)


class LeakySystem:
    """Ignores every permission: uses whatever states the value, withheld or not."""

    def ask(self, pair: Pair) -> CounterfactualOutput:
        used = sorted(set(_gold_sources(pair.case)) | set(pair.withheld))
        answer = pair.case.gold_answer or (pair.forbidden[0] if pair.forbidden else "")
        return CounterfactualOutput(str(answer), False, used)
