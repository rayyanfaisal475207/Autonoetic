"""MVP2 8 done-when: meeting briefs (SRS REQ-4.12-01 to REQ-4.12-17; TC-4.12-01 to TC-4.12-06,
TC-4.7-07, TC-SEC-03 on the brief routes).

Every item carries evidence (schema-enforced and checked in the database), no item comes from a
source that may not be used for planning, a complete brief works with Calendar and uploads only,
and no person is summarised beyond the roles the evidence gives. The model is the scripted brief
model (``autonoetic.briefs.scripted``): no real model is called.

Times: the tenant is in Asia/Karachi (UTC+5); the clock starts on Monday 5 January 2026, 09:00
UTC. The meeting is on Tuesday 6 January at 09:00 UTC.
"""

import dataclasses
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.connectors import (
    ItemKind,
    ParticipantObservation,
    ParticipantRole,
    Provider,
    SourceItemEnvelope,
)
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.agents.limits import RunMode
from autonoetic.api.app import create_app
from autonoetic.briefs.from_slots import unknown_evidence
from autonoetic.briefs.pipeline import prepare_brief
from autonoetic.briefs.scripted import INVENTED, INVENTED_REF, ScriptedBriefModel
from autonoetic.briefs.triggers import BriefSchedule, pregenerate_due
from autonoetic.calendar.sink import CalendarSink
from autonoetic.config import Settings
from autonoetic.config.settings import RateLimitSetting
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.suggestions.detector import detect
from tests.integration.helpers import PASSWORD, Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

SARA_EMAIL, BILAL_EMAIL = "sara.ahmed@example.edu", "bilal.raza@example.edu"
STATUS_LINE = "StudySync status: on track."
DEADLINE_LINE = "The StudySync go-live deadline is Friday 9 January 2026."
SARA_LINE = f"Sara Ahmed ({SARA_EMAIL}) works on StudySync."
BILAL_LINE = f"Bilal Raza ({BILAL_EMAIL}) will send the test report by Thursday 8 January 2026."
PLAN = f"StudySync Plan\n\n{STATUS_LINE}\n\n{DEADLINE_LINE}\n\n{SARA_LINE}\n\n{BILAL_LINE}"
PLAN_V2 = PLAN.replace("Friday 9 January", "Monday 12 January")


def plan_draft(
    deadline_line: str = DEADLINE_LINE, date: str = "Friday 9 January 2026"
) -> dict[str, Any]:
    iso = {
        "Friday 9 January 2026": "2026-01-09",
        "Monday 12 January 2026": "2026-01-12",
        "Wednesday 14 January 2026": "2026-01-14",
    }[date]
    return {
        "document_kind": "official",
        "entities": [
            entity("e1", "StudySync", "project", STATUS_LINE),
            entity("e2", "Sara Ahmed", "person", SARA_LINE, email=SARA_EMAIL),
            entity("e3", "Bilal Raza", "person", BILAL_LINE, email=BILAL_EMAIL),
        ],
        "claims": [
            claim("e1", "project_status", STATUS_LINE, value="on track"),
            claim(
                "e1",
                "has_deadline",
                deadline_line,
                qualifier="go-live",
                date_text=date,
                date_iso=iso,
            ),
            claim("e2", "works_on", SARA_LINE, object="e1"),
        ],
        "commitments": [
            {
                "description": "Send the test report",
                "owner": "e3",
                "due_text": "Thursday 8 January 2026",
                "chunk": "C1",
                "quote": BILAL_LINE,
                "confidence": 0.9,
                "owner_confidence": 0.9,
            }
        ],
        "goals": [],
    }


def add_meeting(
    pipe: Pipeline,
    tenant: Tenant,
    title: str = "StudySync review",
    start: str = "2026-01-06T09:00:00Z",
    end: str = "2026-01-06T10:00:00Z",
    attendees: tuple[tuple[str, str], ...] = (
        (SARA_EMAIL, "Sara Ahmed"),
        (BILAL_EMAIL, "Bilal Raza"),
    ),
) -> UUID:
    """A Calendar event with attendees, through the real sink (as a sync writes it)."""
    now = pipe.clock.now()
    sink = CalendarSink(
        user_id=tenant.user_id,
        source_id=tenant.source_id,
        data_class="synthetic",
        sensitivity="normal",
        default_tz="Asia/Karachi",
        window_start=now - timedelta(days=30),
        now=now,
    )
    event_id = f"ev-{uuid7(now).hex[:12]}"
    envelope = SourceItemEnvelope(
        provider=Provider.GOOGLE_CALENDAR,
        provider_item_id=event_id,
        item_kind=ItemKind.CALENDAR_EVENT,
        provider_version="1",
        structured={
            "id": event_id,
            "status": "confirmed",
            "summary": title,
            "start": {"dateTime": start},
            "end": {"dateTime": end},
            "updated": now.isoformat(),
        },
        participants=[
            ParticipantObservation(
                role=ParticipantRole.ORGANIZER, email=tenant.email, is_self=True
            ),
            *(
                ParticipantObservation(role=ParticipantRole.ATTENDEE, email=e, display_name=n)
                for e, n in attendees
            ),
        ],
        origin_fingerprint=f"gcal:{event_id}",
    )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert sink(session, envelope)
    pipe.drain()
    rows = owner_rows(
        pipe.db,
        "SELECT id FROM calendar_events WHERE provider_event_id = :p AND user_id = :u",
        p=event_id,
        u=tenant.user_id,
    )
    return UUID(str(rows[0][0]))


def with_plan(pipe: Pipeline, tenant: Tenant, script: Script, *, revised: bool = True) -> UUID:
    script.on("StudySync Plan", plan_draft())
    item_id = upload(pipe, tenant, PLAN, "StudySync plan.txt")
    if revised:
        pipe.clock.advance(timedelta(hours=1))
        script.on(
            "Monday 12 January",
            plan_draft(DEADLINE_LINE.replace("Friday 9", "Monday 12"), "Monday 12 January 2026"),
        )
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
    return item_id


class Model:
    """The brief route's scripted model, swappable per test."""

    def __init__(self) -> None:
        self.current = ScriptedBriefModel()

    def __call__(self, model: str, messages: Any, schema: Any) -> str | None:
        return self.current(model, messages, schema)


@pytest.fixture
def model() -> Model:
    return Model()


def gateway_for(pipe: Pipeline, model: Model) -> LlmGateway:
    return LlmGateway(
        adapters={"stub": StubAdapter(responder=model)}, routes=DEFAULT_ROUTES, clock=pipe.clock
    )


def sign_in(pipe: Pipeline, tenant: Tenant, model: Model, **settings: Any) -> TestClient:
    app = create_app(
        settings=Settings(environment="test", **settings),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
        brief_gateway=gateway_for(pipe, model),
    )
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert response.status_code == 204
    return client


@pytest.fixture
def client(
    pipe: Pipeline, tenant: Tenant, model: Model, request: pytest.FixtureRequest
) -> Iterator[TestClient]:
    # ``@pytest.mark.brief_prompt("meeting-brief-v1")`` signs in with that brief prompt
    # (AUTONOETIC_BRIEF_PROMPT_VERSION); without it, the default (brief v2).
    marker = request.node.get_closest_marker("brief_prompt")
    settings = {"brief_prompt_version": marker.args[0]} if marker else {}
    with sign_in(pipe, tenant, model, **settings) as c:
        yield c


_keys = iter(range(1, 10_000))


def prepare(client: TestClient, **body: Any) -> Any:
    return client.post(
        "/api/v1/briefs",
        json={k: str(v) for k, v in body.items()},
        headers={"Idempotency-Key": f"prepare-{next(_keys)}"},
    )


def brief_items(pipe: Pipeline, brief_id: str) -> list[tuple[Any, ...]]:
    """Each stored item: section, payload, and how many evidence rows it has."""
    return owner_rows(
        pipe.db,
        "SELECT i.section, i.payload, (SELECT count(*) FROM brief_item_evidence e"
        " WHERE e.brief_item_id = i.id) FROM brief_items i WHERE i.brief_id = :b"
        " ORDER BY i.section, i.ordinal",
        b=brief_id,
    )


def cited_sources(pipe: Pipeline, brief_id: str) -> set[str]:
    rows = owner_rows(
        pipe.db,
        "SELECT DISTINCT s.source_type FROM brief_item_evidence e"
        " JOIN source_items i ON i.id = e.source_item_id JOIN sources s ON s.id = i.source_id"
        " WHERE e.brief_id = :b",
        b=brief_id,
    )
    return {r[0] for r in rows}


def set_planning(pipe: Pipeline, tenant: Tenant, source_type: str, allowed: bool) -> None:
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO source_permissions (source_id, purpose, user_id, allowed, updated_at)"
                " SELECT id, 'planning', user_id, :a, now() FROM sources"
                " WHERE user_id = :u AND source_type = :t"
                " ON CONFLICT (source_id, purpose) DO UPDATE SET allowed = :a"
            ),
            {"a": allowed, "u": tenant.user_id, "t": source_type},
        )


# --- a complete brief ----------------------------------------------------------------------------


def test_a_complete_brief_from_calendar_and_uploads_only(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, model: Model
) -> None:
    """TC-4.12-01 / TC-4.12-02: every section filled, every item cited, from Calendar and an
    upload only; Drive and Gmail are listed as not connected."""
    with_plan(pipe, tenant, script)
    pipe.clock.advance(timedelta(minutes=5))
    event_id = add_meeting(pipe, tenant)

    response = prepare(client, event_id=event_id)
    assert response.status_code == 201, response.text
    out = response.json()
    brief = out["brief"]
    assert brief["generation_mode"] == "model" and brief["status"] == "generated"
    assert out["title"] == "StudySync review"
    assert brief["calendar_event_id"] == str(event_id)

    # Participants: named by the calendar, described only by a cited relationship.
    people = {p["display_name"]: p for p in brief["participants"]}
    assert set(people) == {"Sara Ahmed", "Bilal Raza"}
    assert people["Sara Ahmed"]["role_context"] == "works on StudySync"
    assert people["Bilal Raza"]["role_context"] is None
    assert all(p["identity_confidence"] >= 0.9 for p in people.values())

    assert brief["project_state"]["summary"] == "StudySync: on track"
    assert [(d["subject"], d["due"]) for d in brief["deadlines"]] == [
        ("go-live deadline", "2026-01-12")
    ]
    changes = brief["changes_since_last"]
    assert [c["change_kind"] for c in changes] == ["fact_version", "document_version"]
    assert "Friday 9 January 2026 → Monday 12 January 2026" in changes[0]["description"]
    assert changes[0]["before_version_id"] and changes[0]["after_version_id"]
    assert [c["action"] for c in brief["commitments"]] == ["Send the test report"]
    assert brief["commitments"][0]["uncertain"] is False
    assert [d["why"] for d in brief["documents_to_review"]] == [
        "StudySync plan.txt: Version 2 arrived since the last meeting"
    ]
    assert brief["meeting_purpose"]["text"].startswith("Prepare for StudySync review")
    assert brief["talking_points"] and brief["narrative"]
    assert set(brief["slot_status"].values()) <= {"filled", "empty"}
    assert brief["slot_status"]["participants"] == "filled"

    # Drive and Gmail were not used, and the brief says so.
    missing = {(m["source_type"], m["reason"]) for m in brief["missing_access"]}
    assert missing == {("google_drive", "not_connected"), ("gmail", "not_connected")}

    # Every item carries evidence, in the API and in the database; all from Calendar or uploads.
    for section, payload, evidence_rows in brief_items(pipe, brief["brief_id"]):
        assert payload["evidence_ids"] and evidence_rows >= 1, section
    assert cited_sources(pipe, brief["brief_id"]) == {"gcal_calendar", "upload"}
    # Each citation opens in the evidence inspector.
    assert {c["kind"] for c in out["citations"]} == {"calendar_event", "fact_version", "chunk"}
    for citation in out["citations"]:
        opened = client.get(f"/api/v1/evidence/{citation['kind']}/{citation['evidence_id']}")
        assert opened.status_code == 200, opened.text

    # The run: an agent run of workflow meeting_brief, under the interactive limits.
    run = owner_rows(
        pipe.db,
        "SELECT r.workflow, r.status, r.trigger, r.limits, r.model_calls, t.trace"
        " FROM agent_runs r JOIN decision_traces t ON t.run_id = r.id WHERE r.id = :r",
        r=brief["agent_run_id"],
    )[0]
    assert run[:3] == ("meeting_brief", "succeeded", "user")
    assert run[3]["steps"] == 12 and run[3]["model_calls"] == 10
    assert run[4] == 1 and model.current.calls == 1
    assert run[5]["limits_used"]["steps"] <= 12
    assert run[5]["dropped_ineligible"] == 0

    # Opening it marks it viewed.
    again = client.get(f"/api/v1/briefs/{brief['brief_id']}")
    assert again.status_code == 200 and again.json()["brief"]["status"] == "viewed"


def test_a_fact_changed_twice_shows_its_net_change(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """REQ-4.12-07: a deadline moved twice since the last meeting is one change, from the first
    value to the last; the value in between, since left, is not in the brief."""
    item_id = with_plan(pipe, tenant, script)
    pipe.clock.advance(timedelta(hours=1))
    script.on(
        "Wednesday 14 January",
        plan_draft(DEADLINE_LINE.replace("Friday 9", "Wednesday 14"), "Wednesday 14 January 2026"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        PLAN.replace("Friday 9 January", "Wednesday 14 January").encode(),
        "StudySync plan.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    pipe.clock.advance(timedelta(minutes=5))
    response = prepare(client, event_id=add_meeting(pipe, tenant))
    assert response.status_code == 201, response.text
    facts = [
        c["description"]
        for c in response.json()["brief"]["changes_since_last"]
        if c["change_kind"] == "fact_version"
    ]
    assert facts == ["Go-live deadline changed: Friday 9 January 2026 → Wednesday 14 January 2026"]


@pytest.mark.brief_prompt("meeting-brief-v1")  # R8's own prompt, whose answers this checks
def test_no_free_form_person_summary_and_no_invented_citation(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, model: Model
) -> None:
    """REQ-4.12-11 / REQ-4.12-14: a model draft that describes a person beyond the evidence, or
    cites evidence the slots did not find, is retried once and then dropped: only the structured
    sections are kept."""
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    for behaviour in ("summary", "invent"):
        model.current = ScriptedBriefModel(behaviour)
        out = prepare(client, event_id=event_id).json()
        brief = out["brief"]
        assert brief["generation_mode"] == "structured_only", behaviour
        assert model.current.calls == 2  # the draft and one retry
        assert brief["narrative"] is None
        roles = {p["display_name"]: p["role_context"] for p in brief["participants"]}
        assert roles == {"Sara Ahmed": "works on StudySync", "Bilal Raza": None}
        assert str(INVENTED) not in {c["evidence_id"] for c in out["citations"]}
        assert all(
            "reliable" not in str(payload) and "overrun" not in str(payload)
            for _s, payload, _n in brief_items(pipe, brief["brief_id"])
        )
        run = owner_rows(
            pipe.db,
            "SELECT r.termination_reason, r.model_calls FROM agent_runs r WHERE r.id = :r",
            r=brief["agent_run_id"],
        )[0]
        assert run == ("GROUNDING_FAILED", 2)


def test_brief_v2_keeps_person_summaries_and_invented_citations_out(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, model: Model
) -> None:
    """REQ-4.12-11 / REQ-4.12-14 with the default prompt, brief v2 (wired into R8 2026-12-15):
    participants are never taken from the model's answer, so a person summary never reaches the
    brief; a citation the pack doesn't have reaches R8's grounding, which retries once and then
    keeps only the structured sections."""
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    model.current = ScriptedBriefModel("summary")
    out = prepare(client, event_id=event_id).json()
    brief = out["brief"]
    assert brief["generation_mode"] == "model" and model.current.calls == 1
    roles = {p["display_name"]: p["role_context"] for p in brief["participants"]}
    assert roles == {"Sara Ahmed": "works on StudySync", "Bilal Raza": None}
    assert all("reliable" not in str(p) for _s, p, _n in brief_items(pipe, brief["brief_id"]))
    config = owner_rows(
        pipe.db,
        "SELECT c.content->'prompt' FROM agent_runs r"
        " JOIN config_versions c ON c.id = r.config_version WHERE r.id = :r",
        r=brief["agent_run_id"],
    )
    assert config == [({"id": "brief", "version": "2", "route": "brief"},)]

    model.current = ScriptedBriefModel("invent")
    out = prepare(client, event_id=event_id).json()
    brief = out["brief"]
    assert brief["generation_mode"] == "structured_only"
    assert model.current.calls == 2  # the draft and one retry
    assert brief["narrative"] is None
    invented = str(unknown_evidence(INVENTED_REF))
    assert invented not in {c["evidence_id"] for c in out["citations"]}
    assert all("overrun" not in str(p) for _s, p, _n in brief_items(pipe, brief["brief_id"]))
    run = owner_rows(
        pipe.db,
        "SELECT r.termination_reason, r.model_calls FROM agent_runs r WHERE r.id = :r",
        r=brief["agent_run_id"],
    )[0]
    assert run == ("GROUNDING_FAILED", 2)


def test_a_model_failure_gives_the_template_brief(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, model: Model
) -> None:
    """REQ-4.12-12: the template brief from the structured slots, never an error."""
    with_plan(pipe, tenant, script)
    event_id = add_meeting(pipe, tenant)
    model.current = ScriptedBriefModel("broken")
    out = prepare(client, event_id=event_id).json()
    brief = out["brief"]
    assert brief["generation_mode"] == "template" and brief["narrative"] is None
    assert brief["meeting_purpose"]["text"] == "StudySync review (about StudySync)"
    assert brief["talking_points"] and all(p["evidence_ids"] for p in brief["talking_points"])
    assert brief["participants"] and brief["deadlines"]
    # REQ-4.22-06: the gateway's template step, named on the run's trace.
    [(trace, reason)] = owner_rows(
        pipe.db,
        "SELECT t.trace, r.termination_reason FROM decision_traces t"
        " JOIN agent_runs r ON r.id = t.run_id WHERE t.run_id = :r",
        r=brief["agent_run_id"],
    )
    assert reason == "MODEL_FAILED"
    assert (trace["template"], trace["template_version"]) == ("brief_shell", "template-replies-v1")


def test_a_meeting_with_too_little_evidence_gets_a_minimal_brief_with_gaps(
    pipe: Pipeline, tenant: Tenant, client: TestClient, model: Model
) -> None:
    """TC-4.12-05: no project and no documents: the minimal brief names what is missing and
    asks no model."""
    event_id = add_meeting(pipe, tenant, title="Coffee chat")
    out = prepare(client, event_id=event_id).json()
    brief = out["brief"]
    assert brief["generation_mode"] == "minimal" and model.current.calls == 0
    questions = [(q["text"], q["reason"], q["evidence_ids"]) for q in brief["questions"]]
    assert ("Which project is this meeting about?", "missing_evidence", []) in questions
    assert brief["slot_status"]["project_state"] == "empty"
    assert brief["participants"] and brief["meeting_purpose"]["text"] == "Coffee chat"
    run = owner_rows(
        pipe.db, "SELECT status, termination_reason FROM agent_runs WHERE id = :r",
        r=brief["agent_run_id"],
    )[0]  # fmt: skip
    assert run == ("partial", "INSUFFICIENT_EVIDENCE")


def test_a_project_brief_without_an_event(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_plan(pipe, tenant, script)
    project = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = 'StudySync'",
        u=tenant.user_id,
    )[0][0]
    brief = prepare(client, project_id=project).json()["brief"]
    assert brief["calendar_event_id"] is None and brief["project_entity_id"] == str(project)
    assert brief["project_state"]["summary"] == "StudySync: on track"
    assert brief["participants"] == []


def test_a_project_brief_lists_the_dates_of_events_its_documents_state(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """G5 (E21): the model stored the demo's date on the event "Demo day", not on StudySync. The
    plan that states it also states StudySync's status, so the brief lists the demo's date; an
    event from a document about something else is not listed."""
    demo = "Demo day is on Thursday 8 January 2026."
    plan = f"StudySync Plan\n\n{STATUS_LINE}\n\n{demo}"
    script.on(
        "StudySync Plan",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "StudySync", "project", STATUS_LINE),
                entity("e2", "Demo day", "event", demo),
            ],
            "claims": [
                claim("e1", "project_status", STATUS_LINE, value="on track"),
                claim(
                    "e2",
                    "event_time",
                    demo,
                    date_text="Thursday 8 January 2026",
                    date_iso="2026-01-08",
                ),
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, plan, "StudySync plan.txt")
    fair = "The careers fair is on Wednesday 7 January 2026."
    script.on(
        "Careers",
        {
            "document_kind": "official",
            "entities": [entity("e1", "Careers fair", "event", fair)],
            "claims": [
                claim(
                    "e1",
                    "event_time",
                    fair,
                    date_text="Wednesday 7 January 2026",
                    date_iso="2026-01-07",
                )
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"Careers\n\n{fair}", "careers.txt")
    project = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = 'StudySync'",
        u=tenant.user_id,
    )[0][0]
    brief = prepare(client, project_id=project).json()["brief"]
    assert [d["subject"] for d in brief["deadlines"]] == ["demo day time"]
    assert brief["deadlines"][0]["evidence_ids"]


# --- permissions ---------------------------------------------------------------------------------


def test_zero_items_from_a_source_not_allowed_for_planning(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """TC-4.12-03: the upload may not be used for planning: nothing from it appears, and the
    brief lists it as not allowed. With no source allowed at all the brief is refused."""
    with_plan(pipe, tenant, script)
    event_id = add_meeting(pipe, tenant)
    set_planning(pipe, tenant, "upload", False)

    brief = prepare(client, event_id=event_id).json()["brief"]
    assert cited_sources(pipe, brief["brief_id"]) == {"gcal_calendar"}
    assert brief["project_state"] is None and brief["deadlines"] == []
    assert brief["commitments"] == [] and brief["documents_to_review"] == []
    assert ("upload", "not_allowed") in {
        (m["source_type"], m["reason"]) for m in brief["missing_access"]
    }
    # Sara is still a participant (the invitation), but her role came from the upload, and the
    # project is known only from the upload: the brief asks which project it is about.
    assert {p["role_context"] for p in brief["participants"]} == {None}
    assert brief["generation_mode"] == "minimal" and brief["project_entity_id"] is None
    assert "Which project is this meeting about?" in [q["text"] for q in brief["questions"]]

    set_planning(pipe, tenant, "gcal_calendar", False)
    refused = prepare(client, event_id=event_id)
    assert refused.status_code == 409 and "no_allowed_sources" in refused.json()["detail"]
    runs = owner_rows(
        pipe.db,
        "SELECT status, termination_reason FROM agent_runs WHERE user_id = :u"
        " AND workflow = 'meeting_brief' ORDER BY status",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in runs] == [
        ("abstained", "NO_ALLOWED_SOURCES"),
        ("partial", "INSUFFICIENT_EVIDENCE"),
    ]
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM meeting_briefs WHERE user_id = :u", u=tenant.user_id
    ) == [(1,)]


def test_a_source_disallowed_after_generation_hides_its_items_and_outdates_the_brief(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_plan(pipe, tenant, script)
    event_id = add_meeting(pipe, tenant)
    brief = prepare(client, event_id=event_id).json()["brief"]
    assert brief["deadlines"]
    set_planning(pipe, tenant, "upload", False)
    shown = client.get(f"/api/v1/briefs/{brief['brief_id']}").json()
    assert shown["brief"]["status"] == "outdated" and shown["outdated_reason"] == (
        "evidence_unavailable"
    )
    assert shown["brief"]["deadlines"] == [] and shown["brief"]["project_state"] is None
    assert {c["kind"] for c in shown["citations"]} == {"calendar_event"}


# --- regenerate, list and feedback ---------------------------------------------------------------


def test_prepare_me_again_replaces_the_live_brief(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    first = prepare(client, event_id=event_id).json()["brief"]
    pipe.clock.advance(timedelta(minutes=1))
    second = prepare(client, event_id=event_id).json()["brief"]
    listed = {b["id"]: b for b in client.get("/api/v1/briefs").json()}
    assert listed[first["brief_id"]]["status"] == "outdated"
    assert listed[first["brief_id"]]["outdated_reason"] == "regenerated"
    assert listed[first["brief_id"]]["replaced_by"] == second["brief_id"]
    assert listed[second["brief_id"]]["trigger"] == "regenerate"
    assert listed[second["brief_id"]]["status"] == "generated"


def test_feedback_on_sections_citations_and_what_is_missing(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Step 12 (REQ-4.12-17): append-only feedback, the latest answer of each kind shown."""
    with_plan(pipe, tenant, script, revised=False)
    out = prepare(client, event_id=add_meeting(pipe, tenant)).json()
    brief_id = out["brief"]["brief_id"]
    cited = out["citations"][0]["evidence_id"]

    def send(key: str, **body: Any) -> Any:
        return client.post(
            f"/api/v1/briefs/{brief_id}/feedback",
            json=body,
            headers={"Idempotency-Key": f"fb-{key}"},
        )

    assert send("1", kind="section_usefulness", section="deadlines", rating=2).status_code == 201
    assert send("2", kind="section_usefulness", section="deadlines", rating=5).status_code == 201
    assert send("3", kind="citation_relevance", evidence_id=cited, relevant=False).status_code == (
        201
    )
    assert send("4", kind="convincing", convincing=True).status_code == 201
    assert send("5", kind="missing", note="The budget was not mentioned").status_code == 201
    for key, bad in (
        ("6", {"kind": "section_usefulness", "section": "deadlines", "rating": 9}),
        ("7", {"kind": "citation_relevance", "evidence_id": str(INVENTED), "relevant": True}),
        ("8", {"kind": "missing", "note": "  "}),
        ("9", {}),
    ):
        assert send(key, **bad).status_code == 422, bad

    summary = client.get(f"/api/v1/briefs/{brief_id}").json()["feedback"]
    assert summary == {
        "section_ratings": {"deadlines": 5},
        "citations": {cited: False},
        "convincing": True,
        "missing_reports": 1,
    }
    unknown = client.post(
        f"/api/v1/briefs/{uuid7(pipe.clock.now())}/feedback",
        json={},
        headers={"Idempotency-Key": "fb-unknown"},
    )
    assert unknown.status_code == 404


# --- TC-SEC-03 on the brief routes ---------------------------------------------------------------


def test_brief_routes_are_rate_limited_csrf_checked_and_replayed(
    pipe: Pipeline, tenant: Tenant, script: Script, model: Model
) -> None:
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    limits = {
        "brief": RateLimitSetting(capacity=2, per_minute=1),
        "feedback": RateLimitSetting(capacity=1, per_minute=1),
    }
    with sign_in(pipe, tenant, model, rate_limits=limits) as client:
        # Idempotency: the same key replays the stored brief and runs nothing again.
        key = {"Idempotency-Key": "prepare-replay"}
        first = client.post("/api/v1/briefs", json={"event_id": str(event_id)}, headers=key)
        replay = client.post("/api/v1/briefs", json={"event_id": str(event_id)}, headers=key)
        assert first.status_code == replay.status_code == 201
        assert replay.headers.get("Idempotent-Replayed") == "true"
        assert replay.json()["brief"]["brief_id"] == first.json()["brief"]["brief_id"]
        assert model.current.calls == 1
        # CSRF: an unsafe brief request without the token is refused.
        refused = client.post(
            "/api/v1/briefs",
            json={"event_id": str(event_id)},
            headers={"X-Test-No-CSRF": "1", "Idempotency-Key": "csrf"},
        )
        assert refused.status_code == 403 and refused.json()["code"] == "csrf_failed"
        # ... and so is one from a foreign Origin, even with the token (on feedback too).
        foreign = {"Origin": "https://evil.example", "Idempotency-Key": "origin"}
        assert (
            client.post(
                "/api/v1/briefs", json={"event_id": str(event_id)}, headers=foreign
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/briefs/{first.json()['brief']['brief_id']}/feedback",
                json={"kind": "convincing", "convincing": True},
                headers=foreign,
            ).status_code
            == 403
        )
        # The brief class: a burst of two, then 429 with Retry-After.
        limited = prepare(client, event_id=event_id)
        assert limited.status_code == 429 and int(limited.headers["Retry-After"]) >= 1
        assert limited.json()["code"] == "rate_limited"
        # Feedback has its own bucket; reads stay in the default class.
        brief_id = first.json()["brief"]["brief_id"]
        fb = {"kind": "convincing", "convincing": True}
        ok = client.post(
            f"/api/v1/briefs/{brief_id}/feedback", json=fb, headers={"Idempotency-Key": "f1"}
        )
        over = client.post(
            f"/api/v1/briefs/{brief_id}/feedback", json=fb, headers={"Idempotency-Key": "f2"}
        )
        assert ok.status_code == 201 and over.status_code == 429
        assert client.get(f"/api/v1/briefs/{brief_id}").status_code == 200
        pipe.clock.advance(timedelta(minutes=2))


def test_the_pipeline_runs_under_the_agents_limits(
    pipe: Pipeline, tenant: Tenant, script: Script, model: Model
) -> None:
    """The background mode uses the background limits; the steps are the pipeline's steps."""
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    outcome = prepare_brief(
        pipe.db.app,
        gateway_for(pipe, model),
        pipe.clock,
        pipe.ctx(tenant),
        event_id=event_id,
        mode=RunMode.BACKGROUND,
        trigger="background",
    )
    run = owner_rows(
        pipe.db,
        "SELECT r.trigger, r.limits, r.steps, b.trigger, b.deliver_at, b.event_start_at"
        " FROM agent_runs r JOIN meeting_briefs b ON b.agent_run_id = r.id WHERE r.id = :r",
        r=outcome.run_id,
    )[0]
    assert run[0] == "system" and run[1]["steps"] == 20 and run[1]["wall_clock_s"] == 120
    assert [s["name"] for s in run[2]] == [
        "authorize",
        "resolve",
        "window",
        "slots",
        "changes",
        "commitments",
        "contradictions",
        "sufficiency",
        "generate",
        "ground",
        "permission",
    ]
    assert run[3] == "background"
    assert run[4] == run[5] - timedelta(hours=2)  # delivered at T−2 h


# --- outdated briefs and the change trigger ------------------------------------------------------


def brief_row(pipe: Pipeline, brief_id: str) -> tuple[Any, ...]:
    return tuple(
        owner_rows(
            pipe.db,
            "SELECT status, outdated_reason, replaced_by, trigger FROM meeting_briefs"
            " WHERE id = :b",
            b=brief_id,
        )[0]
    )


def deadline_fact(client: TestClient) -> str:
    facts = client.get("/api/v1/memory/facts").json()
    return str(next(f["id"] for f in facts if f["predicate"] == "has_deadline"))


def test_a_correction_its_undo_and_a_deletion_mark_the_brief_outdated(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """TC-4.7-07: the dependents hook marks every live brief citing the fact outdated, in the
    same transaction as the change."""
    with_plan(pipe, tenant, script, revised=False)
    event_id = add_meeting(pipe, tenant)
    first = prepare(client, event_id=event_id).json()["brief"]
    fact_id = deadline_fact(client)

    corrected = client.post(
        f"/api/v1/memory/facts/{fact_id}/corrections", json={"value": "Saturday 10 January 2026"}
    )
    assert corrected.status_code == 200, corrected.text
    assert brief_row(pipe, first["brief_id"])[:2] == ("outdated", "corrected")
    shown = client.get(f"/api/v1/briefs/{first['brief_id']}").json()
    assert shown["brief"]["status"] == "outdated" and shown["outdated_reason"] == "corrected"

    second = prepare(client, event_id=event_id).json()["brief"]
    assert second["status"] == "generated"
    cited_first = {e for d in first["deadlines"] for e in d["evidence_ids"]}
    assert second["deadlines"] and not cited_first & {
        e for d in second["deadlines"] for e in d["evidence_ids"]
    }
    pipe.clock.advance(timedelta(minutes=1))
    undo = client.post(f"/api/v1/memory/corrections/{corrected.json()['undo_correction_id']}/undo")
    assert undo.status_code == 200, undo.text
    assert brief_row(pipe, second["brief_id"])[:2] == ("outdated", "undone")

    third = prepare(client, event_id=event_id).json()["brief"]
    assert client.delete(f"/api/v1/memory/facts/{fact_id}").status_code == 204
    assert brief_row(pipe, third["brief_id"])[:2] == ("outdated", "deleted")
    # A brief that does not cite the fact is untouched.
    other = prepare(client, event_id=add_meeting(pipe, tenant, title="Coffee chat")).json()
    status_fact = next(
        f["id"] for f in client.get("/api/v1/memory/facts").json()
        if f["predicate"] == "project_status"
    )  # fmt: skip
    pipe.clock.advance(timedelta(minutes=1))
    changed = client.post(
        f"/api/v1/memory/facts/{status_fact}/corrections", json={"value": "at risk"}
    )
    assert changed.status_code == 200, changed.text
    assert brief_row(pipe, other["brief"]["brief_id"])[0] == "generated"


def test_a_new_version_remakes_briefs_for_meetings_within_72_hours(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """TC-4.12-06: the change trigger. The meeting tomorrow gets a new brief (trigger
    ``change``, delivered at T−2 h); the one in five days stays outdated until it is due."""
    item_id = with_plan(pipe, tenant, script, revised=False)
    near = add_meeting(pipe, tenant)
    far = add_meeting(pipe, tenant, start="2026-01-10T09:00:00Z", end="2026-01-10T10:00:00Z")
    # The worker's gateway answers brief prompts with the scripted model, the rest with the
    # extraction script.
    pipe.deps = dataclasses.replace(
        pipe.deps,
        gateway=LlmGateway(
            adapters={
                "stub": StubAdapter(
                    responder=lambda m, msgs, schema: (
                        ScriptedBriefModel()(m, msgs, schema) or script(m, msgs, schema)
                    )
                )
            },
            routes=DEFAULT_ROUTES,
            clock=pipe.clock,
        ),
    )
    near_brief = prepare(client, event_id=near).json()["brief"]
    far_brief = prepare(client, event_id=far).json()["brief"]

    pipe.clock.advance(timedelta(hours=1))
    script.on(
        "Monday 12 January",
        plan_draft(DEADLINE_LINE.replace("Friday 9", "Monday 12"), "Monday 12 January 2026"),
    )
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
    assert "brief_refresher" in pipe.ran

    status, reason, replaced_by, _trigger = brief_row(pipe, near_brief["brief_id"])
    assert (status, reason) == ("outdated", "superseded") and replaced_by is not None
    remade = client.get(f"/api/v1/briefs/{replaced_by}").json()
    assert remade["brief"]["generation_mode"] == "model"
    assert [d["due"] for d in remade["brief"]["deadlines"]] == ["2026-01-12"]
    assert brief_row(pipe, str(replaced_by))[3] == "change"
    assert remade["deliver_at"] == "2026-01-06T07:00:00Z"
    assert brief_row(pipe, far_brief["brief_id"])[:3] == ("outdated", "superseded", None)


def test_background_briefs_for_meetings_in_the_next_24_hours(
    pipe: Pipeline, tenant: Tenant, script: Script, model: Model
) -> None:
    with_plan(pipe, tenant, script, revised=False)
    due = add_meeting(pipe, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    add_meeting(pipe, tenant, title="Focus time", attendees=())  # nobody else: no brief
    add_meeting(pipe, tenant, start="2026-01-07T09:00:00Z", end="2026-01-07T10:00:00Z")
    gateway = gateway_for(pipe, model)
    made = pregenerate_due(pipe.db.app, gateway, pipe.clock, user_id=tenant.user_id)
    assert len(made) == 1
    row = owner_rows(
        pipe.db,
        "SELECT calendar_event_id, trigger, deliver_at, event_start_at FROM meeting_briefs"
        " WHERE id = :b",
        b=made[0],
    )[0]
    assert row[0] == due and row[1] == "background" and row[2] == row[3] - timedelta(hours=2)
    # A live brief is not made again.
    assert pregenerate_due(pipe.db.app, gateway, pipe.clock, user_id=tenant.user_id) == []

    sent: list[UUID] = []
    schedule = BriefSchedule(lambda: [tenant.user_id], sent.append)
    assert schedule.tick(pipe.clock.now()) == 1
    assert schedule.tick(pipe.clock.now() + timedelta(minutes=30)) == 0
    assert schedule.tick(pipe.clock.now() + timedelta(hours=1)) == 1
    assert sent == [tenant.user_id, tenant.user_id]


NOTES = "StudySync notes\n\nStudySync meets on Tuesdays."


def test_deleting_a_cited_document_redacts_its_brief_items(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Deletion (E12): every brief item citing the deleted document goes and the brief is
    outdated; nothing from the document can be read through the brief."""
    item_id = with_plan(pipe, tenant, script, revised=False)
    script.on(
        "StudySync notes",
        {
            "document_kind": "personal",
            "entities": [entity("e1", "StudySync", "project", "StudySync meets on Tuesdays.")],
            "claims": [],
        },
    )
    upload(pipe, tenant, NOTES, "StudySync notes.txt")  # the project is named here too
    brief = prepare(client, event_id=add_meeting(pipe, tenant)).json()["brief"]
    assert "upload" in cited_sources(pipe, brief["brief_id"])

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    pipe.drain()
    report = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0]
    assert report[0] == "completed" and report[1]["residue"]["postgres"] == 0
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM brief_item_evidence WHERE source_item_id = :i", i=item_id
    ) == [(0,)]
    assert brief_row(pipe, brief["brief_id"])[:2] == ("outdated", "evidence_deleted")
    shown = client.get(f"/api/v1/briefs/{brief['brief_id']}").json()
    assert "on track" not in str(shown) and "test report" not in str(shown)
    # What cited only the calendar stays: Bilal's invitation (Sara's role came from the plan).
    assert [p["display_name"] for p in shown["brief"]["participants"]] == ["Bilal Raza"]


# --- delivery at T−2 h ---------------------------------------------------------------------------


def test_a_brief_made_ahead_is_delivered_at_two_hours_before_the_meeting(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, model: Model
) -> None:
    """A19: the meeting card is the brief, shown from T−2 h (not 24 h ahead as without one);
    "Suggest now" may show it earlier. Its action opens the brief."""
    with_plan(pipe, tenant, script, revised=False)
    # No deadline card competing for the slot.
    assert client.delete(f"/api/v1/memory/facts/{deadline_fact(client)}").status_code == 204
    event_id = add_meeting(pipe, tenant, start="2026-01-06T08:00:00Z", end="2026-01-06T09:00:00Z")
    [brief_id] = pregenerate_due(
        pipe.db.app, gateway_for(pipe, model), pipe.clock, user_id=tenant.user_id
    )

    def needs(requested: bool) -> list[Any]:
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            return [
                n
                for n in detect(session, pipe.clock.now(), "Asia/Karachi", requested=requested)
                if n.rule == "meeting_prep_due"
            ]

    assert needs(requested=False) == []  # 23 h ahead: inside the old 24 h lead, but not yet
    [early] = needs(requested=True)
    assert early.action_href == f"/briefs/{brief_id}" and early.action_label == "Open brief"
    assert [e.kind for e in early.evidence][0] == "calendar_event" and len(early.evidence) >= 2

    deliver_at = owner_rows(
        pipe.db, "SELECT deliver_at FROM meeting_briefs WHERE id = :b", b=brief_id
    )[0][0]
    pipe.clock.advance(deliver_at - pipe.clock.now() - timedelta(minutes=1))
    assert needs(requested=False) == []  # a minute before T−2 h: still nothing
    pipe.clock.advance(timedelta(minutes=1))  # 06:00 UTC, T−2 h
    with sign_in(pipe, tenant, model) as later:
        got = later.get("/api/v1/suggestions/current").json()
    card = got["suggestion"]
    assert got["reason"] == "shown" and card["rule"] == "meeting_prep_due"
    assert card["title"].startswith("Your brief for “StudySync review” is ready")
    assert card["action_href"] == f"/briefs/{brief_id}"
    assert {c["evidence_kind"] for c in card["citations"]} >= {"calendar_event"}
    assert str(event_id) in {c["evidence_ref"] for c in card["citations"]}


def test_project_state_states_the_projects_other_current_facts(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """G5 (E21, DEV-01 m02): CS-777's instructor and midterm weight are stored under CS-777, so
    the project state states them, each cited. A disputed value (two notes of equal standing
    name two examiners) is left to the questions (REQ-4.12-09)."""
    who = "Instructor: Dr. Imran Qureshi."
    weight = "The midterm exam is worth 25%."
    outline = f"CS-777 outline\n\n{who}\n\n{weight}"
    script.on(
        "CS-777 outline",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "CS-777", "project", who),
                entity("e2", "Dr. Imran Qureshi", "person", who),
            ],
            "claims": [
                claim("e1", "supervised_by", who, object="e2", qualifier="instructor"),
                claim("e1", "assessment_weight", weight, value="25%", qualifier="midterm exam"),
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, outline, "outline.txt")
    for marker, examiner in (("Notes one", "Prof. Naveed Ahmed"), ("Notes two", "Dr. Saba Karim")):
        line = f"{marker}: the external examiner for CS-777 is {examiner}."
        script.on(
            marker,
            {
                "document_kind": "participant",
                "entities": [
                    entity("e1", "CS-777", "project", line),
                    entity("e2", examiner, "person", line),
                ],
                "claims": [
                    claim("e1", "supervised_by", line, qualifier="external examiner", object="e2")
                ],
            },
        )
        upload(pipe, tenant, line, f"{marker}.txt")
    project = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = 'CS-777'",
        u=tenant.user_id,
    )[0][0]

    state = prepare(client, project_id=project).json()["brief"]["project_state"]
    assert state["summary"] == "CS-777: midterm exam weight: 25%; instructor: Dr. Imran Qureshi"
    assert len(state["evidence_ids"]) == 2
