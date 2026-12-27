"""The feedback rules on PostgreSQL (MVP2 10; REQ-4.17-06, REQ-4.17-08; TC-4.17-05).

Two paths share :mod:`autonoetic.feedback.model`, so they agree by construction:

* **As it is given** (:func:`record_relevance`, from ``POST /feedback``): in the request's tenant
  transaction, under a per-user lock, the user's derived state is read, the one event is applied,
  and the rows that changed are written, all before the event itself is stored.
* **From the log** (:func:`replay`): every relevance rating in ``feedback_events``, in
  insertion order (``seq``, migration 0036: the order they were applied under the lock), applied
  to an empty state, with each answer's question taken from the conversation (the user message
  before the answer) and embedded again.

:func:`rebuild_and_compare` replays, compares with the stored rows (``model.compare``), logs any
mismatch and writes the rebuilt rows; :class:`FeedbackReconciler` runs it nightly per user as
the ``feedback`` store of ``reconciliation_runs``. Deleting a conversation removes its feedback
events, so :func:`forget_answers` rebuilds the rest at once from the stored question embeddings:
nothing derived from the deleted questions is left.

Only citation ratings move weights: ``relevant``/``not_relevant`` on a cited item (the main plan's
"retrieved evidence item within an answer"); a relevance rating of a whole answer is stored only.
Convincing ratings of an answer or a suggestion count in ``explanation_trust`` only
(:func:`record_trust`), never in a weight; they are rebuilt and compared with the rest.
Suggestion outcomes are typed by what they are about (MVP3 M3-15, REQ-4.17-03), and each kind
updates only its own aggregate:

* accept or reject (``accept``, ``reject``, ``dismiss``) → ``suggestion_acceptance``
  (:func:`record_acceptance`, the acceptance statistics of REQ-4.17-06);
* timing (``snooze``, ``not_now``) → ``timing_feedback_stats`` (:func:`record_timing`), the
  Timing Engine's receptiveness records, per need type, week and local three-hour bin;
* every outcome of a suggestion about a goal → ``plan_suggestion_counts`` (:func:`record_plan`),
  per goal and day, which drift reads (REQ-4.13-14, :func:`plan_deferrals`).

None of them changes a fact, a need label or a retrieval weight. All three are rebuilt and
compared nightly with the weights and trust. An undone rating (0037) counts as never given on
both paths (:func:`undo_rating`).
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import FeedbackEvent
from autonoetic.feedback.model import (
    ACCEPTANCE,
    EXPLANATION_TYPES,
    OUTCOMES,
    PLAN,
    RELEVANCE,
    TIMING,
    TRUST,
    CitedItem,
    Diff,
    Example,
    FeedbackState,
    Signature,
    acceptance_rate,
    apply_outcome,
    apply_plan,
    apply_relevance,
    apply_suggestion_outcome,
    apply_timing,
    apply_trust,
    assign_signature,
    beta,
    compare,
    hour_bin,
    item_key,
    plan_kind,
    same_row,
    set_relevance,
    set_trust,
    source_key,
    standing,
    trust_score,
    trust_scores,
    week_of,
)
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.reconcile import ReconcileResult, record_run

log = logging.getLogger(__name__)

STORE = "feedback"
# The question's embedding and model version, per answer (None: the answer can't be signed).
EmbedQuestions = Callable[[Mapping[UUID, str]], Mapping[UUID, tuple[Sequence[float], str]]]


def normalize_question(question: str) -> str:
    """The question as it is embedded for its signature: whitespace collapsed."""
    return " ".join(question.split())


def lock_feedback(session: Session, user_id: UUID) -> None:
    """Serialize one user's feedback state (events as they are given, rebuilds)."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"feedback:{user_id}"},
    )


def embedder_questions(embedder: Embedder) -> EmbedQuestions:
    """Embed questions again with ``embedder`` (the nightly rebuild)."""

    def embed(questions: Mapping[UUID, str]) -> dict[UUID, tuple[Sequence[float], str]]:
        ids = list(questions)
        out: dict[UUID, tuple[Sequence[float], str]] = {}
        for start in range(0, len(ids), 64):
            batch = ids[start : start + 64]
            vectors = embedder.embed([normalize_question(questions[a]) for a in batch])
            out.update(
                {a: (v, embedder.model_version) for a, v in zip(batch, vectors, strict=True)}
            )
        return out

    return embed


# --- reading and writing the derived rows -------------------------------------------------------


RELEVANCE_PARTS = ("signatures", "examples", "weights")
TRUST_PARTS = ("trust",)
ACCEPTANCE_PARTS = ("acceptance",)
TIMING_PARTS = ("timing",)
PLAN_PARTS = ("plan",)
ALL_PARTS = RELEVANCE_PARTS + TRUST_PARTS + ACCEPTANCE_PARTS + TIMING_PARTS + PLAN_PARTS


def load_state(
    session: Session,
    user_id: UUID,
    *,
    examples_for: Sequence[UUID] | None = None,
    parts: Sequence[str] = ALL_PARTS,
) -> FeedbackState:
    """The stored rows of ``parts``; examples only for ``examples_for`` when given (all
    otherwise). A part not read stays empty, so :func:`save` leaves its table alone."""
    state = FeedbackState()
    if "signatures" in parts:
        for sid, model_version, centroid, count in session.execute(
            text(
                "SELECT id, model_version, centroid, example_count FROM query_signatures"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.signatures[sid] = Signature(model_version, [float(v) for v in centroid], count)
    if "examples" in parts:
        query = (
            "SELECT message_id, signature_id, embedding FROM query_signature_examples"
            " WHERE user_id = :u"
        )
        params: dict[str, Any] = {"u": user_id}
        if examples_for is not None:
            query += " AND message_id = ANY(:ids)"
            params["ids"] = list(examples_for)
        for message_id, sid, embedding in session.execute(text(query), params):
            state.examples[message_id] = Example(sid, tuple(float(v) for v in embedding))
    if "weights" in parts:
        for sid, scope, key, pos, neg in session.execute(
            text(
                "SELECT signature_id, scope, item_key, pos, neg FROM retrieval_feedback_weights"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.weights[(sid, scope, key)] = (pos, neg)
    if "trust" in parts:
        for kind, week, yes, partial, no in session.execute(
            text(
                "SELECT explanation_type, week, yes, partial, no FROM explanation_trust"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.trust[(kind, week)] = (yes, partial, no)
    if "acceptance" in parts:
        for rule, week, accepted, rejected, dismissed in session.execute(
            text(
                "SELECT rule, week, accepted, rejected, dismissed FROM suggestion_acceptance"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.acceptance[(rule, week)] = (accepted, rejected, dismissed)
    if "timing" in parts:
        for rule, week, bin_, snoozed, not_now in session.execute(
            text(
                "SELECT rule, week, hour_bin, snoozed, not_now FROM timing_feedback_stats"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.timing[(rule, week, bin_)] = (snoozed, not_now)
    if "plan" in parts:
        for goal, day, *counts in session.execute(
            text(
                "SELECT goal_id, day, accepted, rejected, dismissed, deferred"
                " FROM plan_suggestion_counts WHERE user_id = :u"
            ),
            {"u": user_id},
        ):
            state.plan[(goal, day)] = tuple(counts)
    return state


def _changed(before: Mapping[Any, Any], after: Mapping[Any, Any]) -> tuple[list[Any], list[Any]]:
    upserts = [k for k, v in after.items() if k not in before or not same_row(before[k], v)]
    deletes = [k for k in before if k not in after]
    return upserts, deletes


def save(
    session: Session, user_id: UUID, before: FeedbackState, after: FeedbackState, now: datetime
) -> int:
    """Write the rows that differ between ``before`` (what is stored) and ``after``; the number
    of rows written or deleted."""
    sig_up, sig_del = _changed(before.signatures, after.signatures)
    ex_up, ex_del = _changed(before.examples, after.examples)
    w_up, w_del = _changed(before.weights, after.weights)
    t_up, t_del = _changed(before.trust, after.trust)
    a_up, a_del = _changed(before.acceptance, after.acceptance)
    tm_up, tm_del = _changed(before.timing, after.timing)
    p_up, p_del = _changed(before.plan, after.plan)
    for rule, week, bin_ in tm_del:
        session.execute(
            text(
                "DELETE FROM timing_feedback_stats WHERE user_id = :u AND rule = :r AND week = :w"
                " AND hour_bin = :b"
            ),
            {"u": user_id, "r": rule, "w": week, "b": bin_},
        )
    for rule, week, bin_ in tm_up:
        snoozed, not_now = after.timing[(rule, week, bin_)]
        session.execute(
            text(
                "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed,"
                " not_now, updated_at) VALUES (:u, :r, :w, :b, :s, :n, :t)"
                " ON CONFLICT (user_id, rule, week, hour_bin) DO UPDATE SET"
                " snoozed = EXCLUDED.snoozed, not_now = EXCLUDED.not_now,"
                " updated_at = EXCLUDED.updated_at"
            ),
            {"u": user_id, "r": rule, "w": week, "b": bin_, "s": snoozed, "n": not_now, "t": now},
        )
    for goal, day in p_del:
        session.execute(
            text(
                "DELETE FROM plan_suggestion_counts WHERE user_id = :u AND goal_id = :g"
                " AND day = :d"
            ),
            {"u": user_id, "g": goal, "d": day},
        )
    for goal, day in p_up:
        accepted, rejected, dismissed, deferred = after.plan[(goal, day)]
        session.execute(
            text(
                "INSERT INTO plan_suggestion_counts (user_id, goal_id, day, accepted, rejected,"
                " dismissed, deferred, updated_at) VALUES (:u, :g, :d, :a, :r, :x, :f, :t)"
                " ON CONFLICT (user_id, goal_id, day) DO UPDATE SET accepted = EXCLUDED.accepted,"
                " rejected = EXCLUDED.rejected, dismissed = EXCLUDED.dismissed,"
                " deferred = EXCLUDED.deferred, updated_at = EXCLUDED.updated_at"
            ),
            {
                "u": user_id,
                "g": goal,
                "d": day,
                "a": accepted,
                "r": rejected,
                "x": dismissed,
                "f": deferred,
                "t": now,
            },
        )
    for rule, week in a_del:
        session.execute(
            text(
                "DELETE FROM suggestion_acceptance WHERE user_id = :u AND rule = :r AND week = :w"
            ),
            {"u": user_id, "r": rule, "w": week},
        )
    for rule, week in a_up:
        accepted, rejected, dismissed = after.acceptance[(rule, week)]
        session.execute(
            text(
                "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, rejected,"
                " dismissed, updated_at) VALUES (:u, :r, :w, :a, :j, :d, :t)"
                " ON CONFLICT (user_id, rule, week) DO UPDATE SET accepted = EXCLUDED.accepted,"
                " rejected = EXCLUDED.rejected, dismissed = EXCLUDED.dismissed,"
                " updated_at = EXCLUDED.updated_at"
            ),
            {
                "u": user_id,
                "r": rule,
                "w": week,
                "a": accepted,
                "j": rejected,
                "d": dismissed,
                "t": now,
            },
        )
    for kind, week in t_del:
        session.execute(
            text(
                "DELETE FROM explanation_trust WHERE user_id = :u AND explanation_type = :k"
                " AND week = :w"
            ),
            {"u": user_id, "k": kind, "w": week},
        )
    for kind, week in t_up:
        yes, partial, no = after.trust[(kind, week)]
        session.execute(
            text(
                "INSERT INTO explanation_trust (user_id, explanation_type, week, yes, partial,"
                " no, updated_at) VALUES (:u, :k, :w, :y, :p, :n, :t)"
                " ON CONFLICT (user_id, explanation_type, week) DO UPDATE SET yes = EXCLUDED.yes,"
                " partial = EXCLUDED.partial, no = EXCLUDED.no, updated_at = EXCLUDED.updated_at"
            ),
            {"u": user_id, "k": kind, "w": week, "y": yes, "p": partial, "n": no, "t": now},
        )
    for sid, scope, key in w_del:
        session.execute(
            text(
                "DELETE FROM retrieval_feedback_weights WHERE user_id = :u AND signature_id = :s"
                " AND scope = :c AND item_key = :k"
            ),
            {"u": user_id, "s": sid, "c": scope, "k": key},
        )
    if ex_del:
        session.execute(
            text(
                "DELETE FROM query_signature_examples WHERE user_id = :u AND message_id = ANY(:ids)"
            ),
            {"u": user_id, "ids": ex_del},
        )
    if sig_del:
        session.execute(
            text("DELETE FROM query_signatures WHERE user_id = :u AND id = ANY(:ids)"),
            {"u": user_id, "ids": sig_del},
        )
    for sid in sig_up:
        sig = after.signatures[sid]
        session.execute(
            text(
                "INSERT INTO query_signatures (id, user_id, model_version, centroid,"
                " example_count, created_at, updated_at) VALUES (:id, :u, :m,"
                " CAST(:c AS double precision[]), :n, :t, :t) ON CONFLICT (id) DO UPDATE SET"
                " model_version = EXCLUDED.model_version, centroid = EXCLUDED.centroid,"
                " example_count = EXCLUDED.example_count, updated_at = EXCLUDED.updated_at"
            ),
            {
                "id": sid,
                "u": user_id,
                "m": sig.model_version,
                "c": sig.centroid,
                "n": sig.examples,
                "t": now,
            },
        )
    for message_id in ex_up:
        example = after.examples[message_id]
        session.execute(
            text(
                "INSERT INTO query_signature_examples (user_id, message_id, signature_id,"
                " embedding, created_at) VALUES (:u, :m, :s, CAST(:e AS double precision[]), :t)"
                " ON CONFLICT (user_id, message_id) DO UPDATE SET"
                " signature_id = EXCLUDED.signature_id, embedding = EXCLUDED.embedding"
            ),
            {
                "u": user_id,
                "m": message_id,
                "s": example.signature_id,
                "e": list(example.embedding),
                "t": now,
            },
        )
    for sid, scope, key in w_up:
        pos, neg = after.weights[(sid, scope, key)]
        session.execute(
            text(
                "INSERT INTO retrieval_feedback_weights (user_id, signature_id, scope, item_key,"
                " pos, neg, updated_at) VALUES (:u, :s, :c, :k, :p, :n, :t)"
                " ON CONFLICT (user_id, signature_id, scope, item_key) DO UPDATE SET"
                " pos = EXCLUDED.pos, neg = EXCLUDED.neg, updated_at = EXCLUDED.updated_at"
            ),
            {"u": user_id, "s": sid, "c": scope, "k": key, "p": pos, "n": neg, "t": now},
        )
    changed = (
        sig_up,
        sig_del,
        ex_up,
        ex_del,
        w_up,
        w_del,
        t_up,
        t_del,
        a_up,
        a_del,
        tm_up,
        tm_del,
        p_up,
        p_del,
    )
    return sum(map(len, changed))


# --- what an event is about ---------------------------------------------------------------------


def document_versions(
    session: Session, chunks: Sequence[UUID], facts: Sequence[UUID]
) -> dict[tuple[UUID, UUID], UUID]:
    """The document version each piece of evidence was read from, by (evidence ref, source
    item): a chunk's own version; for a fact version, the latest document version of that source
    item among its supporting evidence. Events and emails have no document version."""
    out: dict[tuple[UUID, UUID], UUID] = {}
    if chunks:
        for chunk, item, version in session.execute(
            text(
                "SELECT c.id, v.source_item_id, v.id FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id WHERE c.id = ANY(:ids)"
            ),
            {"ids": list(chunks)},
        ):
            out[(chunk, item)] = version
    if facts:
        for fact, item, version in session.execute(
            text(
                "SELECT DISTINCT ON (fe.fact_version_id, e.source_item_id)"
                " fe.fact_version_id, e.source_item_id, e.document_version_id"
                " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN document_versions dv ON dv.id = e.document_version_id"
                " WHERE fe.fact_version_id = ANY(:ids) AND fe.role = 'supports'"
                " ORDER BY fe.fact_version_id, e.source_item_id, dv.version_no DESC"
            ),
            {"ids": list(facts)},
        ):
            out[(fact, item)] = version
    return out


def cited_items(
    session: Session, citations: Sequence[tuple[UUID, UUID]]
) -> dict[tuple[UUID, UUID], CitedItem]:
    """The canonical item and source of each (answer, cited ref) that is still recorded."""
    if not citations:
        return {}
    answers = list({a for a, _ in citations})
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (c.message_id, c.evidence_ref) c.message_id, c.evidence_ref,"
            " c.evidence_kind, c.source_item_id, i.source_id, s.source_type"
            " FROM message_citations c LEFT JOIN source_items i ON i.id = c.source_item_id"
            " LEFT JOIN sources s ON s.id = i.source_id"
            " WHERE c.message_id = ANY(:a)"
            " ORDER BY c.message_id, c.evidence_ref, c.claim_index, c.evidence_kind"
        ),
        {"a": answers},
    ).all()
    wanted = set(citations)
    kept = [r for r in rows if (r[0], r[1]) in wanted]
    versions = document_versions(
        session,
        [ref for _, ref, kind, item, _, _ in kept if kind == "chunk" and item],
        [ref for _, ref, kind, item, _, _ in kept if kind == "fact_version" and item],
    )
    return {
        (answer, ref): CitedItem(
            item_key(kind, ref, item, versions.get((ref, item)) if item else None),
            source_key(source, source_type),
        )
        for answer, ref, kind, item, source, source_type in kept
    }


def questions_of(session: Session, answer_ids: Sequence[UUID]) -> dict[UUID, str]:
    """Each answer's question: the user message just before it in its conversation."""
    if not answer_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT a.id, q.content FROM chat_messages a CROSS JOIN LATERAL ("
            " SELECT content FROM chat_messages m WHERE m.session_id = a.session_id"
            " AND m.role = 'user' AND m.seq < a.seq ORDER BY m.seq DESC LIMIT 1) q"
            " WHERE a.id = ANY(:ids) AND a.role = 'assistant'"
        ),
        {"ids": list(answer_ids)},
    ).all()
    return {answer: content for answer, content in rows if content and content.strip()}


@dataclass(frozen=True)
class Rating:
    """A rating event as the rules see it."""

    id: UUID
    label: str
    given_at: datetime
    timezone: str | None = None  # the user's zone when it was given (timing feedback)


def ratings_of(
    session: Session,
    target_type: str,
    target_id: UUID,
    citation_ref: UUID | None,
    labels: Sequence[str],
) -> list[Rating]:
    """The target's ratings among ``labels`` that were not undone, in the order they were
    applied (call in the user's tenant transaction, under :func:`lock_feedback`)."""
    rows = session.execute(
        text(
            "SELECT e.id, e.feedback_type, e.created_at, e.payload->>'timezone'"
            " FROM feedback_events e"
            " WHERE e.target_type = :k AND e.target_id = :i"
            " AND e.citation_ref IS NOT DISTINCT FROM CAST(:r AS uuid)"
            " AND e.feedback_type = ANY(:types)"
            # A rating that was undone counts as never given (an undo names it, 0037).
            " AND NOT EXISTS (SELECT 1 FROM feedback_events u WHERE u.user_id = e.user_id"
            " AND u.undoes = e.id) ORDER BY e.seq"
        ),
        {"k": target_type, "i": target_id, "r": citation_ref, "types": list(labels)},
    ).all()
    return [Rating(i, label, at, zone) for i, label, at, zone in rows]


def _latest_relevance(session: Session, answer_id: UUID, ref: UUID) -> str | None:
    rated = ratings_of(session, "citation", answer_id, ref, list(RELEVANCE))
    return rated[-1].label if rated else None


# --- as it is given -----------------------------------------------------------------------------


def record_relevance(
    session: Session,
    user_id: UUID,
    embedder: Embedder,
    *,
    answer_id: UUID,
    ref: UUID,
    label: str,
    now: datetime,
) -> dict[str, Any]:
    """Apply one relevance rating of a cited item (call before the event is stored, in the
    same transaction). The result says which signature it counted for and the item's weight
    there now; ``weights_changed`` is false for a repeat of the latest rating."""
    lock_feedback(session, user_id)
    item = cited_items(session, [(answer_id, ref)]).get((answer_id, ref))
    question = questions_of(session, [answer_id]).get(answer_id)
    if item is None or question is None:
        return {"query_signature_id": None, "weights_changed": False}
    before = load_state(session, user_id, examples_for=[answer_id], parts=RELEVANCE_PARTS)
    previous = _latest_relevance(session, answer_id, ref)
    if previous is not None:
        before.relevance[(answer_id, ref)] = previous
    after = before.copy()

    def embed() -> tuple[Sequence[float], str]:
        return embedder.embed([normalize_question(question)])[0], embedder.model_version

    sid = assign_signature(after, user_id, answer_id, embed)
    changed = apply_relevance(after, sid, answer_id, ref, label, item)
    save(session, user_id, before, after, now)
    pos, neg = after.weights.get((sid, "item", item.item_key), (0, 0))
    return {
        "query_signature_id": str(sid),
        "weights_changed": changed,
        "item_weight": round(beta(pos, neg), 6),
    }


def _standing(rated: Sequence[Rating]) -> tuple[str, date] | None:
    return standing((r.label, week_of(r.given_at)) for r in rated)


def _latest_rating(session: Session, target_type: str, target_id: UUID) -> tuple[str, date] | None:
    """What the explanation's ratings count as now. Not simply the latest event's week: a
    repeat of the same rating in a later week leaves the count in the earlier one."""
    return _standing(ratings_of(session, target_type, target_id, None, list(TRUST)))


def record_trust(
    session: Session,
    user_id: UUID,
    *,
    target_type: str,
    target_id: UUID,
    label: str,
    now: datetime,
) -> dict[str, Any]:
    """Apply one convincing rating of an explanation (before the event is stored, in the same
    transaction). Only ``explanation_trust`` changes: never a signature or a weight."""
    lock_feedback(session, user_id)
    before = load_state(session, user_id, parts=TRUST_PARTS)
    previous = _latest_rating(session, target_type, target_id)
    if previous is not None:
        before.ratings[(target_type, target_id)] = previous
    after = before.copy()
    changed = apply_trust(after, target_type, target_id, label, week_of(now))
    save(session, user_id, before, after, now)
    kind = EXPLANATION_TYPES[target_type]
    return {
        "explanation_type": kind,
        "trust_changed": changed,
        "trust": trust_scores(after.trust).get(kind, 0.5),
    }


# --- suggestion acceptance ----------------------------------------------------------------------


def record_acceptance(
    session: Session,
    user_id: UUID,
    *,
    suggestion_id: UUID,
    rule: str,
    outcome: str,
    now: datetime,
) -> bool:
    """Count one accept or reject outcome (``accept``, ``reject``, ``dismiss``) in the
    acceptance statistics (before the event is stored, in the same transaction). Measurement
    only: never a weight, trust, a timing statistic or a suggestion's state. False when it
    changes nothing (the same outcome again)."""
    lock_feedback(session, user_id)
    before = load_state(session, user_id, parts=ACCEPTANCE_PARTS)
    previous = _standing(ratings_of(session, "suggestion", suggestion_id, None, list(ACCEPTANCE)))
    if previous is not None:
        before.outcomes[suggestion_id] = previous
    after = before.copy()
    changed = apply_outcome(after, suggestion_id, rule, outcome, week_of(now))
    save(session, user_id, before, after, now)
    return changed


def acceptance_summary(session: Session, user_id: UUID) -> dict[str, dict[str, Any]]:
    """The acceptance statistics per suggestion rule: counts, rate and weekly trend."""
    state = load_state(session, user_id, parts=ACCEPTANCE_PARTS)
    out: dict[str, dict[str, Any]] = {}
    for rule in sorted({r for r, _ in state.acceptance}):
        weeks = sorted((w, c) for (r, w), c in state.acceptance.items() if r == rule)
        accepted, rejected, dismissed = (sum(c[i] for _, c in weeks) for i in range(3))
        out[rule] = {
            "rate": round(acceptance_rate(accepted, rejected, dismissed), 6),
            "accepted": accepted,
            "rejected": rejected,
            "dismissed": dismissed,
            "weeks": [
                {"week": w.isoformat(), "rate": round(acceptance_rate(*c), 6), "outcomes": sum(c)}
                for w, c in weeks
            ],
        }
    return out


# --- timing statistics and plan-suggestion counts (MVP3 M3-15) ----------------------------------


def user_timezone(session: Session, user_id: UUID) -> str:
    """The user's IANA zone, for the local hour bin of timing feedback."""
    zone = session.scalar(text("SELECT timezone FROM users WHERE id = :u"), {"u": user_id})
    return str(zone) if zone else "UTC"


def _timing_standing(rated: Sequence[Rating], timezone: str) -> tuple[str, tuple[date, int]] | None:
    return standing(
        (r.label, (week_of(r.given_at), hour_bin(r.given_at, r.timezone or timezone)))
        for r in rated
    )


def record_timing(
    session: Session,
    user_id: UUID,
    *,
    suggestion_id: UUID,
    rule: str,
    label: str,
    timezone: str,
    now: datetime,
) -> bool:
    """Count timing feedback (``snooze``, ``not_now``) in the Timing Engine's statistics
    (before the event is stored, in the same transaction), in the local hour bin of
    ``timezone``. Only ``timing_feedback_stats`` changes: never the acceptance statistics, a
    need label, fact truth or a weight. False when it changes nothing (the same again)."""
    lock_feedback(session, user_id)
    before = load_state(session, user_id, parts=TIMING_PARTS)
    previous = _timing_standing(
        ratings_of(session, "suggestion", suggestion_id, None, list(TIMING)), timezone
    )
    if previous is not None:
        before.deferrals[suggestion_id] = previous
    after = before.copy()
    changed = apply_timing(after, suggestion_id, rule, label, week_of(now), hour_bin(now, timezone))
    save(session, user_id, before, after, now)
    return changed


PLAN_GOALS_SQL = (
    # The goals a suggestion is about: its need's subjects, a goal itself or a milestone's goal.
    # Goals that no longer exist are left out, so a deleted goal keeps no count.
    "SELECT DISTINCT s.id, g.id FROM suggestions s"
    " JOIN suggestion_candidates c ON c.id = s.candidate_id"
    " JOIN need_predictions n ON n.id = c.need_id"
    " CROSS JOIN LATERAL jsonb_array_elements(n.subject_refs) r"
    " LEFT JOIN milestones m ON r->>'kind' = 'milestone' AND m.id::text = r->>'id'"
    " JOIN goals g ON g.id::text = CASE WHEN r->>'kind' = 'goal' THEN r->>'id'"
    " ELSE m.goal_id::text END"
    " WHERE s.id = ANY(:ids) AND r->>'kind' IN ('goal', 'milestone')"
)


def plan_goals(session: Session, suggestion_ids: Sequence[UUID]) -> dict[UUID, tuple[UUID, ...]]:
    """The goals each suggestion is about (a plan suggestion has at least one), sorted."""
    if not suggestion_ids:
        return {}
    found: dict[UUID, list[UUID]] = {}
    for suggestion, goal in session.execute(text(PLAN_GOALS_SQL), {"ids": list(suggestion_ids)}):
        found.setdefault(suggestion, []).append(goal)
    return {s: tuple(sorted(g, key=str)) for s, g in found.items()}


def _plan_standing(rated: Sequence[Rating]) -> tuple[str, date] | None:
    return standing((plan_kind(r.label), r.given_at.astimezone(UTC).date()) for r in rated)


def record_plan(
    session: Session, user_id: UUID, *, suggestion_id: UUID, label: str, now: datetime
) -> bool:
    """Count a suggestion's outcome for the goals it is about (before the event is stored, in
    the same transaction): the plan-suggestion counts drift reads (REQ-4.13-14). A suggestion
    about no goal changes nothing. Only ``plan_suggestion_counts`` changes."""
    goals = plan_goals(session, [suggestion_id]).get(suggestion_id, ())
    if not goals:
        return False
    lock_feedback(session, user_id)
    before = load_state(session, user_id, parts=PLAN_PARTS)
    previous = _plan_standing(ratings_of(session, "suggestion", suggestion_id, None, list(PLAN)))
    if previous is not None:
        before.plan_outcomes[suggestion_id] = (previous[0], previous[1], goals)
    after = before.copy()
    changed = apply_plan(after, suggestion_id, goals, label, now.astimezone(UTC).date())
    save(session, user_id, before, after, now)
    return changed


def plan_deferrals(session: Session, goal_ids: Sequence[UUID], since: date) -> dict[UUID, int]:
    """Drift's input (REQ-4.13-14): per goal, the plan suggestions snoozed, put off or
    dismissed on or after ``since`` (a UTC day)."""
    if not goal_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT goal_id, sum(deferred + dismissed) FROM plan_suggestion_counts"
            " WHERE goal_id = ANY(:g) AND day >= :d GROUP BY goal_id"
        ),
        {"g": list(goal_ids), "d": since},
    )
    return {goal: int(n) for goal, n in rows}


# --- undo ---------------------------------------------------------------------------------------


UNDOABLE = frozenset(RELEVANCE) | frozenset(TRUST)


class RatingSupersededError(Exception):
    """A later rating of the same target replaced this one: only the current one is undone."""


def undo_rating(
    session: Session, user_id: UUID, event: FeedbackEvent, now: datetime
) -> dict[str, Any]:
    """Undo a relevance or convincing rating (before the undo event is stored, in the same
    transaction; the caller checks the window). The target's rating is what it was before
    the undone one (the rating it superseded, or none) and its counts move back: a cited
    item's weight, or an explanation's trust. ``restored`` is that rating's label."""
    lock_feedback(session, user_id)
    labels = list(RELEVANCE) if event.feedback_type in RELEVANCE else list(TRUST)
    rated = ratings_of(session, event.target_type, event.target_id, event.citation_ref, labels)
    if not rated or rated[-1].id != event.id:
        raise RatingSupersededError(str(event.id))
    rest = rated[:-1]
    result: dict[str, Any] = {
        "undone_id": str(event.id),
        "restored": rest[-1].label if rest else None,
    }
    if event.target_type == "citation" and event.citation_ref is not None:
        result.update(_undo_relevance(session, user_id, event, event.citation_ref, rest, now))
    elif event.feedback_type in TRUST:
        result.update(_undo_trust(session, user_id, event, rated, rest, now))
    return result  # a whole answer's relevance is stored only: nothing to recompute


def _undo_relevance(
    session: Session,
    user_id: UUID,
    event: FeedbackEvent,
    ref: UUID,
    rest: Sequence[Rating],
    now: datetime,
) -> dict[str, Any]:
    answer_id = event.target_id
    item = cited_items(session, [(answer_id, ref)]).get((answer_id, ref))
    before = load_state(session, user_id, examples_for=[answer_id], parts=RELEVANCE_PARTS)
    example = before.examples.get(answer_id)
    if item is None or example is None:
        return {"query_signature_id": None, "weights_changed": False}  # it was never counted
    sid = example.signature_id
    before.relevance[(answer_id, ref)] = event.feedback_type
    after = before.copy()
    changed = set_relevance(after, sid, answer_id, ref, rest[-1].label if rest else None, item)
    save(session, user_id, before, after, now)
    pos, neg = after.weights.get((sid, "item", item.item_key), (0, 0))
    return {
        "query_signature_id": str(sid),
        "weights_changed": changed,
        "item_weight": round(beta(pos, neg), 6),
    }


def _undo_trust(
    session: Session,
    user_id: UUID,
    event: FeedbackEvent,
    rated: Sequence[Rating],
    rest: Sequence[Rating],
    now: datetime,
) -> dict[str, Any]:
    before = load_state(session, user_id, parts=TRUST_PARTS)
    current = _standing(rated)
    if current is not None:
        before.ratings[(event.target_type, event.target_id)] = current
    after = before.copy()
    changed = set_trust(after, event.target_type, event.target_id, _standing(rest))
    save(session, user_id, before, after, now)
    kind = EXPLANATION_TYPES[event.target_type]
    return {
        "explanation_type": kind,
        "trust_changed": changed,
        "trust": trust_scores(after.trust).get(kind, 0.5),
    }


# --- reading trust ------------------------------------------------------------------------------


def _counts(counts: Sequence[int]) -> dict[str, Any]:
    yes, partial, no = counts
    return {
        "trust": round(trust_score(yes, partial, no), 6),
        "ratings": yes + partial + no,
        "convincing": yes,
        "partial": partial,
        "not_convincing": no,
    }


def trust_summary(session: Session, user_id: UUID) -> dict[str, dict[str, Any]]:
    """Trust per explanation type (``answer`` and ``suggestion``, 0.5 with no ratings), with its
    counts and weekly trend (oldest week first)."""
    state = load_state(session, user_id, parts=TRUST_PARTS)
    out: dict[str, dict[str, Any]] = {}
    for kind in sorted(set(EXPLANATION_TYPES.values())):
        weeks = sorted((w, c) for (k, w), c in state.trust.items() if k == kind)
        total = [sum(c[i] for _, c in weeks) for i in range(3)]
        out[kind] = {
            **_counts(total),
            "weeks": [{"week": w.isoformat(), **_counts(c)} for w, c in weeks],
        }
    return out


# --- from the log -------------------------------------------------------------------------------


@dataclass(frozen=True)
class LoggedRating:
    id: UUID
    target_type: str
    target_id: UUID
    citation_ref: UUID | None
    label: str
    given_at: datetime
    rule: str | None  # a suggestion's rule, for its outcomes
    timezone: str | None  # the user's zone when timing feedback was given


def _events(session: Session) -> list[LoggedRating]:
    """Relevance ratings of cited items, convincing ratings of explanations and suggestion
    outcomes, in the order they were applied."""
    rows = session.execute(
        text(
            "SELECT e.id, e.target_type, e.target_id, e.citation_ref, e.feedback_type,"
            " e.created_at, s.rule, e.payload->>'timezone'"
            " FROM feedback_events e LEFT JOIN suggestions s"
            " ON e.target_type = 'suggestion' AND s.id = e.target_id"
            " WHERE (e.target_type = 'citation' AND e.feedback_type = ANY(:r))"
            " OR (e.target_type = ANY(:e) AND e.feedback_type = ANY(:t))"
            " OR (e.target_type = 'suggestion' AND e.feedback_type = ANY(:a)) ORDER BY e.seq"
        ),
        {
            "r": list(RELEVANCE),
            "e": list(EXPLANATION_TYPES),
            "t": list(TRUST),
            "a": sorted(OUTCOMES),
        },
    ).all()
    return [LoggedRating(*row) for row in rows]


def _undone(session: Session) -> set[UUID]:
    return set(session.scalars(text("SELECT undoes FROM feedback_events WHERE undoes IS NOT NULL")))


def _given(
    vector: Sequence[float], model_version: str
) -> Callable[[], tuple[Sequence[float], str]]:
    return lambda: (vector, model_version)


def replay(session: Session, user_id: UUID, embed_questions: EmbedQuestions) -> FeedbackState:
    """The derived state rebuilt from the feedback log (call in the user's tenant transaction).
    An undone rating counts as never given; an undone citation rating still assigns its
    question to a signature, as it did when it was given."""
    events = _events(session)
    undone = _undone(session)
    timezone = user_timezone(session, user_id)
    goals = plan_goals(
        session, list(dict.fromkeys(e.target_id for e in events if e.label in OUTCOMES))
    )
    rated = [
        (e.target_id, e.citation_ref)
        for e in events
        if e.target_type == "citation" and e.citation_ref
    ]
    citations = cited_items(session, rated)
    questions = questions_of(session, list(dict.fromkeys(a for a, _ in rated)))
    embeddings = embed_questions(questions) if questions else {}
    state = FeedbackState()
    for e in events:
        if e.label in OUTCOMES:
            if e.rule is not None:  # a suggestion that still exists
                apply_suggestion_outcome(
                    state,
                    e.target_id,
                    e.rule,
                    goals.get(e.target_id, ()),
                    e.label,
                    e.given_at,
                    e.timezone or timezone,
                )
            continue
        if e.target_type != "citation":
            if e.id not in undone:
                apply_trust(state, e.target_type, e.target_id, e.label, week_of(e.given_at))
            continue
        ref, target = e.citation_ref, e.target_id
        item = citations.get((target, ref)) if ref else None
        if ref is None or item is None or target not in embeddings:
            continue  # what can't be signed now is skipped, as it was when it was given
        vector, model_version = embeddings[target]
        sid = assign_signature(state, user_id, target, _given(vector, model_version))
        if e.id not in undone:
            apply_relevance(state, sid, target, ref, e.label, item)
    return state


def rebuild_and_compare(
    session: Session,
    user_id: UUID,
    embed_questions: EmbedQuestions,
    now: datetime,
    *,
    repair: bool = True,
) -> Diff:
    """Rebuild from the log, compare with the stored rows, log mismatches (codes and counts
    only) and, with ``repair``, write the rebuilt rows."""
    lock_feedback(session, user_id)
    live = load_state(session, user_id)
    rebuilt = replay(session, user_id, embed_questions)
    diff = compare(live, rebuilt)
    if diff.mismatches:
        log.warning(
            "feedback rebuild differs from the stored rows: missing=%d stale=%d orphaned=%d %s",
            diff.missing,
            diff.stale,
            diff.orphaned,
            ",".join(f"{t}={n}" for t, n in sorted(diff.tables.items())),
        )
        if repair:
            save(session, user_id, live, rebuilt, now)
    return diff


def forget_answers(
    session: Session, user_id: UUID, answer_ids: Sequence[UUID], now: datetime
) -> None:
    """After a conversation's feedback events are deleted: rebuild the rest from the log with
    the stored question embeddings (no embedding server needed), so nothing derived from the
    deleted questions or ratings is left (weights and trust alike)."""
    lock_feedback(session, user_id)
    live = load_state(session, user_id)
    gone = set(answer_ids)
    stored = {
        answer: (example.embedding, live.signatures[example.signature_id].model_version)
        for answer, example in live.examples.items()
        if answer not in gone and example.signature_id in live.signatures
    }

    def from_stored(questions: Mapping[UUID, str]) -> dict[UUID, tuple[Sequence[float], str]]:
        return {a: stored[a] for a in questions if a in stored}

    save(session, user_id, live, replay(session, user_id, from_stored), now)


def _item_keys(item_id: UUID, chunk_ids: Sequence[UUID]) -> list[str]:
    """Every exact key ``item_key`` can give the item: the source item, or a chunk recorded
    alone. Its version keys (``item:<id>@<version>``) are matched by :func:`_version_keys`."""
    return [f"item:{item_id}", *(f"chunk:{c}" for c in chunk_ids)]


def _version_keys(item_id: UUID) -> str:
    """A LIKE pattern for every version key of the item (UUIDs hold no LIKE wildcard)."""
    return f"item:{item_id}@%"


def remove_item_weights(session: Session, item_id: UUID, chunk_ids: Sequence[UUID]) -> int:
    """Document deletion: drop the weight rows keyed by the deleted item (or its chunks) now,
    instead of leaving their keys until the nightly rebuild (E12 counts them as residue)."""
    result = session.execute(
        text(
            "DELETE FROM retrieval_feedback_weights"
            " WHERE item_key = ANY(:keys) OR item_key LIKE :versions"
        ),
        {"keys": _item_keys(item_id, chunk_ids), "versions": _version_keys(item_id)},
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


def weight_residue(session: Session, item_id: UUID, chunk_ids: Sequence[UUID]) -> int:
    """E12: weight rows still keyed by the deleted item. Must be zero."""
    found = session.scalar(
        text(
            "SELECT count(*) FROM retrieval_feedback_weights"
            " WHERE item_key = ANY(:keys) OR item_key LIKE :versions"
        ),
        {"keys": _item_keys(item_id, chunk_ids), "versions": _version_keys(item_id)},
    )
    return int(found or 0)


@dataclass(frozen=True)
class FeedbackReconciler:
    """The nightly rebuild-and-compare (``StoreReconciler`` with ``store = "feedback"``):
    ``checked`` counts the rebuilt rows, the rest the mismatches, all repaired."""

    engine: Engine
    embedder: Embedder
    store: str = STORE

    def reconcile(self, user_id: UUID, now: datetime) -> ReconcileResult:
        with tenant_transaction(self.engine, user_id) as session:
            diff = rebuild_and_compare(session, user_id, embedder_questions(self.embedder), now)
        result = ReconcileResult(
            checked=diff.checked,
            missing=diff.missing,
            stale=diff.stale,
            orphaned=diff.orphaned,
            repaired=diff.mismatches,
        )
        record_run(
            self.engine,
            user_id=user_id,
            store=STORE,
            result=result,
            started_at=now,
            finished_at=now,
        )
        return result
