"""MVP2 2: relationship versions with ownership (SRS REQ-4.8-07; test plan TC-4.8-03).

A relationship belongs to its subject; a change of status is a new version and the old one
stays, so "who supervised the FYP before?" has an answer.
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.enums import RelationStatus
from autonoetic_contracts.extraction import Predicate
from fastapi.testclient import TestClient

from autonoetic.db.engine import tenant_transaction
from autonoetic.world_state import ClaimInput
from autonoetic.world_state.relationships import RelationInput, apply_relation, current_for
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    client,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

LINE = "FYP proposal: the final year project is supervised by Dr. Ayesha Malik."


def _rows(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT o.display_name, r.rel_status, r.version_no, r.is_latest,"
            " r.owner_entity_id = r.subject_entity_id, s.display_name,"
            " r.valid_until IS NOT NULL, r.selection_reason_code"
            " FROM relationships r JOIN entities o ON o.id = r.object_entity_id"
            " JOIN entities s ON s.id = r.subject_entity_id"
            " WHERE r.user_id = :u ORDER BY o.display_name, r.version_no",
            u=tenant.user_id,
        )
    ]


def _fact(client: TestClient) -> dict[str, Any]:
    return next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    )


def _claim_for(pipe: Pipeline, tenant: Tenant, fact_id: str, obj: UUID) -> ClaimInput:
    row = owner_rows(
        pipe.db,
        "SELECT f.subject_entity_id, f.qualifier_key, e.id, e.source_item_id, d.version_no"
        " FROM facts f JOIN fact_versions v ON v.fact_id = f.id"
        " JOIN fact_version_evidence fe ON fe.fact_version_id = v.id"
        " JOIN evidence e ON e.id = fe.evidence_id"
        " JOIN document_versions d ON d.id = e.document_version_id"
        " WHERE f.id = :f LIMIT 1",
        f=fact_id,
    )[0]
    return ClaimInput(
        user_id=tenant.user_id,
        subject_entity_id=row[0],
        predicate=Predicate.SUPERVISED_BY,
        qualifier_key=row[1],
        value={"type": "entity", "entity_id": str(obj)},
        value_display="supervisor",
        info_type="asserted_fact",
        evidence_ids=[row[2]],
        evidence_time=pipe.clock.now(),
        source_item_id=row[3],
        version_no=row[4],
        source_authority="direct_participant",
        source_reliability=0.8,
        confidence=0.9,
        confidence_components={},
        sensitivity="normal",
        timezone="UTC",
        extraction_run_id=None,
    )


def test_relationship_versions_are_owned_by_their_subject_and_keep_history(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on(
        "FYP proposal",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Final year project", "project", LINE),
                entity("e2", "Dr. Ayesha Malik", "person", LINE),
            ],
            "claims": [claim("e1", "supervised_by", LINE, object="e2")],
        },
    )
    upload(pipe, tenant, LINE, "proposal.txt")
    # The FYP's relationship, not the user's or the supervisor's.
    assert _rows(pipe, tenant) == [
        (
            "Dr. Ayesha Malik",
            "current",
            1,
            True,
            True,
            "Final year project",
            False,
            "FIRST_EVIDENCE",
        )
    ]
    fact = _fact(client)

    pipe.clock.advance(timedelta(minutes=1))
    corrected = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Dr. Imran Shah"}
    )
    assert corrected.status_code == 200, corrected.text
    rows = _rows(pipe, tenant)
    assert [r[:4] for r in rows] == [
        ("Dr. Ayesha Malik", "current", 1, False),
        ("Dr. Ayesha Malik", "former", 2, True),
        ("Dr. Imran Shah", "current", 1, True),
    ]
    assert rows[1][6]  # the former relationship says when it ended
    assert all(r[4] for r in rows)

    # Undo: the earlier supervisor is current again; the corrected one is former.
    undone = client.post(
        f"/api/v1/memory/corrections/{corrected.json()['undo_correction_id']}/undo"
    )
    assert undone.status_code == 200, undone.text
    latest = {(r[0], r[1]) for r in _rows(pipe, tenant) if r[3]}
    assert latest == {("Dr. Ayesha Malik", "current"), ("Dr. Imran Shah", "former")}

    imran, ayesha = (
        owner_rows(
            pipe.db,
            "SELECT id FROM entities WHERE user_id = :u AND display_name = :n",
            u=tenant.user_id,
            n=name,
        )[0][0]
        for name in ("Dr. Imran Shah", "Dr. Ayesha Malik")
    )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        # A hedged statement is a possible relationship, never a current one.
        applied = apply_relation(
            session,
            RelationInput(_claim_for(pipe, tenant, fact["id"], imran), RelationStatus.POSSIBLE),
            pipe.clock.now(),
        )
        assert (applied.reason, applied.version.claim_status) == (
            "HEDGED_CLAIM",
            "pending_verification",
        )
        # "Dr. Ayesha no longer supervises it", from a source of equal authority: it ended.
        pipe.clock.advance(timedelta(minutes=1))
        ended = apply_relation(
            session,
            RelationInput(_claim_for(pipe, tenant, fact["id"], ayesha), RelationStatus.FORMER),
            pipe.clock.now(),
        )
        assert ended.reason == "RELATION_ENDED"
        subject = ended.fact.subject_entity_id
        assert current_for(session, subject) == []
    latest = {(r[0], r[1]) for r in _rows(pipe, tenant) if r[3]}
    assert latest == {("Dr. Ayesha Malik", "former"), ("Dr. Imran Shah", "possible")}
    events = owner_rows(
        pipe.db,
        "SELECT count(*) FROM outbox_events WHERE user_id = :u"
        " AND event_type = 'relationship.version_created'",
        u=tenant.user_id,
    )
    assert events[0][0] == len(_rows(pipe, tenant))

    # Deleting the fact deletes its relationships.
    assert client.delete(f"/api/v1/memory/facts/{fact['id']}").status_code in (200, 202, 204)
    assert _rows(pipe, tenant) == []


GROUP = "FYP group: StudySync members are Hira Siddiqui and Zara Hussain."


def test_a_membership_stated_from_the_project_is_stored_person_first(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    # The model wrote "StudySync member_of Hira" (D5): the relationship is Hira's, the fact
    # stays as extracted.
    script.on(
        "FYP group",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "StudySync", "project", GROUP),
                entity("e2", "Hira Siddiqui", "person", GROUP),
                entity("e3", "Zara Hussain", "person", GROUP),
            ],
            "claims": [
                claim("e1", "member_of", GROUP, object="e2"),
                claim("e1", "member_of", GROUP, object="e3"),
            ],
        },
    )
    upload(pipe, tenant, GROUP, "group.txt")
    # Two members are two relationships, both current: not a dispute between them.
    assert sorted(r[:6] for r in _rows(pipe, tenant)) == [
        ("StudySync", "current", 1, True, True, "Hira Siddiqui"),
        ("StudySync", "current", 1, True, True, "Zara Hussain"),
    ]
    subject = owner_rows(
        pipe.db,
        "SELECT s.display_name FROM facts f JOIN entities s ON s.id = f.subject_entity_id"
        " WHERE f.user_id = :u AND f.predicate = 'member_of'",
        u=tenant.user_id,
    )
    assert {r[0] for r in subject} == {"StudySync"}


TEAM = "Teaching team: Priya Nair is the teaching assistant for DS-610 with Dr. Hana Saleh."


def test_works_on_between_two_people_makes_no_relationship(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    # "Priya works_on Dr. Hana (teaching assistant)": a person works on a project, course or
    # organisation, never on a person. The claim stays a fact; no relationship is made.
    script.on(
        "Teaching team",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Priya Nair", "person", TEAM),
                entity("e2", "Dr. Hana Saleh", "person", TEAM),
                entity("e3", "DS-610", "project", TEAM),
            ],
            "claims": [
                claim("e1", "works_on", TEAM, object="e2"),
                claim("e1", "works_on", TEAM, object="e3"),
            ],
        },
    )
    upload(pipe, tenant, TEAM, "team.txt")
    assert [(r[0], r[5]) for r in _rows(pipe, tenant)] == [("DS-610", "Priya Nair")]
    facts = owner_rows(
        pipe.db,
        "SELECT count(*) FROM facts f WHERE f.user_id = :u AND f.predicate = 'works_on'",
        u=tenant.user_id,
    )
    assert facts[0][0] >= 1
