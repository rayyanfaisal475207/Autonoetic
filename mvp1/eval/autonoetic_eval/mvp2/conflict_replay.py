"""E11 conflicts with the real conflict hierarchy: oracle extraction, no model (MVP2 2).

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp2.conflict_replay \\
        --server postgresql+psycopg://owner@host/postgres WORLD_DIR [WORLD_DIR ...] \\
        [--out results.json]

Each world is replayed into a fresh database through the product's own world-state code
(``autonoetic.world_state``), in time order:

* **sources**: every document version (upload, replace, delete), calendar event (from the
  calendar connection), Gmail message (when it arrives in a selected label; excluded when its
  last selected label is removed, deleted at the provider) and picked Drive version (trash,
  unshare and restore) becomes a source item with one document version and chunk, as the
  connectors and the parser would leave it;
* **oracle extraction**: each statement the world's ledgers place in that source becomes a
  claim with an evidence row, exactly as extraction would make it if it read the statement
  right. The extraction's document classification is the oracle part: the ledger's authority
  is turned back into the document kind extraction would report (``authoritative_issuer`` →
  ``official``, ``system_of_record`` → ``record``, ``direct_participant`` → ``participant``,
  ``user_explicit`` → ``personal``, ``informal_third_party`` → ``hearsay``), and the
  product's authority map (``config/authority/map-v1.yaml``) decides the authority from that;
  each email evidence row carries the message's origin fingerprint from the world (a
  forwarded copy shares its original's), every other source is its own origin;
* **corrections**: a ``correct`` step is the user's correction on the fact
  (``apply_correction``), as the correction route makes it.

At each gold conflict's moment the replay reads what the product holds for that fact: whether
it recorded the disagreement (a conflict group), the current value (none while disputed), the
reason of the decision (the latest decided group's resolution) and every value still live.
:func:`autonoetic_eval.scorers.conflicts.score` scores it against the gold, next to the "newest
wins" baseline. Calendar events are claims here although the product's calendar sync does not
extract facts from events yet (an open item of MVP2 2); :func:`summary` also reports the score
without the calendar conflicts.
"""

import argparse
import hashlib
import json
import secrets
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from autonoetic.auth.service import Registration, register
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ChunkRow,
    ConflictGroup,
    DocumentVersion,
    Entity,
    Evidence,
    Fact,
    FactVersion,
    Source,
    SourceItem,
)
from autonoetic.world_state import (
    ClaimInput,
    apply_claim,
    apply_correction,
    reselect_for_item,
    supersede_missing,
)
from autonoetic.world_state.authority import authority_map, resolve_authority
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.extraction import Predicate
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic_eval.harness.database import fresh_database
from autonoetic_eval.mvp2.world import Mvp2World, at
from autonoetic_eval.scorers import conflicts

# The extraction's document classification, recovered from the ledger's authority (oracle).
DOCUMENT_KIND = {
    "authoritative_issuer": "official",
    "system_of_record": "record",
    "direct_participant": "participant",
    "user_explicit": "personal",
    "informal_third_party": "hearsay",
}
SOURCE_TYPE = {"gmail": "gmail", "drive": "google_drive", "calendar": "google_calendar"}
ENTITY_PREDICATES = {"supervised_by", "member_of", "works_on"}
PASSWORD = "conflict-replay-Passphrase-2026!"  # noqa: S105 - a synthetic user's password
TIMEZONE = "Asia/Karachi"


@dataclass
class Statement:
    fact_id: str
    subject: str
    predicate: str
    qualifier: str | None
    authority: str
    display: str
    value: Any
    stated_in: list[str]


@dataclass(order=True)
class Step:
    moment: datetime
    order: int
    kind: str = field(compare=False)  # source | gone | back | correct
    key: str = field(compare=False)  # item key (source ref without @version) or fact id
    version: int = field(compare=False, default=1)
    source: str = field(compare=False, default="")
    status: str = field(compare=False, default="")
    value: str = field(compare=False, default="")


def item_key(source: str) -> tuple[str, int]:
    """``cs401-syllabus@2`` → (``cs401-syllabus``, 2); Gmail and calendar refs are version 1."""
    if source.startswith(("gmail:", "calendar:")):
        return source, 1
    key, _, number = source.rpartition("@")
    return key, int(number)


def statements(world: Mvp2World) -> list[Statement]:
    facts: dict[str, dict[str, Any]] = {}
    for row in world.rows("ledger/ledger.jsonl") + world.rows("mvp2/ledger.jsonl"):
        if row.get("type") == "fact":
            facts[row["fact_id"]] = {**row, "statements": list(row["statements"])}
    for row in world.rows("mvp2/ledger.jsonl"):
        if row.get("type") == "statement" and row["fact_id"] in facts:
            facts[row["fact_id"]]["statements"].append(row)
    out = []
    for fact in facts.values():
        for s in fact["statements"]:
            out.append(
                Statement(
                    fact["fact_id"],
                    fact["subject"],
                    fact["predicate"],
                    fact.get("qualifier"),
                    s["authority"],
                    s["display"],
                    s["value"],
                    list(s["stated_in"]),
                )
            )
    return out


def timeline(world: Mvp2World) -> list[Step]:
    """Every change to what the app can read, in time order (ties keep the world's order)."""
    steps: list[Step] = []
    learned = world.learned_at

    def add(moment: datetime, kind: str, key: str, **kw: Any) -> None:
        steps.append(Step(moment, len(steps), kind, key, **kw))

    for step in world.timeline:
        moment = at(step["at"])
        if step["kind"] in ("upload", "replace"):
            add(
                moment,
                "source",
                step["doc_id"],
                version=int(step["version"]),
                source=f"{step['doc_id']}@{step['version']}",
            )
        elif step["kind"] == "delete":
            add(moment, "gone", step["doc_id"], status="deleted")
        elif step["kind"] == "correct":
            add(moment, "correct", step["fact_id"], value=str(step["corrected_value"]))
    for source, moment in learned.items():
        if source.startswith(("calendar:", "gmail:", "drive:")):
            key, version = item_key(source)
            add(moment, "source", key, version=version, source=source)
    selected = set(world.selected_labels)
    labels = {mid: set(m["labels"]) for mid, m in world.messages.items()}
    for row in world.gmail_history:
        change, source = row["gmail"], str(row.get("source") or "")
        if not source or change["op"] not in ("label_remove", "label_add", "delete"):
            continue
        mid = str(change["message_id"])
        before = bool(labels.get(mid, set()) & selected)
        if change["op"] == "delete":
            add(at(row["at"]), "gone", source, status="deleted_at_provider")
            continue
        if change["op"] == "label_remove":
            labels[mid] = labels.get(mid, set()) - set(change["label_ids"])
        else:
            labels[mid] = labels.get(mid, set()) | set(change["label_ids"])
        after = bool(labels[mid] & selected)
        if before and not after:
            add(at(row["at"]), "gone", source, status="excluded")
        elif after and not before and source in learned and learned[source] < at(row["at"]):
            add(at(row["at"]), "back", source)
    by_id = {fid: f for fid, f in world.drive_files.items()}
    for row in world.drive_changes:
        change = row["drive"]
        file = by_id.get(str(change.get("file_id")))
        if file is None or not file["picked"] or change["op"] == "edit":
            continue
        key = f"drive:{file.get('key') or row.get('file')}"
        if change["op"] in ("trash", "delete"):
            add(at(row["at"]), "gone", key, status="deleted_at_provider")
        elif change["op"] == "unshare":
            add(at(row["at"]), "gone", key, status="excluded")
        elif change["op"] in ("restore", "reshare"):
            add(at(row["at"]), "back", key)
    return sorted(steps)


def _origins(world: Mvp2World) -> dict[tuple[str, str], str]:
    """(source, fact id) → the email evidence's origin fingerprint; (source, "") as fallback."""
    out: dict[tuple[str, str], str] = {}
    for row in world.rows("mvp2/evidence.jsonl"):
        if row.get("origin_fingerprint") and row.get("source"):
            out.setdefault((row["source"], ""), row["origin_fingerprint"])
            if row.get("kind") == "fact":
                out[(row["source"], str(row.get("ref")))] = row["origin_fingerprint"]
    return out


def _value(statement: Statement) -> dict[str, Any]:
    raw = statement.value
    if isinstance(raw, str):
        try:
            moment = datetime.fromisoformat(raw)
        except ValueError:
            moment = None
        if moment is not None:
            precision = "date" if len(raw) == 10 else "datetime"
            return {"type": "temporal", "precision": precision, "value": raw}
    return {"type": "text", "text": statement.display}


def _sha(textual: str) -> str:
    return "sha256:" + hashlib.sha256(textual.encode("utf-8")).hexdigest()


class Replay:
    """One world replayed into one database as one synthetic user."""

    def __init__(self, world: Mvp2World, engine: Engine) -> None:
        self.world, self.engine = world, engine
        self.amap = authority_map()
        self.by_source: dict[str, list[Statement]] = defaultdict(list)
        for s in statements(world):
            for source in s.stated_in:
                self.by_source[source].append(s)
        self.origins = _origins(world)
        self.items: dict[str, UUID] = {}
        self.entities: dict[tuple[str, str], UUID] = {}
        self.user_id: UUID | None = None
        self.source_id: UUID | None = None
        self.email = f"e11-{secrets.token_hex(4)}@example.edu"  # signs in through the API (R10)

    # --- setup ------------------------------------------------------------------------------

    def start(self, now: datetime) -> None:
        self.user_id = register(
            self.engine,
            Registration(
                email=self.email,
                password=PASSWORD,
                display_name="Conflict replay",
                timezone=TIMEZONE,
                product_consent_version="1.0",
                product_consent_text="Autonoetic product terms v1.0 (synthetic evaluation user)",
                data_class=DataClass.SYNTHETIC,
            ),
            now=now,
            allow_real_data=True,
        )
        self.source_id = uuid7(now)
        with tenant_transaction(self.engine, self.user_id) as session:
            session.add(
                Source(
                    id=self.source_id,
                    user_id=self.user_id,
                    source_type="upload",
                    provider_container_id="e11-replay",
                    display_name="E11 replay",
                    connection_status="connected",
                    retained_data_policy="usable",
                    retrieval_blocked_reason="none",
                    default_authority="user_explicit",
                    default_reliability=0.9,
                    default_sensitivity="normal",
                    created_at=now,
                    row_version=1,
                )
            )

    def _entity(self, session: Session, kind: str, name: str, now: datetime) -> UUID:
        key = (kind, name)
        if key not in self.entities:
            entity_id = uuid7(now)
            session.add(
                Entity(
                    id=entity_id,
                    user_id=self.user_id,
                    entity_type=kind,
                    display_name=name[:255],
                    name_key=" ".join(name.casefold().split())[:255],
                    email_key=None,
                    is_self=False,
                    status="active",
                    created_at=now,
                    row_version=1,
                )
            )
            session.flush()
            self.entities[key] = entity_id
        return self.entities[key]

    def _value_entity(self, session: Session, statement: Statement, now: datetime) -> UUID:
        """The entity a relation statement names: a person by the words that state it (E11
        compares values, not names). The world-model replay names it by its world ID."""
        return self._entity(session, "person", statement.display, now)

    # --- steps ------------------------------------------------------------------------------

    def apply(self, step: Step) -> None:
        if self.user_id is None:
            raise RuntimeError("start() first")
        with tenant_transaction(self.engine, self.user_id) as session:
            if step.kind == "source":
                self._source(session, step)
            elif step.kind in ("gone", "back"):
                item_id = self.items.get(step.key)
                if item_id is None:
                    return
                item = session.get(SourceItem, item_id)
                if item is None:
                    return
                item.status = "active" if step.kind == "back" else step.status
                item.row_version += 1
                session.flush()
                reason = {"back": "SOURCE_RESTORED", "excluded": "SOURCE_EXCLUDED"}.get(
                    step.kind if step.kind == "back" else step.status, "DELETED_AT_PROVIDER"
                )
                reselect_for_item(session, item_id=item_id, now=step.moment, reason=reason)
            elif step.kind == "correct":
                self._correct(session, step)

    def _source(self, session: Session, step: Step) -> None:
        now = step.moment
        found = self.by_source.get(step.source, [])
        provider = step.key.partition(":")[0] if ":" in step.key else "upload"
        item_id = self.items.get(step.key)
        if item_id is None:
            item_id = uuid7(now)
            kind = {"gmail": "email_message", "calendar": "calendar_event", "drive": "file"}
            session.add(
                SourceItem(
                    id=item_id,
                    user_id=self.user_id,
                    source_id=self.source_id,
                    provider_item_id=step.key,
                    item_kind=kind.get(provider, "upload"),
                    title=step.key[:255],
                    first_seen_at=now,
                    last_seen_at=now,
                    status="active",
                    privacy_level="full",
                    sensitivity="normal",
                    origin_fingerprint=_sha(step.key),
                    data_class="synthetic",
                    row_version=1,
                )
            )
            session.flush()
            self.items[step.key] = item_id
        else:
            item = session.get(SourceItem, item_id)
            if item is None:
                raise LookupError(step.key)
            item.status, item.last_seen_at = "active", now
            item.row_version += 1
        if session.scalar(
            select(DocumentVersion.id).where(
                DocumentVersion.source_item_id == item_id,
                DocumentVersion.version_no == step.version,
            )
        ):
            return  # learned again (a restored file): nothing new to read
        body = "\n".join(s.display for s in found) or step.source
        version_id, chunk_id = uuid7(now), uuid7(now)
        session.add(
            DocumentVersion(
                id=version_id,
                user_id=self.user_id,
                source_item_id=item_id,
                version_no=step.version,
                content_hash=_sha(f"{step.source}\n{body}"),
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
                user_id=self.user_id,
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
        offset = 0
        for statement in found:
            start = body.index(statement.display, offset) if statement.display else 0
            offset = start + len(statement.display)
            self._claim(session, statement, step, item_id, version_id, chunk_id, start, provider)
        if step.version > 1:
            supersede_missing(session, item_id=item_id, version_no=step.version, now=now)

    def _claim(
        self,
        session: Session,
        statement: Statement,
        step: Step,
        item_id: UUID,
        version_id: UUID,
        chunk_id: UUID,
        start: int,
        provider: str,
    ) -> None:
        now = step.moment
        predicate = Predicate(statement.predicate)
        decided = resolve_authority(
            self.amap,
            predicate=predicate,
            source_type=SOURCE_TYPE.get(provider, "upload"),
            document_kind=DOCUMENT_KIND.get(statement.authority),
        )
        origin = self.origins.get(
            (step.source, statement.fact_id), self.origins.get((step.source, ""))
        ) or _sha(f"origin:{step.key}")
        evidence_id = uuid7(now)
        end = start + len(statement.display)
        session.add(
            Evidence(
                id=evidence_id,
                user_id=self.user_id,
                source_item_id=item_id,
                document_version_id=version_id,
                chunk_id=chunk_id,
                span_start=start,
                span_end=end,
                doc_start=start,
                doc_end=end,
                excerpt_hash=_sha(statement.display),
                evidence_time=now,
                observed_at=now,
                source_authority=decided.authority,
                source_reliability=decided.reliability,
                origin_fingerprint=origin,
                sensitivity="normal",
                data_class="synthetic",
            )
        )
        session.flush()
        subject = self._entity(session, "project", statement.subject, now)
        if statement.predicate in ENTITY_PREDICATES:
            person = self._value_entity(session, statement, now)
            value: dict[str, Any] = {"type": "entity", "entity_id": str(person)}
        else:
            value = _value(statement)
        apply_claim(
            session,
            ClaimInput(
                user_id=self.user_id,  # type: ignore[arg-type]
                subject_entity_id=subject,
                predicate=predicate,
                qualifier_key=statement.qualifier,
                value=value,
                value_display=statement.display,
                info_type="asserted_fact",
                evidence_ids=[evidence_id],
                evidence_time=now,
                source_item_id=item_id,
                version_no=step.version,
                source_authority=decided.authority,
                source_reliability=decided.reliability,
                confidence=0.9,
                confidence_components={},
                sensitivity="normal",
                timezone=TIMEZONE,
                extraction_run_id=None,
            ),
            now,
        )

    def fact(self, session: Session, statement: Statement) -> Fact | None:
        subject = self.entities.get(("project", statement.subject))
        if subject is None:
            return None
        query = select(Fact).where(
            Fact.subject_entity_id == subject, Fact.predicate == statement.predicate
        )
        if statement.qualifier is None:
            query = query.where(Fact.qualifier_key.is_(None))
        else:
            query = query.where(Fact.qualifier_key == statement.qualifier)
        return session.scalar(query)

    def _statement(self, fact_id: str) -> Statement | None:
        for found in self.by_source.values():
            for s in found:
                if s.fact_id == fact_id:
                    return s
        return None

    def _correct(self, session: Session, step: Step) -> None:
        statement = self._statement(step.key)
        fact = self.fact(session, statement) if statement is not None else None
        if fact is None:
            return
        apply_correction(
            session,
            fact,
            value={"type": "text", "text": step.value},
            value_display=step.value,
            note=None,
            timezone=TIMEZONE,
            now=step.moment,
        )

    # --- what the product holds -------------------------------------------------------------

    def disagreed(self) -> list[list[str]]:
        """Every fact the product recorded a conflict group for, as the ledger fact IDs it
        holds (two ledger facts with one subject, predicate and qualifier are one fact)."""
        if self.user_id is None:
            raise RuntimeError("start() first")
        found: dict[UUID, list[str]] = defaultdict(list)
        with tenant_transaction(self.engine, self.user_id) as session:
            with_groups = set(session.scalars(select(ConflictGroup.fact_id)).all())
            for fact_id in sorted({s.fact_id for v in self.by_source.values() for s in v}):
                statement = self._statement(fact_id)
                fact = self.fact(session, statement) if statement is not None else None
                if fact is not None and fact.id in with_groups:
                    found[fact.id].append(fact_id)
        return sorted(found.values())

    def observe(self, row: dict[str, Any], moment: datetime) -> dict[str, Any]:
        """The product's state for a gold conflict's fact at its moment."""
        if self.user_id is None:
            raise RuntimeError("start() first")
        statement = self._statement(str(row["fact_id"]))
        with tenant_transaction(self.engine, self.user_id) as session:
            fact = self.fact(session, statement) if statement is not None else None
            if fact is None:
                return {"detected": False, "selected": None, "reason_code": None, "disclosed": []}
            groups = list(
                session.scalars(
                    select(ConflictGroup)
                    .where(ConflictGroup.fact_id == fact.id, ConflictGroup.opened_at <= moment)
                    .order_by(ConflictGroup.opened_at, ConflictGroup.id)
                )
            )
            current = (
                session.get(FactVersion, fact.current_version_id)
                if (fact.current_version_id and fact.group_status != "disputed")
                else None
            )
            live = (
                session.execute(
                    text(
                        "SELECT DISTINCT v.value_display FROM fact_versions v WHERE v.fact_id = :f"
                        " AND (v.created_by = 'user' AND v.claim_status = 'current'"
                        " OR EXISTS (SELECT 1 FROM fact_version_evidence fe"
                        " JOIN evidence e ON e.id = fe.evidence_id"
                        " JOIN source_items i ON i.id = e.source_item_id"
                        " WHERE fe.fact_version_id = v.id AND fe.role = 'supports'"
                        " AND i.status = 'active'"
                        " AND document_version_is_current(e.document_version_id)))"
                    ),
                    {"f": fact.id},
                )
                .scalars()
                .all()
            )
            decided = [g for g in groups if g.resolution in conflicts_resolutions()]
            reason = decided[-1].resolution if decided else None
            if current is not None and current.source_authority == "user_correction":
                reason = "user_correction"
            return {
                "detected": bool(groups),
                "selected": current.value_display if current is not None else None,
                "reason_code": reason if current is not None else None,
                "disclosed": sorted(live),
                "group_status": fact.group_status,
                "selection_reason_code": current.selection_reason_code if current else None,
            }


def conflicts_resolutions() -> set[str]:
    return {"authority", "recency", "user_correction", "corroboration"}


def replay_world(world: Mvp2World, engine: Engine) -> dict[str, Any]:
    """Replay one world and return E11 outputs for its gold conflicts."""
    gold = conflicts.gold(world)
    steps = timeline(world)
    replay = Replay(world, engine)
    replay.start(min(s.moment for s in steps) if steps else datetime.now(UTC))
    asked = sorted(gold, key=lambda r: (datetime.fromisoformat(str(r["at"])), r["conflict_id"]))
    out: dict[str, Any] = {}
    index = 0
    for row in asked:
        moment = datetime.fromisoformat(str(row["at"]))
        while index < len(steps) and steps[index].moment <= moment:
            replay.apply(steps[index])
            index += 1
        out[str(row["conflict_id"])] = replay.observe(row, moment)
    for step in steps[index:]:
        replay.apply(step)
    gold_facts = {str(r["fact_id"]) for r in gold}
    for ledger_ids in replay.disagreed():
        if not gold_facts & set(ledger_ids):  # a conflict the system raised the gold doesn't have
            out[f"{world.world_id}-system-{'+'.join(ledger_ids)}"] = {"detected": True}
    return {"conflicts": out}


def _calendar(row: dict[str, Any]) -> bool:
    return any(
        str(s).startswith("calendar:") for value in row["values"] for s in value.get("sources", [])
    )


def summary(world: Mvp2World, outputs: dict[str, Any]) -> dict[str, Any]:
    rows = conflicts.gold(world)
    without = [r for r in rows if not _calendar(r)]
    kept = {
        "conflicts": {
            k: v
            for k, v in outputs["conflicts"].items()
            if k in {str(r["conflict_id"]) for r in without}
        }
    }
    return {
        "world": world.world_id,
        "system": conflicts.score(rows, outputs),
        "newest_wins": conflicts.score(rows, conflicts.newest_wins(rows, world.learned_at)),
        "system_without_calendar": conflicts.score(without, kept),
        "misses": {
            str(r["conflict_id"]): {
                "expected": r.get("expected_selection"),
                "behaviour": r["expected_behaviour"],
                "reason": r["reason_code"],
                "got": outputs["conflicts"].get(str(r["conflict_id"])),
            }
            for r in rows
            if not conflicts.score([r], outputs)["selection_accuracy"]
            or conflicts.score([r], outputs)["reason_accuracy"] != 1.0
        },
    }


def pooled(worlds: Iterable[tuple[Mvp2World, dict[str, Any]]]) -> dict[str, Any]:
    """Every world's conflicts scored together (conflict IDs carry the world's ID)."""
    rows: list[dict[str, Any]] = []
    system: dict[str, Any] = {}
    baseline: dict[str, Any] = {}
    for world, outputs in worlds:
        gold = conflicts.gold(world)
        rows += gold
        system.update(outputs["conflicts"])
        baseline.update(conflicts.newest_wins(gold, world.learned_at)["conflicts"])
    return {
        "system": conflicts.score(rows, {"conflicts": system}),
        "newest_wins": conflicts.score(rows, {"conflicts": baseline}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("worlds", nargs="+", type=Path)
    parser.add_argument("--server", required=True, help="PostgreSQL owner URL of the server")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    results: list[tuple[Mvp2World, dict[str, Any]]] = []
    report: dict[str, Any] = {"worlds": []}
    for path in args.worlds:
        world = Mvp2World.load(path)
        with fresh_database(args.server, prefix="autonoetic_e11") as db:
            outputs = replay_world(world, db.app)
        results.append((world, outputs))
        report["worlds"].append({**summary(world, outputs), "outputs": outputs})
    report["pooled"] = pooled(results)
    document = json.dumps(report, indent=2, sort_keys=True, default=str)
    if args.out:
        args.out.write_text(document + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "pooled": report["pooled"],
                "per_world": [
                    {k: w[k] for k in ("world", "system", "newest_wins", "system_without_calendar")}
                    for w in report["worlds"]
                ],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
