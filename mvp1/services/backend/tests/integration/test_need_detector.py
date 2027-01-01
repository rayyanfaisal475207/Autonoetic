"""Need Detector v1 (MVP3 M3-10; REQ-4.15-01 to -04, REQ-4.12-01): every rule at its
thresholds, the records and their lifecycle, and the three triggers.

What reads the graph (a meeting's people and projects) runs twice, with Neo4j and with it off
(the PostgreSQL fallback), and must find the same needs.

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local). A rule's window is tested by evaluating at other times, not by moving
the clock.
"""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.proactive import NeedPrediction, NeedStatus, NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.briefs.triggers import pregenerate_due
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.scheduling.config import default_config as schedules
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import execute_run, provision_user, request_run_now
from autonoetic.suggestions.detector import Detection
from autonoetic.suggestions.generator import default_config as generator_config
from autonoetic.suggestions.generator import generate
from autonoetic.suggestions.needs.engine import Evaluated, context, evaluate
from autonoetic.suggestions.needs.store import open_needs
from autonoetic.suggestions.needs.triggers import run_pass
from autonoetic.suggestions.package import need_of
from tests.integration.graph_helpers import GraphPipeline, unreachable_graph
from tests.integration.helpers import Database, Tenant, make_tenant, owner_rows
from tests.integration.test_briefs import (
    BILAL_EMAIL,
    DEADLINE_LINE,
    PLAN,
    PLAN_V2,
    SARA_LINE,
    STATUS_LINE,
    Model,
    add_meeting,
    gateway_for,
    model,
    plan_draft,
)
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    entity,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_suggestions import (
    current,
    feedback,
    sign_in,
    stages,
    suggest_now,
    upload_source,
)

pytestmark = pytest.mark.integration
__all__ = ["model"]

MEETING = datetime(2026, 1, 6, 9, 0, tzinfo=UTC)  # add_meeting's default start
HOUR, MINUTE = timedelta(hours=1), timedelta(minutes=1)
BOTH_LINE = f"Bilal Raza ({BILAL_EMAIL}) works on StudySync."
TEAM_PLAN = f"StudySync Plan\n\n{STATUS_LINE}\n\n{DEADLINE_LINE}\n\n{SARA_LINE}\n\n{BOTH_LINE}"


def _published(database: Database) -> None:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )


@pytest.fixture(params=["graph_off", "graph_on"])
def pipe(
    request: pytest.FixtureRequest,
    database: Database,
    chroma_url: str,
    tmp_path: Path,
    script: Script,  # noqa: F811
) -> GraphPipeline:
    """The ingestion pipeline with v1 selected, on Neo4j and on the fallback."""
    _published(database)
    graph: GraphRepository | None = None
    if request.param == "graph_on":
        graph = request.getfixturevalue("graph")
    pipeline = GraphPipeline(database, chroma_url, tmp_path / "objects", graph, script)  # type: ignore[arg-type]
    pipeline.deps = dataclasses.replace(pipeline.deps, need_detector="v1")
    return pipeline


@pytest.fixture
def plain(pipe: GraphPipeline) -> Iterator[GraphPipeline]:
    """For what the graph has no part in: once, on the fallback."""
    if pipe.deps.graph is not None:
        pytest.skip("reads no graph: covered with the graph off")
    yield pipe


def found(
    pipe: Pipeline,
    tenant: Tenant,  # noqa: F811
    need_type: NeedType,
    at: datetime | None = None,
    *,
    requested: bool = False,
) -> list[Evaluated]:
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        ctx = context(
            session,
            user_id=tenant.user_id,
            now=at or pipe.clock.now(),
            timezone="Asia/Karachi",
            graph=pipe.deps.graph,
            requested=requested,
        )
        return evaluate(ctx, {need_type})


def tick(pipe: Pipeline, tenant: Tenant) -> str:  # noqa: F811
    return run_pass(
        pipe.db.sync, user_id=tenant.user_id, now=pipe.clock.now(), graph=pipe.deps.graph
    )


def records(pipe: Pipeline, tenant: Tenant, *types: str) -> list[tuple[Any, ...]]:  # noqa: F811
    """(type, status, closed) of every v1 record, oldest first."""
    rows = owner_rows(
        pipe.db,
        "SELECT need_type, status, closed_at IS NOT NULL FROM need_predictions"
        " WHERE user_id = :u AND detector = 'v1' ORDER BY created_at, id",
        u=tenant.user_id,
    )
    return [tuple(r) for r in rows if not types or r[0] in types]


def needs(pipe: Pipeline, tenant: Tenant) -> list[NeedPrediction]:  # noqa: F811
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        return open_needs(session, pipe.clock.now())


def team_plan(pipe: Pipeline, tenant: Tenant, script: Script) -> UUID:  # noqa: F811
    """A plan that says Sara and Bilal both work on StudySync."""
    draft = plan_draft()
    draft["entities"][2] = entity("e3", "Bilal Raza", "person", BOTH_LINE, email=BILAL_EMAIL)
    draft["claims"].append(claim("e3", "works_on", BOTH_LINE, object="e1"))
    draft["commitments"] = []
    script.on("StudySync Plan", draft)
    return upload(pipe, tenant, TEAM_PLAN, "StudySync plan.txt")


def owner_update(pipe: Pipeline, sql: str, **params: Any) -> None:
    with pipe.db.owner.begin() as conn:
        conn.execute(text(sql), params)


def rewrite_versions(pipe: Pipeline, sql: str, **params: Any) -> None:
    """Change stored fact versions, which are append-only for everyone (migration 0009)."""
    with pipe.db.owner.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(sql), params)


INFORMAL = "UPDATE fact_versions SET source_authority = 'direct_participant' WHERE user_id = :u"


# --- meeting_prep_due --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "status"),
    [
        (24 * HOUR + MINUTE, None),
        (24 * HOUR, NeedStatus.DETECTED),
        (MINUTE, NeedStatus.DETECTED),
        (timedelta(0), None),  # it has started
    ],
)
def test_a_meeting_with_someone_else_needs_preparation_within_24_hours(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    before: timedelta,
    status: NeedStatus | None,
) -> None:
    event_id = add_meeting(pipe, tenant)
    got = found(pipe, tenant, NeedType.MEETING_PREP_DUE, MEETING - before)
    if status is None:
        assert got == []
        return
    [need] = got
    assert need.status is status
    assert need.finding.subjects[0].id == event_id and need.finding.valid_until == MEETING
    assert need.reasons[:3] == ("NO_BRIEF_VIEWED", "NO_BRIEF", "HAS_OTHER_PARTICIPANT")
    # base 0.9 × the calendar's 0.95 × an address on the invitation, 0.95
    assert need.scored.need_confidence == pytest.approx(0.9 * 0.95 * 0.95)


def test_who_attends_and_what_it_is_about_decide(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    """At least one other participant or a linked project; the same with Neo4j on and off."""
    team_plan(pipe, tenant, script)
    alone = add_meeting(pipe, tenant, title="Focus time", attendees=())
    named = add_meeting(pipe, tenant, title="StudySync planning", attendees=())
    team = add_meeting(pipe, tenant, title="Weekly catch-up")
    got = {
        n.finding.subjects[0].id: n
        for n in found(pipe, tenant, NeedType.MEETING_PREP_DUE, MEETING - HOUR)
    }
    assert set(got) == {named, team} and alone not in got
    # Only its title names the project (0.6): uncertain, an insight at most.
    assert got[named].status is NeedStatus.UNCERTAIN
    assert got[named].scored.entity_confidence == 0.6
    # Sara and Bilal both work on StudySync, so the graph links the project to their meeting.
    [project] = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = 'StudySync'",
        u=tenant.user_id,
    )
    assert got[team].status is NeedStatus.DETECTED
    assert [(s.kind, s.id) for s in got[team].finding.subjects] == [
        (SubjectKind.CALENDAR_EVENT, team),
        (SubjectKind.PROJECT, project[0]),
    ]


def test_with_neo4j_down_the_needs_are_the_same(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    add_meeting(plain, tenant)
    [off] = found(plain, tenant, NeedType.MEETING_PREP_DUE, MEETING - HOUR)
    down = unreachable_graph()
    try:
        plain.use_graph(down)
        [got] = found(plain, tenant, NeedType.MEETING_PREP_DUE, MEETING - HOUR)
    finally:
        down.close()
    assert (got.scored, got.reasons) == (off.scored, off.reasons)


def test_background_briefs_follow_the_detected_needs(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
    model: Model,  # noqa: F811
) -> None:
    """REQ-4.12-01 through v1 (the TC-4.12 case with v0 is in test_briefs.py): a brief is made
    ahead for each meeting whose need is detected, and a viewed brief ends the need."""
    script.on("StudySync Plan", plan_draft())
    upload(pipe, tenant, PLAN, "StudySync plan.txt")
    due = add_meeting(pipe, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    add_meeting(pipe, tenant, title="Focus time", attendees=())
    add_meeting(pipe, tenant, start="2026-01-07T09:00:00Z", end="2026-01-07T10:00:00Z")
    detection = Detection("v1", pipe.deps.graph)

    def pregenerate() -> list[UUID]:
        return pregenerate_due(
            pipe.db.sync,
            gateway_for(pipe, model),
            pipe.clock,
            user_id=tenant.user_id,
            detection=detection,
        )

    [brief_id] = pregenerate()
    row = owner_rows(
        pipe.db, "SELECT calendar_event_id, trigger FROM meeting_briefs WHERE id = :b", b=brief_id
    )[0]
    assert tuple(row) == (due, "background")
    assert pregenerate() == []  # a live brief is not made again

    # Ready but not opened: still a need, and its card is the brief at T-2 h.
    assert found(pipe, tenant, NeedType.MEETING_PREP_DUE)[0].card is None
    at = datetime(2026, 1, 6, 6, 0, tzinfo=UTC)
    [ready] = [
        n
        for n in found(pipe, tenant, NeedType.MEETING_PREP_DUE, at)
        if n.finding.subjects[0].id == due
    ]
    assert "BRIEF_READY" in ready.reasons
    assert ready.card is not None and ready.card.action_href == f"/briefs/{brief_id}"
    owner_update(
        pipe,
        "UPDATE meeting_briefs SET status = 'viewed', viewed_at = generated_at WHERE id = :b",
        b=brief_id,
    )
    assert due not in {
        n.finding.subjects[0].id for n in found(pipe, tenant, NeedType.MEETING_PREP_DUE, at)
    }


# --- contradiction_detected --------------------------------------------------------------------


def disagree(
    pipe: Pipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
    kind: str = "personal",
) -> None:
    """Two notes of equal standing name different topics for StudySync's demo."""
    for marker, topic in (("Note A", "Offline mode"), ("Note B", "Study groups")):
        line = f"{marker}: the StudySync demo topic is {topic}."
        script.on(
            marker,
            {
                "document_kind": kind,
                "entities": [entity("e1", "StudySync", "project", line)],
                "claims": [claim("e1", "topic_of", line, qualifier="demo", value=topic)],
            },
        )
        upload(pipe, tenant, line, f"{marker}.txt")
        pipe.clock.advance(MINUTE)


def test_a_contradiction_matters_when_an_upcoming_event_depends_on_it(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    team_plan(pipe, tenant, script)
    disagree(pipe, tenant, script)
    kind = NeedType.CONTRADICTION_DETECTED
    assert found(pipe, tenant, kind) == []  # nothing ahead depends on it
    # Their project, through the people who come: read from the graph.
    event_id = add_meeting(
        pipe,
        tenant,
        title="Weekly catch-up",
        start="2026-01-12T12:00:00Z",
        end="2026-01-12T13:00:00Z",
    )
    start = datetime(2026, 1, 12, 12, 0, tzinfo=UTC)
    assert found(pipe, tenant, kind, start - timedelta(days=7, minutes=1)) == []
    [need] = found(pipe, tenant, kind, start - timedelta(days=7))
    assert need.status is NeedStatus.DETECTED
    assert need.finding.subjects[1].id == event_id and need.finding.valid_until == start
    assert need.support.origins == 2 and len(need.finding.signals) == 2
    assert need.scored.entity_confidence == 0.85  # shared by two participants


def test_two_values_from_one_source_are_no_contradiction_need(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    """TC-4.15-05 (need part) on stored evidence: both notes turn out to be summaries of one
    source (the same origin), so they are one signal."""
    disagree(plain, tenant, script, kind="participant")
    add_meeting(plain, tenant)
    rewrite_versions(plain, INFORMAL, u=tenant.user_id)
    kind = NeedType.CONTRADICTION_DETECTED
    [two] = found(plain, tenant, kind)
    assert "INDEPENDENT_SIGNALS" in two.reasons and two.support.origins == 2
    assert two.status is NeedStatus.UNCERTAIN  # the title alone links the project (0.6)
    owner_update(
        plain,
        "UPDATE evidence SET origin_fingerprint = 'one-email' WHERE user_id = :u",
        u=tenant.user_id,
    )
    [one] = found(plain, tenant, kind)
    assert one.support.origins == 1 and one.status is NeedStatus.NO_NEED
    assert "NOT_INDEPENDENT" in one.reasons


# --- deadlines and commitments -----------------------------------------------------------------


def with_plan(pipe: Pipeline, tenant: Tenant, script: Script) -> UUID:  # noqa: F811
    script.on("StudySync Plan", plan_draft())
    return upload(pipe, tenant, PLAN, "StudySync plan.txt")


def revise(pipe: Pipeline, tenant: Tenant, script: Script, item_id: UUID) -> None:  # noqa: F811
    """A new version of the plan moves the deadline from Friday 9 to Monday 12 January."""
    pipe.clock.advance(MINUTE)
    line = DEADLINE_LINE.replace("Friday 9", "Monday 12")
    script.on("Monday 12 January", plan_draft(line, "Monday 12 January 2026"))
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        PLAN_V2.encode(),
        "StudySync plan.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()


def test_a_deadline_is_at_risk_within_72_hours(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    with_plan(plain, tenant, script)
    end = datetime(2026, 1, 9, 19, 0, tzinfo=UTC)  # the end of Friday in Karachi
    kind = NeedType.DEADLINE_AT_RISK
    assert found(plain, tenant, kind, end - 72 * HOUR - MINUTE) == []
    [need] = found(plain, tenant, kind, end - 72 * HOUR)
    assert need.status is NeedStatus.DETECTED and need.finding.valid_until == end
    assert "AUTHORITATIVE_SIGNAL" in need.reasons
    assert found(plain, tenant, kind, end) == []
    # "Suggest now" looks 14 days ahead and says so.
    [ahead] = found(plain, tenant, kind, end - timedelta(days=14), requested=True)
    assert "BEYOND_LEAD_WINDOW" in ahead.reasons
    assert found(plain, tenant, kind, end - timedelta(days=14, minutes=1), requested=True) == []

    # One informal source is not enough (REQ-4.15-04); its subject in doubt lowers confidence.
    rewrite_versions(plain, INFORMAL, u=tenant.user_id)
    [weak] = found(plain, tenant, kind, end - HOUR)
    assert weak.status is NeedStatus.NO_NEED and "NOT_INDEPENDENT" in weak.reasons


def test_a_moved_deadlines_card_states_only_the_new_date(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    """The card is filled from the current version alone: "moved to" the new date, never the
    superseded one, and every field cites only the current version."""
    item_id = with_plan(plain, tenant, script)
    revise(plain, tenant, script, item_id)
    [need] = found(plain, tenant, NeedType.DEADLINE_CHANGED)
    current = need.finding.signals[0].ref
    with tenant_transaction(plain.db.app, tenant.user_id) as session:
        packed = need_of(session, need, plain.clock.now(), "Asia/Karachi", generator_config())
    assert packed is not None
    assert [e.ref for e in packed.need.evidence] == [current]
    drafts = generate(packed.package)
    assert drafts
    for d in drafts:
        title = next(f.text for f in d.fields if f.name == "title")
        assert "moved to" in title and "12 January" in title, title
        for f in d.fields:
            assert "Friday 9" not in f.text and "9 January" not in f.text, f.text


@pytest.mark.parametrize(("predicate", "need"), [("event_time", True), ("event_location", False)])
def test_a_moved_exam_or_review_date_is_a_changed_deadline_too(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
    predicate: str,
    need: bool,
) -> None:
    """The dated predicates a brief lists as deadlines: a moved ``event_time`` counts; a
    predicate that holds no date never does."""
    kind = NeedType.DEADLINE_CHANGED
    item_id = with_plan(plain, tenant, script)
    revise(plain, tenant, script, item_id)
    assert len(found(plain, tenant, kind)) == 1
    rewrite_versions(
        plain,
        "UPDATE facts SET predicate = :p WHERE user_id = :u AND predicate = 'has_deadline'",
        p=predicate,
        u=tenant.user_id,
    )
    got = found(plain, tenant, kind)
    assert len(got) == (1 if need else 0)
    if need:
        assert got[0].status is NeedStatus.DETECTED and got[0].finding.margin == 3


@pytest.mark.parametrize(
    ("previous", "moved"),
    [("2026-01-12", None), ("2026-01-11", 1), ("2026-01-13", -1), ("2026-01-02", 10)],
)
def test_a_deadline_that_moved_by_a_day_or_more_is_a_need(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
    previous: str,
    moved: int | None,
) -> None:
    kind = NeedType.DEADLINE_CHANGED
    item_id = with_plan(plain, tenant, script)
    assert found(plain, tenant, kind) == []
    revise(plain, tenant, script, item_id)
    [need] = found(plain, tenant, kind)
    assert need.finding.margin == 3 and need.status is NeedStatus.DETECTED
    # Only the current version is evidence; what changed is the need's state.
    assert [(s.kind, s.history) for s in need.finding.signals] == [("fact_version", False)]
    assert owner_rows(
        plain.db,
        "SELECT superseded_by_version_id FROM fact_versions WHERE id = ANY(:ids)",
        ids=[s.ref for s in need.finding.signals],
    ) == [(None,)]
    state = need.finding.state
    assert (state["previous_date"], state["date"], state["moved_days"]) == (
        "2026-01-09",
        "2026-01-12",
        3,
    )
    assert state["previous"] != state["version"]

    # The same change with another earlier value (versions are append-only for the app).
    rewrite_versions(
        plain,
        "UPDATE fact_versions SET value = jsonb_set(value, '{value}', to_jsonb(CAST(:p AS text)))"
        " WHERE user_id = :u AND superseded_by_version_id IS NOT NULL"
        " AND value ->> 'type' = 'temporal'",
        p=previous,
        u=tenant.user_id,
    )
    got = found(plain, tenant, kind)
    assert [n.finding.margin for n in got] == ([] if moved is None else [moved])
    if moved is None:
        return
    assert got[0].status is NeedStatus.DETECTED
    assert got[0].reasons[0] == ("DEADLINE_MOVED_LATER" if moved > 0 else "DEADLINE_MOVED_EARLIER")
    # It holds for a week after the change...
    [change] = owner_rows(
        plain.db,
        "SELECT created_at FROM fact_versions WHERE id = :v",
        v=got[0].finding.signals[0].ref,
    )
    week = change[0] + timedelta(days=7)
    assert got[0].finding.valid_until == week
    assert len(found(plain, tenant, kind, week - MINUTE)) == 1
    assert found(plain, tenant, kind, week) == []
    # ...or until the deadline itself, when that is sooner (12 January, the end of the day).
    rewrite_versions(
        plain,
        "UPDATE fact_versions SET created_at = created_at + interval '3 days' WHERE id = :v",
        v=got[0].finding.signals[0].ref,
    )
    end = datetime(2026, 1, 12, 19, 0, tzinfo=UTC)
    [later] = found(plain, tenant, kind, end - MINUTE)
    assert later.finding.valid_until == end
    assert found(plain, tenant, kind, end) == []
    # Not from an authoritative source: no need.
    rewrite_versions(plain, INFORMAL, u=tenant.user_id)
    assert found(plain, tenant, kind) == []


def test_the_users_own_confirmed_commitment_is_due_within_48_hours(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    with_plan(plain, tenant, script)
    kind = NeedType.COMMITMENT_DUE
    end = datetime(2026, 1, 8, 19, 0, tzinfo=UTC)
    assert found(plain, tenant, kind, end - HOUR) == []  # proposed only
    with sign_in(plain, tenant) as client:
        queue = client.get("/api/v1/memory/confirmations").json()
        proposal = next(q for q in queue if q["kind"] == "commitment")["proposal_id"]
        assert client.post(f"/api/v1/memory/confirmations/{proposal}/confirm").status_code == 200
        assert found(plain, tenant, kind, end - HOUR) == []  # Bilal's, not the user's
        [commitment] = client.get("/api/v1/commitments").json()
        client.post(f"/api/v1/commitments/{commitment['id']}/confirm", json={"owner_is_me": True})
    assert found(plain, tenant, kind, end - 48 * HOUR - MINUTE) == []
    [need] = found(plain, tenant, kind, end - 48 * HOUR)
    assert need.status is NeedStatus.DETECTED
    assert need.finding.subjects[0].kind is SubjectKind.COMMITMENT
    assert need.scored.entity_confidence == 1.0  # the user said it is theirs
    owner_update(
        plain, "UPDATE commitments SET status = 'done' WHERE user_id = :u", u=tenant.user_id
    )
    [done] = found(plain, tenant, kind, end - HOUR)
    assert done.status is NeedStatus.NO_NEED and done.reasons[0] == "TARGET_NOT_CURRENT"


# --- catchup_due -------------------------------------------------------------------------------


def app_session(pipe: Pipeline, tenant: Tenant, start: datetime, last_seen: datetime) -> UUID:  # noqa: F811
    session_id = uuid7(start)
    owner_update(
        pipe,
        "INSERT INTO sessions (id, user_id, token_hash, created_at, last_seen_at, expires_at)"
        " VALUES (:i, :u, :h, :s, :l, CAST(:s AS timestamptz) + interval '30 days')",
        i=session_id,
        u=tenant.user_id,
        h=session_id.hex,
        s=start,
        l=last_seen,
    )
    return session_id


def test_returning_after_three_days_is_recorded_when_something_changed(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    kind, start = NeedType.CATCHUP_DUE, plain.clock.now()
    app_session(plain, tenant, start - timedelta(hours=2), start - HOUR)
    back = start - HOUR + timedelta(days=3)
    app_session(plain, tenant, back, back)
    assert found(plain, tenant, kind, back) == []  # no permitted source: nothing to catch up on
    with_plan(plain, tenant, script)
    [need] = found(plain, tenant, kind, back)
    assert need.status is NeedStatus.DETECTED and need.finding.margin == pytest.approx(3)
    assert need.card is None  # detected and recorded only (D-01)
    assert [s.kind for s in need.finding.subjects] == [SubjectKind.SOURCE]
    assert need.finding.subjects[0].id == upload_source(plain, tenant)
    assert need.finding.reasons == ["RETURNED_AFTER_ABSENCE", "SOURCES_CHANGED"]
    assert need.finding.state["changes"] == 1 and "template" not in need.finding.state
    # It holds for a day.
    assert len(found(plain, tenant, kind, back + 24 * HOUR - MINUTE)) == 1
    assert found(plain, tenant, kind, back + 24 * HOUR) == []


def test_a_quiet_absence_is_still_a_catch_up_that_says_nothing_important_changed(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    """REQ-4.19-02: due on the first session after 3 days away, whether or not anything changed;
    with no change it says "Nothing important changed" rather than pad."""
    kind, start = NeedType.CATCHUP_DUE, plain.clock.now()
    with_plan(plain, tenant, script)  # the upload is older than the checkpoint
    app_session(plain, tenant, start + HOUR, start + 2 * HOUR)
    back = start + 2 * HOUR + timedelta(days=3)
    app_session(plain, tenant, back, back)
    [need] = found(plain, tenant, kind, back)
    assert need.status is NeedStatus.DETECTED and need.card is None
    assert need.finding.reasons == ["RETURNED_AFTER_ABSENCE", "NOTHING_IMPORTANT_CHANGED"]
    assert need.finding.state["changes"] == 0
    assert need.finding.state["template"] == "catchup_shell"  # "Nothing important changed."
    assert need.finding.state["template_version"] == "template-replies-v1"
    assert [s.id for s in need.finding.subjects] == [upload_source(plain, tenant)]
    # Nothing from a source deleted during the gap: with no other source, no catch-up.
    owner_update(
        plain, "UPDATE source_items SET status = 'deleted' WHERE user_id = :u", u=tenant.user_id
    )
    assert found(plain, tenant, kind, back) == []


def test_the_catch_up_is_due_once_three_days_pass_ready_for_the_first_session_back(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    """REQ-4.19-02: due after 3 days without a session, before the user is back, and renewed
    for each 24-hour window while they stay away."""
    kind, start = NeedType.CATCHUP_DUE, plain.clock.now()
    with_plan(plain, tenant, script)
    last = app_session(plain, tenant, start + HOUR, start + 2 * HOUR)
    left = start + 2 * HOUR
    assert found(plain, tenant, kind, left + timedelta(days=3) - MINUTE) == []
    [need] = found(plain, tenant, kind, left + timedelta(days=3, hours=12))
    assert need.status is NeedStatus.DETECTED and need.card is None
    assert need.finding.reasons == ["AWAY_3_DAYS", "NOTHING_IMPORTANT_CHANGED"]
    assert need.finding.state["last_session"] == str(last)
    assert need.finding.valid_until == left + timedelta(days=4)
    assert need.finding.margin == pytest.approx(3)
    # Still away a day later: the next window's need.
    [later] = found(plain, tenant, kind, left + timedelta(days=4, hours=1))
    assert later.finding.topic_key != need.finding.topic_key
    assert later.finding.valid_until == left + timedelta(days=5)


def test_a_shorter_absence_is_no_catch_up(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    start = plain.clock.now()
    app_session(plain, tenant, start - HOUR, start - MINUTE)
    with_plan(plain, tenant, script)
    back = start + timedelta(days=3) - 2 * MINUTE
    app_session(plain, tenant, back, back)
    assert found(plain, tenant, NeedType.CATCHUP_DUE, back) == []


# --- records, lifecycle and triggers -------------------------------------------------------------


def test_ticks_record_a_need_once_and_close_it(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    add_meeting(pipe, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    # The calendar change itself was the trigger, before any tick.
    assert "need_detector" in pipe.ran
    assert records(pipe, tenant) == [("meeting_prep_due", "detected", False)]
    [need] = needs(pipe, tenant)
    assert need.need_type is NeedType.MEETING_PREP_DUE and need.status is NeedStatus.DETECTED
    assert need.valid_until == datetime(2026, 1, 6, 8, 0, tzinfo=UTC)
    assert len(need.evidence_ids) == 1 and need.config_version.startswith("needs-")
    [event] = owner_rows(
        pipe.db,
        "SELECT payload FROM outbox_events WHERE user_id = :u AND event_type = 'need.detected'",
        u=tenant.user_id,
    )
    assert event[0] == {
        "need_id": str(need.need_id),
        "need_type": "meeting_prep_due",
        "status": "detected",
    }
    # Nothing new: no record and no run.
    pipe.clock.advance(HOUR)
    assert tick(pipe, tenant) == "unchanged"
    [runs] = owner_rows(
        pipe.db,
        "SELECT count(*) FROM agent_runs WHERE user_id = :u AND workflow = 'need_detection'",
        u=tenant.user_id,
    )
    assert runs[0] == 1

    # The meeting moves by an hour: a new need replaces the old one.
    owner_update(
        pipe,
        "UPDATE calendar_events SET start_at = start_at + interval '1 hour' WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert tick(pipe, tenant) == "detected_1"
    assert records(pipe, tenant) == [
        ("meeting_prep_due", "resolved", True),
        ("meeting_prep_due", "detected", False),
    ]
    # Cancelled: no need, with the reason.
    owner_update(
        pipe,
        "UPDATE calendar_events SET status = 'cancelled' WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert tick(pipe, tenant) == "no_need_1"
    assert needs(pipe, tenant) == []


def test_a_need_past_its_validity_expires(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    add_meeting(pipe, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    pipe.clock.advance(timedelta(days=1))
    assert needs(pipe, tenant) == []  # not offered even before the tick
    assert tick(pipe, tenant) == "closed"
    assert records(pipe, tenant) == [("meeting_prep_due", "expired", True)]


def test_a_changed_deadline_is_detected_from_its_own_events(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    item_id = with_plan(plain, tenant, script)
    assert records(plain, tenant) == []  # Friday is more than 72 h away
    revise(plain, tenant, script, item_id)
    assert records(plain, tenant) == [("deadline_changed", "detected", False)]

    # Deleting the document withdraws the record and leaves nothing pointing at it (E12).
    request_document_deletion(plain.db.app, plain.ctx(tenant), item_id, now=plain.clock.now())
    plain.drain()
    assert owner_rows(
        plain.db,
        "SELECT status, evidence, closed_at IS NOT NULL FROM need_predictions WHERE user_id = :u",
        u=tenant.user_id,
    ) == [("withdrawn", [], True)]


def test_the_scheduled_job_runs_the_detector_only_when_v1_is_selected(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    plain.deps = dataclasses.replace(plain.deps, need_detector="v0")
    add_meeting(plain, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    assert "need_detector" not in plain.ran and records(plain, tenant) == []
    config = schedules()
    with tenant_transaction(plain.db.sync, tenant.user_id) as session:
        provision_user(session, config, user_id=tenant.user_id, now=plain.clock.now())

    def run(detection: Detection) -> str:
        plain.clock.advance(MINUTE)
        with tenant_transaction(plain.db.sync, tenant.user_id) as session:
            run_id = request_run_now(
                session,
                config,
                user_id=tenant.user_id,
                kind="need_detection",
                now=plain.clock.now(),
            )
        status = execute_run(
            plain.db.sync,
            default_registry(detection),
            plain.clock,
            config,
            user_id=tenant.user_id,
            run_id=run_id,
        )
        assert status == "succeeded"
        [row] = owner_rows(
            plain.db, "SELECT outcome FROM scheduled_job_runs WHERE id = :r", r=run_id
        )
        return str(row[0])

    assert run(Detection()) == "detector_v0" and records(plain, tenant) == []
    assert run(Detection("v1")) == "detected_1"
    assert run(Detection("v1")) == "unchanged"


# --- "Suggest now" and the card on v1 ------------------------------------------------------------


def test_suggest_now_on_v1_shows_the_card_and_records_every_need(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    with_plan(plain, tenant, script)
    with sign_in(plain, tenant, need_detector="v1") as client:
        assert current(client) == {"suggestion": None, "reason": "nothing_due"}
        card = suggest_now(client)["suggestion"]
        assert card["rule"] == "deadline_at_risk" and card["requested"]
        assert [s[:5] for s in stages(plain, tenant)] == [
            ("deadline_at_risk", "eligible", None, "deliver_now", "shown")
        ]
        [need] = needs(plain, tenant)
        assert "BEYOND_LEAD_WINDOW" in need.reason_codes
        # An hourly tick does not look that far, so it leaves the need open...
        assert tick(plain, tenant) == "unchanged"
        # ...until its window opens and it is due in its own right.
        plain.clock.advance(timedelta(hours=48))
        assert tick(plain, tenant) == "detected_1"
        [due] = needs(plain, tenant)
        assert due.need_id != need.need_id and "BEYOND_LEAD_WINDOW" not in due.reason_codes

        # "Don't suggest this" blocks the topic: no need from then on (REQ-4.15-02).
        assert feedback(client, card["id"], "dismiss").status_code == 200
        assert tick(plain, tenant) == "no_need_1"
        assert needs(plain, tenant) == []


def test_a_v1_meeting_card_still_holds_when_it_is_listed(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    """A meeting v1 found from its participants alone, with no document to link it (which v0's
    rule needs), is re-derived by v1 when it is revalidated, so listing it keeps it shown
    (MVP3 M3-26: v0's rule withdrew it as resolved)."""
    add_meeting(plain, tenant, title="Weekly catch-up")
    v1 = {"need_detector": "v1", "suggestion_generator": "v1"}
    with sign_in(plain, tenant, **v1) as client:
        card = suggest_now(client)["suggestion"]
        assert card is not None and card["rule"] == "meeting_prep_due"
        listed = client.get("/api/v1/suggestions")
        assert listed.status_code == 200, listed.text
        [again] = [s for s in listed.json() if s["id"] == card["id"]]
        assert (again["status"], again["status_reason"]) == ("shown", None)
        assert current(client)["suggestion"]["id"] == card["id"]


def test_a_source_kept_out_of_suggestions_gives_no_need(
    plain: GraphPipeline,
    tenant: Tenant,  # noqa: F811
    script: Script,  # noqa: F811
) -> None:
    with_plan(plain, tenant, script)
    with sign_in(plain, tenant, need_detector="v1") as client:
        source = upload_source(plain, tenant)
        denied = client.post(f"/api/v1/sources/{source}/permissions/proactive/deny")
        assert denied.status_code in (200, 204), denied.text
        assert suggest_now(client)["suggestion"] is None
    [row] = owner_rows(
        plain.db,
        "SELECT status, reason_codes[1], evidence FROM need_predictions WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert tuple(row) == ("no_need", "SOURCE_NOT_PERMITTED", [])


def test_v1_never_sees_another_users_data(
    pipe: GraphPipeline,
    tenant: Tenant,  # noqa: F811
) -> None:
    add_meeting(pipe, tenant)
    other = make_tenant(pipe.db.app, pipe.clock.now(), label="other")
    assert found(pipe, other, NeedType.MEETING_PREP_DUE, MEETING - HOUR) == []
    assert tick(pipe, other) == "unchanged" and records(pipe, other) == []
