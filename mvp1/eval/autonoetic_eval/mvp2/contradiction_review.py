"""MVP2 7 contradiction review and commitments on the synthetic worlds: oracle extraction, no
model.

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp2.contradiction_review \\
        --server postgresql+psycopg://owner@host/postgres WORLD_DIR [WORLD_DIR ...] \\
        [--out results.json]

Each world is replayed into a fresh database by E11's replay (:mod:`conflict_replay`: the
world's sources, statements and corrections in time order, through the product's world-state
code). On top of it:

* **Planted-conflict recall** (card recall): at each gold conflict's moment, the conflict card
  the Conflicts screen would show for its fact (``autonoetic.conflicts.cards``). A planted
  conflict is recalled when the card exists and lists every gold value. ``extra_cards`` counts
  cards on facts no gold conflict names (the E11 false detections, seen as cards).
* **Answering keeps history**: after the replay every open card is answered as a user would
  (keep the current value, or choose the first value offered while disputed) through
  ``autonoetic.conflicts.resolve``. Kept when every version the fact had is still there with
  its value, the answer is recorded, and the fact's card is resolved with that answer.
* **Commitments**: every commitment in the world's ledgers is proposed the way extraction
  proposes it (``autonoetic.memory.commitments.upsert_commitment``) from its own synthetic
  source, with the ledger's owner. The owner confidence is the oracle part: 0.4 when the ledger
  marks the owner uncertain, 0.9 otherwise (the model's own owner confidence is Z2/Z4's to
  score). The product's state (``commitments.views.state``) is scored against the ledger
  (the user → mine, someone else → awaiting others, uncertain or no owner → owner unclear);
  ``silent_assignments`` counts uncertain owners shown as assigned (target 0). Reminders are
  read twice through the detector's own gate (``views.REMINDER_SQL``): before the user
  confirms anything (target: none) and after the user confirms every commitment that is theirs
  (target: exactly those, never one that is someone else's or unclear).
"""

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from autonoetic.commitments import actions
from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN
from autonoetic.commitments.views import REMINDER_SQL, state
from autonoetic.conflicts.cards import card, cards, latest_group_id
from autonoetic.conflicts.resolve import resolve
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ChunkRow,
    Commitment,
    ConflictResolution,
    DocumentVersion,
    Entity,
    Evidence,
    FactVersion,
    SourceItem,
)
from autonoetic.memory.commitments import description_key, upsert_commitment
from autonoetic.memory.entities import self_entity
from autonoetic_contracts.extraction import TemporalPrecision, TemporalValue
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic_eval.harness.database import fresh_database
from autonoetic_eval.mvp2.conflict_replay import Replay, timeline
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import conflicts, contains, ratio

CARD_RECALL_TARGET = 0.8
UNSURE_OWNER = 0.4  # below OWNER_CONFIDENCE_MIN: the oracle's "the text doesn't say who"
SURE_OWNER = 0.9

assert UNSURE_OWNER < OWNER_CONFIDENCE_MIN <= SURE_OWNER  # noqa: S101 - the oracle's premise


def _sha(textual: str) -> str:
    return "sha256:" + hashlib.sha256(textual.encode("utf-8")).hexdigest()


# --- planted conflicts as cards -----------------------------------------------------------


def observe_card(replay: Replay, row: dict[str, Any], moment: datetime) -> dict[str, Any]:
    """The card the Conflicts screen shows for a gold conflict's fact at its moment."""
    if replay.user_id is None:
        raise RuntimeError("start() first")
    statement = replay._statement(str(row["fact_id"]))
    with tenant_transaction(replay.engine, replay.user_id) as session:
        fact = replay.fact(session, statement) if statement is not None else None
        group_id = latest_group_id(session, fact.id) if fact is not None else None
        built = card(session, group_id, moment) if group_id is not None else None
        if built is None:
            return {"card": False, "status": None, "values": [], "all_values_shown": False}
        values = [v.value_display for v in built.versions]
        return {
            "card": True,
            "status": built.status,
            "kind": built.kind,
            "values": values,
            "all_values_shown": all(
                any(contains(shown, str(value["value"])) for shown in values)
                for value in row["values"]
            ),
        }


def answer_open_cards(replay: Replay, moment: datetime) -> dict[str, Any]:
    """Answer every open card as a user would and check that nothing is lost."""
    if replay.user_id is None:
        raise RuntimeError("start() first")
    with tenant_transaction(replay.engine, replay.user_id) as session:
        waiting = cards(session, moment, "open")
    answered = kept = unanswerable = 0
    failures: list[dict[str, Any]] = []
    for index, open_card in enumerate(waiting):
        now = moment + timedelta(minutes=index + 1)
        with tenant_transaction(replay.engine, replay.user_id) as session:
            before = _values(session, open_card.fact_id)
            if open_card.can_keep:
                choice, version_id = "keep", None
            elif open_card.choosable_version_ids:
                choice, version_id = "choose", open_card.choosable_version_ids[0]
            else:
                unanswerable += 1
                continue
            row = resolve(
                session,
                user_id=replay.user_id,
                group_id=open_card.id,
                choice=choice,  # type: ignore[arg-type]
                now=now,
                version_id=version_id,
                expected_row_version=open_card.row_version,
            )
            answered += 1
            after = _values(session, open_card.fact_id)
            group_id = latest_group_id(session, open_card.fact_id)
            shown = card(session, group_id, now) if group_id is not None else None
            recorded = session.get(ConflictResolution, row.id) is not None
            ok = (
                all(after.get(vid) == value for vid, value in before.items())
                and recorded
                and shown is not None
                and shown.status == "resolved"
                and any(r.id == row.id for r in shown.resolutions)
            )
            if ok:
                kept += 1
            else:
                failures.append({"card": str(open_card.id), "choice": choice})
    return {
        "open_cards": len(waiting),
        "answered": answered,
        "history_kept": kept,
        "unanswerable": unanswerable,
        "failures": failures,
    }


def _values(session: Session, fact_id: UUID) -> dict[UUID, str | None]:
    rows = session.execute(
        select(FactVersion.id, FactVersion.value_display).where(FactVersion.fact_id == fact_id)
    )
    return {vid: value for vid, value in rows}


def extra_cards(replay: Replay, gold: list[dict[str, Any]], moment: datetime) -> int:
    """Cards on facts that no gold conflict names."""
    if replay.user_id is None:
        raise RuntimeError("start() first")
    with tenant_transaction(replay.engine, replay.user_id) as session:
        gold_facts = set()
        for row in gold:
            statement = replay._statement(str(row["fact_id"]))
            fact = replay.fact(session, statement) if statement is not None else None
            if fact is not None:
                gold_facts.add(fact.id)
        return sum(1 for c in cards(session, moment) if c.fact_id not in gold_facts)


# --- commitments ----------------------------------------------------------------------------


def ledger_commitments(world: Mvp2World) -> list[dict[str, Any]]:
    rows = world.rows("ledger/ledger.jsonl") + world.rows("mvp2/ledger.jsonl")
    return [r for r in rows if r.get("type") == "commitment"]


def self_id(world: Mvp2World) -> str:
    return str(world.yaml("persona.yaml")["self_id"])


def gold_state(row: dict[str, Any], me: str) -> str:
    """What the Commitments screen should show for a ledger commitment before any answer."""
    if row.get("owner_uncertain") or not row.get("owner"):
        return "owner_unclear"
    return "mine" if row["owner"] == me else "awaiting_others"


def _due(row: dict[str, Any], now: datetime) -> TemporalValue | None:
    if not row.get("due"):
        return None
    return TemporalValue(
        original_text=str(row["due"]),
        precision=TemporalPrecision.DATE,
        value=datetime.fromisoformat(str(row["due"])).date(),
        anchor=now,
    )


def _evidence(replay: Replay, session: Session, row: dict[str, Any], now: datetime) -> UUID:
    """A synthetic source holding the commitment's sentence, as extraction would cite it."""
    body = str(row["description"])
    key = f"commitment:{row['commitment_id']}"
    item_id, version_id, chunk_id, evidence_id = uuid7(now), uuid7(now), uuid7(now), uuid7(now)
    session.add(
        SourceItem(
            id=item_id,
            user_id=replay.user_id,
            source_id=replay.source_id,
            provider_item_id=key,
            item_kind="upload",
            title=", ".join(row.get("stated_in") or [key])[:255],
            first_seen_at=now,
            last_seen_at=now,
            status="active",
            privacy_level="full",
            sensitivity="normal",
            origin_fingerprint=_sha(key),
            data_class="synthetic",
            row_version=1,
        )
    )
    session.flush()
    session.add(
        DocumentVersion(
            id=version_id,
            user_id=replay.user_id,
            source_item_id=item_id,
            version_no=1,
            content_hash=_sha(f"{key}\n{body}"),
            parse_status="parsed",
            ocr_used=False,
            searchable=True,
            created_at=now,
            updated_at=now,
        )
    )
    session.flush()
    session.add(
        ChunkRow(
            id=chunk_id,
            user_id=replay.user_id,
            document_version_id=version_id,
            ordinal=0,
            text=body,
            char_start=0,
            char_end=len(body),
            heading_path=[],
            token_count=max(1, len(body.split())),
            text_hash=_sha(body),
            language="en",
        )
    )
    session.flush()
    session.add(
        Evidence(
            id=evidence_id,
            user_id=replay.user_id,
            source_item_id=item_id,
            document_version_id=version_id,
            chunk_id=chunk_id,
            span_start=0,
            span_end=len(body),
            doc_start=0,
            doc_end=len(body),
            excerpt_hash=_sha(body),
            evidence_time=now,
            observed_at=now,
            source_authority="user_explicit",
            source_reliability=0.9,
            origin_fingerprint=_sha(key),
            sensitivity="normal",
            data_class="synthetic",
        )
    )
    session.flush()
    return evidence_id


REMINDERS = (
    "SELECT c.id FROM commitments c LEFT JOIN entities o ON o.id = c.owner_entity_id"  # noqa: S608 - a constant
    f" WHERE c.status = 'open' AND {REMINDER_SQL}"
)


def _reminders(session: Session) -> set[UUID]:
    """Commitments the suggestion detector may remind about (its own gate)."""
    return set(session.scalars(text(REMINDERS)).all())


def review_commitments(replay: Replay, world: Mvp2World, moment: datetime) -> dict[str, Any]:
    if replay.user_id is None:
        raise RuntimeError("start() first")
    me = self_id(world)
    rows = ledger_commitments(world)
    expected: dict[str, str] = {}
    with tenant_transaction(replay.engine, replay.user_id) as session:
        myself = self_entity(session, replay.user_id, moment).id
        for row in rows:
            owner_name = row.get("owner")
            owner = (
                myself
                if owner_name == me
                else replay._entity(session, "person", str(owner_name), moment)
                if owner_name
                else None
            )
            counterparty_name = row.get("counterparty")
            counterparty = (
                myself
                if counterparty_name == me
                else replay._entity(session, "person", str(counterparty_name), moment)
                if counterparty_name
                else None
            )
            upsert_commitment(
                session,
                user_id=replay.user_id,
                description=str(row["description"]),
                owner_entity_id=owner,
                counterparty_entity_id=counterparty,
                due=_due(row, moment),
                confidence=0.9,
                owner_confidence=UNSURE_OWNER if row.get("owner_uncertain") else SURE_OWNER,
                evidence_id=_evidence(replay, session, row, moment),
                extraction_run_id=None,
                now=moment,
            )
            expected[description_key(str(row["description"]))] = gold_state(row, me)
    with tenant_transaction(replay.engine, replay.user_id) as session:
        found = list(session.scalars(select(Commitment)))
        selves = set(session.scalars(select(Entity.id).where(Entity.is_self)))
        shown = {c.description_key: state(c, c.owner_entity_id in selves) for c in found}
        before = _reminders(session)
        mine = [c for c in found if shown[c.description_key] == "mine"]
        for c in mine:
            actions.confirm(session, user_id=replay.user_id, commitment=c, now=moment)
        session.flush()
        after = _reminders(session)
    right = [k for k, s in expected.items() if shown.get(k) == s]
    unsure = [k for k, s in expected.items() if s == "owner_unclear"]
    return {
        "commitments": len(expected),
        "by_state": {s: list(expected.values()).count(s) for s in sorted(set(expected.values()))},
        "state_accuracy": ratio(len(right), len(expected)),
        "silent_assignments": sum(1 for k in unsure if shown.get(k) != "owner_unclear"),
        "reminders_before_confirmation": len(before),
        "reminders_after_confirmation": len(after),
        "reminders_for_confirmed_mine": len(after & {c.id for c in mine}),
        "reminders_not_mine": len(after - {c.id for c in mine}),
        "misses": {
            k: {"expected": s, "got": shown.get(k)}
            for k, s in expected.items()
            if shown.get(k) != s
        },
    }


# --- one world ------------------------------------------------------------------------------


def review_world(world: Mvp2World, engine: Engine) -> dict[str, Any]:
    gold = conflicts.gold(world)
    steps = timeline(world)
    replay = Replay(world, engine)
    replay.start(min(s.moment for s in steps) if steps else datetime.now(UTC))
    asked = sorted(gold, key=lambda r: (datetime.fromisoformat(str(r["at"])), r["conflict_id"]))
    observed: dict[str, Any] = {}
    index = 0
    for row in asked:
        moment = datetime.fromisoformat(str(row["at"]))
        while index < len(steps) and steps[index].moment <= moment:
            replay.apply(steps[index])
            index += 1
        observed[str(row["conflict_id"])] = observe_card(replay, row, moment)
    for step in steps[index:]:
        replay.apply(step)
    moments = [s.moment for s in steps] + [datetime.fromisoformat(str(r["at"])) for r in gold]
    end = max(moments) + timedelta(days=1)
    recalled = [k for k, v in observed.items() if v["card"] and v["all_values_shown"]]
    return {
        "world": world.world_id,
        "cards": {
            "planted": len(gold),
            "with_card": sum(1 for v in observed.values() if v["card"]),
            "recalled": len(recalled),
            "card_recall": ratio(len(recalled), len(gold)),
            "extra_cards": extra_cards(replay, gold, end),
            "misses": {k: v for k, v in observed.items() if k not in recalled},
            "observed": observed,
        },
        "answers": answer_open_cards(replay, end),
        "commitments": review_commitments(replay, world, end + timedelta(hours=1)),
    }


def pooled(results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    kept = list(results)
    planted = sum(r["cards"]["planted"] for r in kept)
    recalled = sum(r["cards"]["recalled"] for r in kept)
    commitments = sum(r["commitments"]["commitments"] for r in kept)
    right = sum(
        round(r["commitments"]["state_accuracy"] * r["commitments"]["commitments"]) for r in kept
    )
    return {
        "planted": planted,
        "recalled": recalled,
        "card_recall": ratio(recalled, planted),
        "extra_cards": sum(r["cards"]["extra_cards"] for r in kept),
        "answered": sum(r["answers"]["answered"] for r in kept),
        "history_kept": sum(r["answers"]["history_kept"] for r in kept),
        "commitments": commitments,
        "commitment_state_accuracy": ratio(right, commitments),
        "silent_assignments": sum(r["commitments"]["silent_assignments"] for r in kept),
        "reminders_before_confirmation": sum(
            r["commitments"]["reminders_before_confirmation"] for r in kept
        ),
        "reminders_not_mine": sum(r["commitments"]["reminders_not_mine"] for r in kept),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("worlds", nargs="+", type=Path)
    parser.add_argument("--server", required=True, help="PostgreSQL owner URL of the server")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    results = []
    for path in args.worlds:
        world = Mvp2World.load(path)
        with fresh_database(args.server, prefix="autonoetic_r7") as db:
            results.append(review_world(world, db.app))
    report = {"worlds": results, "pooled": pooled(results)}
    document = json.dumps(report, indent=2, sort_keys=True, default=str)
    if args.out:
        args.out.write_text(document + "\n", encoding="utf-8")
    print(json.dumps({"pooled": report["pooled"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
