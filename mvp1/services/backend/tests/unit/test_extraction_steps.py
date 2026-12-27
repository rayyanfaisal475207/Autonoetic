"""The deterministic post-extraction steps (AUTONOETIC_EXTRACTION_STEPS), on made-up text."""

from datetime import UTC, datetime
from uuid import UUID

from autonoetic_contracts.extraction import Predicate

from autonoetic.extraction.draft import DraftClaim, DraftExtraction
from autonoetic.extraction.engine import ExtractionInput, finish_batch
from autonoetic.extraction.exclusions import (
    drop_excluded,
    drop_task_and_person_values,
    excluded,
    only_a_date,
)
from autonoetic.extraction.names import reanchor_dates, reanchor_names
from autonoetic.extraction.roles import add_role_claims, fill_missing_objects
from autonoetic.extraction.spans import drop_repeated_values, extend_values, whole_value
from autonoetic.extraction.tables import add_row_events, add_table_dates
from autonoetic.extraction.verify import ChunkText

OUTLINE = (
    "GE-150 Glass Etching: Course Outline\n\n"
    "Lecturer note. Instructor: Dr. Lena Kovac (lena.kovac@example.org). "
    "Teaching assistant: Piet Ruys.\n\n"
    "Submit the portfolio to Mara Quill by Friday 6 March 2026.\n\n"
    "Prepared by Odo Brink for the studio office.\n\n"
    "Late portfolios are not accepted without approval from Dr. Lena Kovac.\n\n"
    "Ask Piet Ruys for spare gloves."
)


def _person(ref: str, name: str) -> dict[str, str]:
    return {"ref": ref, "name": name, "type": "person", "chunk": "C1", "quote": name}


COURSE = {
    "ref": "e1",
    "name": "GE-150 Glass Etching",
    "type": "project",
    "chunk": "C1",
    "quote": "GE-150 Glass Etching: Course Outline",
}


def _draft(
    *entities: dict[str, str], claims: list[dict[str, object]] | None = None
) -> DraftExtraction:
    return DraftExtraction.model_validate(
        {"document_kind": "official", "entities": list(entities), "claims": claims or []}
    )


def _chunk(text: str) -> ChunkText:
    return ChunkText(UUID(int=1), "C1", text, 0, 200)


# --- roles -------------------------------------------------------------------------------------


def test_a_person_with_an_authority_cue_gets_a_supervised_by_claim() -> None:
    draft = _draft(
        COURSE,
        _person("e2", "Dr. Lena Kovac"),
        _person("e3", "Piet Ruys"),
        _person("e4", "Mara Quill"),
        _person("e5", "Odo Brink"),
    )
    out = add_role_claims(draft, [_chunk(OUTLINE)])
    got = [(c.subject, c.predicate, c.object, c.quote) for c in out.claims]
    assert (
        "e1",
        Predicate.SUPERVISED_BY,
        "e2",
        "Instructor: Dr. Lena Kovac (lena.kovac@example.org).",
    ) in got
    assert (
        "e1",
        Predicate.SUPERVISED_BY,
        "e4",
        "Submit the portfolio to Mara Quill by Friday 6 March 2026.",
    ) in got
    # authorship, policy wording and an instruction with no role word give nothing
    assert all(c.object != "e5" for c in out.claims)
    assert [c.object for c in out.claims].count("e2") == 1
    # DS2 rule 2: a teaching assistant works on the document's course, named or not in the
    # line; "Ask Piet Ruys ..." only refers to them
    assert [(c.predicate, c.object) for c in out.claims if c.subject == "e3"] == [
        (Predicate.WORKS_ON, "e1")
    ]


def test_a_working_role_needs_the_project_in_its_line() -> None:
    text = "Kestrel Mill retrofit. Site contact: Ines Varga; sponsor: Tobi Ash."
    mill = {**COURSE, "name": "Kestrel Mill", "quote": "Kestrel Mill retrofit."}
    out = add_role_claims(
        _draft(mill, _person("e2", "Ines Varga"), _person("e3", "Tobi Ash")), [_chunk(text)]
    )
    got = {(c.subject, c.predicate, c.object) for c in out.claims}
    assert got == {("e2", Predicate.WORKS_ON, "e1"), ("e1", Predicate.SUPERVISED_BY, "e3")}


def test_a_role_claim_takes_the_label_written_before_the_person() -> None:
    from autonoetic.extraction.roles import label_qualifiers

    text = "Kestrel Mill retrofit. Site contact: Ines Varga; sponsor: Tobi Ash."
    mill = {**COURSE, "name": "Kestrel Mill", "quote": "Kestrel Mill retrofit."}
    out = add_role_claims(
        _draft(mill, _person("e2", "Ines Varga"), _person("e3", "Tobi Ash")), [_chunk(text)]
    )
    assert {(c.predicate, c.qualifier) for c in out.claims} == {
        (Predicate.WORKS_ON, "site contact"),
        (Predicate.SUPERVISED_BY, "sponsor"),
    }

    # The model's own role claim gets it too; a qualifier it gave, a list label, a label on
    # another line and a role with no label are left as they are.
    def role(qualifier: str | None, quote: str) -> DraftClaim:
        return DraftClaim.model_validate(
            {"subject": "e1", "predicate": "supervised_by", "object": "e2", "chunk": "C1",
             "quote": quote, "confidence": 0.9, "qualifier": qualifier}
        )  # fmt: skip

    people = _draft(COURSE, _person("e2", "Dr. Lena Kovac"))
    cases = [
        (role(None, "Second reader: Dr. Lena Kovac"), "second reader"),
        (role("examiner", "Second reader: Dr. Lena Kovac"), "examiner"),
        (role(None, "Attendees: Dr. Lena Kovac, Odo Brink"), None),
        (role(None, "Supervisor: Dr. Lena Kovac"), None),
        (role(None, "Glass Etching\nDr. Lena Kovac leads the studio"), None),
        (role(None, "The studio is led by Dr. Lena Kovac."), None),
    ]
    for claim, expected in cases:
        got = label_qualifiers(people.model_copy(update={"claims": [claim]}))
        assert got.claims[0].qualifier == expected, claim.quote


def test_a_person_the_model_already_linked_there_is_left_alone() -> None:
    claim = {
        "subject": "e1",
        "predicate": "supervised_by",
        "object": "e2",
        "chunk": "C1",
        "quote": "Instructor: Dr. Lena Kovac (lena.kovac@example.org).",
        "confidence": 0.9,
    }
    draft = _draft(COURSE, _person("e2", "Dr. Lena Kovac"), claims=[claim])
    out = add_role_claims(draft, [_chunk(OUTLINE)])
    assert len(out.claims) == 1


def test_a_list_after_one_cue_and_a_role_column() -> None:
    text = "Harvest Fair\nOrganised by Ruth Penn (treasurer) and Col Danby.\nTask | Owner\nTent | Ada Moss"
    fair = {**COURSE, "name": "Harvest Fair", "type": "event", "quote": "Harvest Fair"}
    draft = _draft(
        fair, _person("e2", "Ruth Penn"), _person("e3", "Col Danby"), _person("e4", "Ada Moss")
    )
    out = add_role_claims(draft, [_chunk(text)])
    assert {c.object for c in out.claims} == {"e2", "e3", "e4"}
    assert {c.quote for c in out.claims if c.object == "e4"} == {"Tent | Ada Moss"}


def test_no_document_subject_means_no_role_claim() -> None:
    out = add_role_claims(_draft(_person("e2", "Ines Varga")), [_chunk("Sponsor: Ines Varga.")])
    assert out.claims == []


# --- whole values ------------------------------------------------------------------------------


def _claim(predicate: str, value: str, quote: str) -> DraftClaim:
    return DraftClaim.model_validate(
        {
            "subject": "e1",
            "predicate": predicate,
            "value": value,
            "chunk": "C1",
            "quote": quote,
            "confidence": 0.9,
        }
    )


def test_a_qualifier_that_restates_the_value_or_names_a_period_is_dropped() -> None:
    from autonoetic.extraction.spans import drop_value_qualifiers

    def status(qualifier: str, value: str, **more: object) -> DraftClaim:
        return DraftClaim.model_validate(
            {"subject": "e1", "predicate": "project_status", "value": value, "chunk": "C1",
             "quote": value, "confidence": 0.9, "qualifier": qualifier, **more}
        )  # fmt: skip

    cases = [
        (status("kiln repair", "amber: kiln repair pending"), None),
        (status("week 14", "green: glaze tests passed"), None),
        (status("this month", "green: glaze tests passed"), None),
        # an aspect of the project stays, and so does a dated claim
        (status("glazing", "amber: kiln repair pending"), "glazing"),
        (status("kiln repair", "amber: kiln repair pending", date_text="Friday 6 March"),
         "kiln repair"),
    ]  # fmt: skip
    for claim, expected in cases:
        out = drop_value_qualifiers(_draft(COURSE, claims=[claim.model_dump()]))
        assert out.claims[0].qualifier == expected, (claim.qualifier, claim.value)
    # a period on another predicate names which one ("the week 14 review"): it stays
    review = status("week 14", "the glaze review").model_copy(
        update={"predicate": Predicate.TOPIC_OF}
    )
    out = drop_value_qualifiers(_draft(COURSE, claims=[review.model_dump()]))
    assert out.claims[0].qualifier == "week 14"


def test_status_lines_become_status_claims() -> None:
    from autonoetic.extraction.status import add_status_claims

    # a "Status:" line in a report whose title names the project, which the model never listed
    report = "Kiln Rebuild Status Report 3\n\nStatus: firing tests passed; shelving delayed."
    out = add_status_claims(_draft(), [_chunk(report)], title="Kiln Rebuild Status Report 3")
    assert [(e.name, e.type.value) for e in out.entities] == [("Kiln Rebuild", "project")]
    assert [(c.subject, c.predicate, c.value, c.quote) for c in out.claims] == [
        ("s1", Predicate.PROJECT_STATUS, "firing tests passed; shelving delayed",
         "Status: firing tests passed; shelving delayed."),
    ]  # fmt: skip
    # in a status update, a line led by a listed project's name; other labels give nothing
    update = (
        "# Studio Status Update\n\nGE-150 Glass Etching: portfolios marked; two resits.\n"
        "Next meeting: Friday 6 March 2026.\nOwner: Mara Quill"
    )
    out = add_status_claims(_draft(COURSE), [_chunk(update)])
    assert [(c.subject, c.value) for c in out.claims] == [("e1", "portfolios marked; two resits")]
    # outside a status report a project line is not a status, and a line the model already
    # gave a status for is left alone
    notes = "GE-150 Glass Etching: portfolios marked; two resits."
    assert add_status_claims(_draft(COURSE), [_chunk(notes)]).claims == []
    claim = {"subject": "e1", "predicate": "project_status", "value": "portfolios marked",
             "chunk": "C1", "quote": "GE-150 Glass Etching: portfolios marked; two resits.",
             "confidence": 0.9}  # fmt: skip
    kept = add_status_claims(_draft(COURSE, claims=[claim]), [_chunk(update)])
    assert len(kept.claims) == 1
    # a report's project lines: a name the model never listed, a listed name's last word, a
    # project "with" a listed person; report headers and role labels are not projects
    lines = (
        "Status Report 4\n\nFurnace: relined; first firing booked.\n"
        "Etching with Dr. Lena Kovac: acid bath replaced.\n"
        "Risks: supplier delay.\nSupervisor: Dr. Lena Kovac"
    )
    out = add_status_claims(_draft(COURSE, _person("e2", "Dr. Lena Kovac")), [_chunk(lines)])
    names = {e.ref: e.name for e in out.entities}
    assert [(names[c.subject], c.value) for c in out.claims] == [
        ("Furnace", "relined; first firing booked"),
        ("GE-150 Glass Etching", "acid bath replaced"),
    ]


def test_a_status_runs_through_its_agent() -> None:
    from autonoetic.extraction.spans import extend_values

    quote = "The plan is approved by the studio head and filed with the office."
    claim = {"subject": "e1", "predicate": "project_status", "value": "approved", "chunk": "C1",
             "quote": quote, "confidence": 0.9}  # fmt: skip
    out = extend_values(_draft(COURSE, claims=[claim]))
    assert out.claims[0].value == "approved by the studio head"


def test_a_status_word_becomes_the_whole_status_phrase() -> None:
    quote = "KMR status: yellow: kiln delivery at risk."
    assert whole_value(_claim("project_status", "yellow", quote)) == "yellow: kiln delivery at risk"
    quote = "Current status: glazing done; firing about 40% complete."
    assert (
        whole_value(_claim("project_status", "glazing", quote))
        == "glazing done; firing about 40% complete"
    )
    quote = "Risks: firing started late, so the studio asked for more kiln time."
    assert whole_value(_claim("project_status", "late", quote)) == "firing started late"
    # no label: left alone
    assert whole_value(_claim("project_status", "done", "The glazing is done.")) is None


def test_rates_counted_places_list_items_and_titles() -> None:
    assert whole_value(_claim("topic_of", "5%", "Late work loses 5% per day.")) == "5% per day"
    assert whole_value(_claim("topic_of", "€900", "- Rent: €900 a month")) == "€900 a month"
    assert whole_value(_claim("topic_of", "5%", "Labs: 5% of the grade")) is None
    assert (
        whole_value(_claim("assessment_weight", "5% of the grade", "Labs: 5% of the grade")) == "5%"
    )
    assert (
        whole_value(_claim("topic_of", "Dunmore", "The trial runs at four farms in Dunmore."))
        == "four farms in Dunmore"
    )
    assert (
        whole_value(_claim("topic_of", "kiln logs", "- Extra: kiln logs and the weekly sketches"))
        == "kiln logs and the weekly sketches"
    )
    assert (
        whole_value(_claim("project_title", "Loomwise", "Loomwise: a pattern planner for weavers"))
        == "Loomwise: a pattern planner for weavers"
    )


def test_two_parts_of_one_phrase_become_one_claim() -> None:
    quote = "KMR status: yellow: kiln delivery at risk."
    draft = DraftExtraction(
        document_kind="official",
        claims=[
            _claim("project_status", "yellow", quote),
            _claim("project_status", "kiln delivery at risk", quote),
        ],
    )
    assert [c.value for c in extend_values(draft).claims] == ["yellow: kiln delivery at risk"]


# --- exclusions --------------------------------------------------------------------------------


def test_policy_change_and_fragment_values_are_dropped() -> None:
    names: dict[str, str] = {}
    assert excluded(_claim("topic_of", "Safety rules apply to all studio work", "x"), names)
    assert excluded(_claim("topic_of", "kiln check moved one week", "x"), names)
    assert excluded(_claim("topic_of", "slower", "x"), names) == "fragment"
    assert excluded(_claim("topic_of", "could slip", "x"), names) == "fragment"
    assert excluded(_claim("topic_of", "after the final crit", "x"), names) == "fragment"
    assert excluded(_claim("topic_of", "kiln logs", "x"), names) is None
    assert excluded(_claim("topic_of", "€900", "x"), names) is None
    assert excluded(_claim("has_deadline", "kiln supplier delay", "x"), names) == "fragment"
    assert excluded(_claim("has_deadline", "end of the month", "x"), names) is None
    assert excluded(_claim("prefers_format", "shorter", "x"), names) == "fragment"


def test_a_name_that_only_refers_or_a_policy_role_is_dropped() -> None:
    names = {"e2": "Odo Brink", "e3": "Dr. Lena Kovac"}

    def role(obj: str, quote: str) -> DraftClaim:
        return DraftClaim.model_validate(
            {
                "subject": "e1",
                "predicate": "supervised_by",
                "object": obj,
                "chunk": "C1",
                "quote": quote,
                "confidence": 0.9,
            }
        )

    assert excluded(role("e2", "Prepared by Odo Brink."), names) == "name_only_refers"
    assert (
        excluded(
            role("e3", "Late work is not accepted without approval from Dr. Lena Kovac."), names
        )
        == "policy_wording"
    )
    assert excluded(role("e3", "Instructor: Dr. Lena Kovac."), names) is None


def test_checklist_items_not_marked_done_are_dropped() -> None:
    draft = DraftExtraction(
        document_kind="official",
        claims=[
            _claim(
                "topic_of", "tested on the spare kiln", "- Cooling plan tested on the spare kiln"
            ),
            _claim("topic_of", "signed off", "- [x] Budget signed off"),
        ],
    )
    out = drop_excluded(draft, title="Studio Opening Checklist")
    assert [c.value for c in out.claims] == ["signed off"]
    # the model's quote without the bullet: the chunk's line decides
    bare = _claim("topic_of", "tested on the spare kiln", "Cooling plan tested on the spare kiln")
    chunk = _chunk("Studio Opening Checklist\n- Cooling plan tested on the spare kiln")
    kept = drop_excluded(
        DraftExtraction(document_kind="official", claims=[bare]), [chunk], title="Checklist"
    )
    assert kept.claims == []
    assert len(drop_excluded(draft, title="Studio notes").claims) == 2


# --- the steps through finish_batch ---------------------------------------------------------


def test_no_steps_is_the_earlier_behaviour_and_steps_reach_the_verifier() -> None:
    draft = _draft(COURSE, _person("e2", "Dr. Lena Kovac"))
    document = ExtractionInput(
        title="GE-150 Glass Etching",
        chunks=[_chunk(OUTLINE)],
        anchor=datetime(2026, 2, 1, tzinfo=UTC),
        timezone="UTC",
        user_name="Someone Else",
        user_email=None,
    )
    before = finish_batch(draft, [_chunk(OUTLINE)], document)
    assert [c.predicate for c in before.claims] == [Predicate.EMAIL_OF]
    after = finish_batch(draft, [_chunk(OUTLINE)], document, steps=frozenset({"roles"}))
    assert [(c.predicate, c.value_display) for c in after.claims] == [
        (Predicate.EMAIL_OF, "lena.kovac@example.org"),
        (Predicate.SUPERVISED_BY, "Dr. Lena Kovac"),
    ]


# --- the value pass ----------------------------------------------------------------------------


def test_the_value_pass_adds_only_value_claims_and_their_entities() -> None:
    import json

    from autonoetic.clock import SimulatedClock
    from autonoetic.extraction.engine import extract
    from autonoetic.llm_gateway import DEFAULT_ROUTES, CallContext, LlmGateway
    from autonoetic.llm_gateway.adapters.stub import StubAdapter

    text = "Loom guild plan. The guild covers warp prep and natural dyes. Fee: €20 a term."
    guild = {
        "ref": "e1",
        "name": "Loom guild",
        "type": "organization",
        "chunk": "C1",
        "quote": "Loom guild plan.",
    }
    first = json.dumps({"document_kind": "official", "entities": [guild]})
    glean = json.dumps({"document_kind": "official"})
    values = json.dumps(
        {
            "document_kind": "official",
            "entities": [
                {
                    "ref": "n1",
                    "name": "spare",
                    "type": "project",
                    "chunk": "C1",
                    "quote": "Loom guild plan.",
                }
            ],
            "claims": [
                {
                    "subject": "e1",
                    "predicate": "topic_of",
                    "value": "warp prep and natural dyes",
                    "chunk": "C1",
                    "quote": "The guild covers warp prep and natural dyes.",
                    "confidence": 0.9,
                },
                {
                    "subject": "e1",
                    "predicate": "topic_of",
                    "value": "€20 a term",
                    "chunk": "C1",
                    "quote": "Fee: €20 a term.",
                    "confidence": 0.9,
                },
                {
                    "subject": "e1",
                    "predicate": "project_title",
                    "value": "Loom guild plan",
                    "chunk": "C1",
                    "quote": "Loom guild plan.",
                    "confidence": 0.9,
                },
                {
                    "subject": "e1",
                    "predicate": "event_time",
                    "date_text": "a term",
                    "chunk": "C1",
                    "quote": "Fee: €20 a term.",
                    "confidence": 0.9,
                },
            ],
            "commitments": [
                {
                    "description": "x",
                    "chunk": "C1",
                    "quote": "Fee: €20 a term.",
                    "confidence": 0.9,
                    "owner_confidence": 0.1,
                }
            ],
        }
    )
    stub = StubAdapter(replies=[first, glean, values])
    gateway = LlmGateway(
        adapters={"stub": stub},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    ctx = CallContext.synthetic(
        purpose="extraction", prompt_id="memory-extraction", prompt_version="2"
    )
    document = ExtractionInput(
        "Loom guild plan",
        [_chunk(text)],
        datetime(2026, 1, 1, tzinfo=UTC),
        "UTC",
        "Someone Else",
        None,
    )
    off = extract(gateway, ctx, document)
    assert off.batches[0].verification is not None
    assert off.batches[0].verification.claims == []

    stub = StubAdapter(replies=[first, glean, values])
    gateway = LlmGateway(
        adapters={"stub": stub},
        routes=DEFAULT_ROUTES,
        clock=SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC)),
    )
    on = extract(gateway, ctx, document, value_pass=True)
    verification = on.batches[0].verification
    assert verification is not None
    assert [c.value_display for c in verification.claims] == [
        "warp prep and natural dyes",
        "€20 a term",
    ]  # the title (G10), the date claim, the commitment and the unused entity are not taken
    assert verification.commitments == [] and [e.ref for e in verification.entities] == ["e1"]
    system = stub.requests[-1][1][1].content  # after the gateway's schema instruction
    assert "e1 (organization): Loom guild" in system and "topic_of" in system


# --- names -------------------------------------------------------------------------------------


def test_a_name_with_other_punctuation_is_reanchored_to_the_text() -> None:
    text = "ABC-12: Roof Works\nOwner: Ines Varga.\nABC-12 Roof Works was quoted twice?"
    works = {
        "ref": "e1",
        "name": "ABC-12 Roof Works",
        "type": "project",
        "chunk": "C1",
        "quote": "ABC-12 Roof Works",
    }
    out = reanchor_names(_draft(works), [_chunk(text)])
    assert [(e.name, e.quote) for e in out.entities] == [
        ("ABC-12 Roof Works", "ABC-12 Roof Works")
    ]  # written as is somewhere: unchanged
    text = "ABC-12: Roof Works\nOwner: Ines Varga."
    out = reanchor_names(_draft(works), [_chunk(text)])
    assert [(e.name, e.quote) for e in out.entities] == [
        ("ABC-12: Roof Works", "ABC-12: Roof Works")
    ]
    two = "ABC-12: Roof Works\nABC 12 - Roof Works"
    assert reanchor_names(_draft(works), [_chunk(two)]).entities[0].name == "ABC-12 Roof Works"


# --- tables ------------------------------------------------------------------------------------


def test_rows_of_a_when_and_where_table_become_events_with_their_place() -> None:
    text = (
        "Field trip plan\n"
        "Stop | When | Where\n"
        "Ferry out | Monday 4 May 2026, 08:10 | Gull Pier\n"
        "Lunch | Monday 4 May 2026, 12:30 | Kelp Cafe"
    )
    pier = {
        "ref": "e1",
        "name": "Gull Pier",
        "type": "organization",
        "chunk": "C1",
        "quote": "Ferry out | Monday 4 May 2026, 08:10 | Gull Pier",
    }
    lunch = {"ref": "e2", "name": "Lunch", "type": "event", "chunk": "C1", "quote": "Lunch"}
    out = add_row_events(_draft(pier, lunch), [_chunk(text)])
    assert [(e.ref, e.name, e.type.value, e.quote) for e in out.entities[2:]] == [
        ("t1", "Ferry out", "event", "Ferry out | Monday 4 May 2026, 08:10 | Gull Pier")
    ]  # "Lunch" was listed already
    claims = add_table_dates(out, [_chunk(text)]).claims
    assert {(c.subject, c.predicate.value, c.value or c.date_text) for c in claims} == {
        ("t1", "event_time", "Monday 4 May 2026, 08:10"),
        ("t1", "event_location", "Gull Pier"),
        ("e2", "event_time", "Monday 4 May 2026, 12:30"),
        ("e2", "event_location", "Kelp Cafe"),
    }
    no_place = "Plan\nStep | When\nKick-off | Monday 4 May 2026, 08:10"
    assert add_row_events(_draft(), [_chunk(no_place)]).entities == []


def test_a_date_with_other_separators_takes_the_quotes_wording() -> None:
    def dated(text: str, quote: str) -> DraftClaim:
        return DraftClaim.model_validate(
            {
                "subject": "e1",
                "predicate": "event_time",
                "date_text": text,
                "chunk": "C1",
                "quote": quote,
                "confidence": 0.9,
            }
        )

    quote = "- Kiln test: held on Sunday 3 May 2026, 11:30 in Shed 2"
    draft = DraftExtraction(
        document_kind="official",
        claims=[
            dated("Sunday 3 May 2026 at 11:30", quote),
            dated("Sunday 3 May 2026, 11:30", quote),
            dated("Monday 4 May 2026 at 11:30", quote),
        ],
    )
    assert [c.date_text for c in reanchor_dates(draft).claims] == [
        "Sunday 3 May 2026, 11:30",
        "Sunday 3 May 2026, 11:30",
        "Monday 4 May 2026 at 11:30",  # other words: left for the verifier to reject
    ]


def test_a_repeated_value_or_a_part_of_one_is_one_claim() -> None:
    text = (
        "- Covers glaze chemistry, kiln safety and firing logs\nRoom: Shed 2. Spare room: Shed 2."
    )
    first = _claim(
        "topic_of",
        "glaze chemistry, kiln safety and firing logs",
        "- Covers glaze chemistry, kiln safety and firing logs",
    )
    part = _claim("topic_of", "kiln safety", "Covers glaze chemistry, kiln safety and firing logs")
    room = _claim("event_location", "Shed 2", "Room: Shed 2.")
    other_place = _claim("event_location", "Shed 2", "Spare room: Shed 2.")
    draft = DraftExtraction(document_kind="official", claims=[first, part, room, other_place])
    out = drop_repeated_values(draft, [_chunk(text)])
    assert [c.quote for c in out.claims] == [first.quote, room.quote, other_place.quote]


def test_a_person_under_any_short_label_works_on_the_documents_subject() -> None:
    """The label's word is in no list ("Analyst"): the layout marks the role (G10)."""
    charter = (
        "Route Board: Project Charter\n\n"
        "Sponsor: Maya Fern. Analyst: Rina Sal.\n\n"
        "Attendees: Rina Sal and Omar Ked.\n\n"
        "Omar Ked asked about the budget."
    )
    project = {"ref": "e1", "name": "Route Board", "type": "project", "chunk": "C1"}
    draft = DraftExtraction.model_validate(
        {
            "document_kind": "official",
            "entities": [
                {**project, "quote": "Route Board"},
                _person("e2", "Maya Fern"),
                _person("e3", "Rina Sal"),
                _person("e4", "Omar Ked"),
            ],
            "claims": [],
        }
    )
    out = add_role_claims(draft, [_chunk(charter)])
    got = {(c.subject, c.predicate, c.object) for c in out.claims}
    assert ("e1", Predicate.SUPERVISED_BY, "e2") in got
    assert ("e3", Predicate.WORKS_ON, "e1") in got
    assert all("e4" not in (c.subject, c.object) for c in out.claims)  # attendance, prose


def test_a_date_is_not_a_status_and_a_todos_detail_is_not_a_claim() -> None:
    """G10: checks on the value's type and on where the quote sits, not on any wording."""
    assert only_a_date("Friday 13 March 2026, 12:00")
    assert only_a_date("Monday 6 April 2026, 09:00")
    assert not only_a_date("pilot live at two depots")
    assert not only_a_date("the week before the midterm evaluation")
    names: dict[str, str] = {}
    status = _claim("project_status", "Monday 6 April 2026, 09:00", "Monday 6 April 2026, 09:00")
    assert excluded(status, names) == "date_as_words"
    assert excluded(_claim("project_status", "data feed ready", "data feed ready"), names) is None
    note = "Book Seminar Room B for the midterm demo.\nThe demo is in Lab 4."
    draft = DraftExtraction.model_validate(
        {
            "document_kind": "official",
            "entities": [_person("e1", "Ada Lee")],
            "claims": [
                _claim("event_location", "Seminar Room B", "Seminar Room B").model_dump(),
                _claim("event_location", "Lab 4", "The demo is in Lab 4.").model_dump(),
            ],
            "commitments": [
                {
                    "description": "Book Seminar Room B for the midterm demo",
                    "chunk": "C1",
                    "quote": "Book Seminar Room B for the midterm demo.",
                    "confidence": 0.9,
                    "owner_confidence": 0.5,
                }
            ],
        }
    )
    kept = drop_excluded(draft, [_chunk(note)])
    assert [c.value for c in kept.claims] == ["Lab 4"]


def test_a_task_or_a_sentence_about_a_person_is_not_a_topic() -> None:
    """M3-21 step "values": a word claim that restates a commitment, or a topic opening with a
    person's name and going on, is dropped; a topic that is only a name is kept for roles."""
    draft = DraftExtraction.model_validate(
        {
            "document_kind": "official",
            "entities": [_person("e2", "Dr. Ada Lee"), _person("e3", "Oskar Brandt"), COURSE],
            "claims": [
                _claim(
                    "topic_of", "Polish the kiln shelves", "- Polish the kiln shelves."
                ).model_dump(),
                _claim(
                    "topic_of", "Ada Lee will glaze the samples", "Ada will glaze."
                ).model_dump(),
                _claim(
                    "topic_of", "Oskar will fire the kiln", "Oskar will fire the kiln"
                ).model_dump(),
                _claim("topic_of", "Oskar Brandt", "Contact: Oskar Brandt").model_dump(),
                _claim("topic_of", "three glaze tests", "three glaze tests").model_dump(),
                _claim("project_status", "Polish the kiln shelves", "x").model_dump(),
            ],
            "commitments": [
                {
                    "description": "Polish the kiln shelves.",
                    "chunk": "C1",
                    "quote": "Polish the kiln shelves",
                    "confidence": 0.9,
                    "owner_confidence": 0.5,
                }
            ],
        }
    )
    kept = drop_task_and_person_values(draft)
    assert [c.value for c in kept.claims] == ["Oskar Brandt", "three glaze tests"]
    # No commitment and no person: nothing to drop, the same draft back.
    plain = _draft(COURSE, claims=[_claim("topic_of", "Oskar will fire", "q").model_dump()])
    assert drop_task_and_person_values(plain) is plain


def test_a_relation_without_its_party_takes_the_one_its_quote_names() -> None:
    """M3-21 step "objects": members listed in the quote become one claim each; a person's
    supervised_by with no object is turned onto the one project its quote names."""
    members = "Group members: Piet Ruys, Odo Brink and Mara Quill."
    draft = _draft(
        COURSE,
        _person("e2", "Piet Ruys"),
        _person("e3", "Odo Brink"),
        _person("e4", "Mara Quill"),
        _person("e5", "Dr. Lena Kovac"),
        claims=[
            {
                "subject": "e1",
                "predicate": "member_of",
                "chunk": "C1",
                "quote": members,
                "confidence": 0.9,
            },
            {
                "subject": "e1",
                "predicate": "member_of",
                "object": "e3",
                "chunk": "C1",
                "quote": members,
                "confidence": 0.9,
            },
            {
                "subject": "e5",
                "predicate": "supervised_by",
                "chunk": "C1",
                "quote": "GE-150 Glass Etching is supervised by Dr. Lena Kovac.",
                "confidence": 0.9,
            },
            {
                "subject": "e5",
                "predicate": "supervised_by",
                "chunk": "C1",
                "quote": "Supervisor: Dr. Lena Kovac.",
                "confidence": 0.9,
            },
        ],
    )
    out = fill_missing_objects(draft)
    got = [(c.subject, c.predicate.value, c.object) for c in out.claims]
    assert got == [
        ("e1", "member_of", "e2"),
        ("e1", "member_of", "e4"),
        ("e1", "member_of", "e3"),
        ("e1", "supervised_by", "e5"),
        # No project in its quote: left as it was, for the roles step.
        ("e5", "supervised_by", None),
    ]
    whole = _draft(
        COURSE,
        claims=[
            {
                "subject": "e1",
                "predicate": "member_of",
                "object": "e1",
                "chunk": "C1",
                "quote": "q",
                "confidence": 0.9,
            }
        ],
    )
    assert fill_missing_objects(whole) is whole
