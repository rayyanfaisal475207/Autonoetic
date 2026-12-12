"""Evaluation cases (§5.5) and extraction gold (DS2) derived from the ledger and transcripts."""

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime

from autonoetic_contracts.extraction import EntityType, Predicate
from autonoetic_contracts.worlds import (
    CalendarEvidence,
    CaseCategory,
    CorrectionEvidence,
    DocumentEvidence,
    EvalCase,
    ExtractionGoldSpan,
    GoldEvidence,
    GoldSpanKind,
)

from autonoetic_worldgen.checks import Transcripts
from autonoetic_worldgen.spec import CaseSpec, WorldSpecBundle
from autonoetic_worldgen.state import WorldState
from autonoetic_worldgen.text import Span

AUTO_FORBID = {
    CaseCategory.CURRENT_AFTER_CHANGE,
    CaseCategory.FALSE_PREMISE,
    CaseCategory.AFTER_CORRECTION,
    CaseCategory.AFTER_DELETION,
}


def _evidence(transcripts: Transcripts, fact_id: str, sources: list[str]) -> list[GoldEvidence]:
    evidence: list[GoldEvidence] = []
    for source in sources:
        if source.startswith("calendar:"):
            continue
        doc_id, _, version = source.partition("@")
        transcript = transcripts[(doc_id, int(version))]
        for span in transcript.spans:
            if span.kind == "fact" and span.ref == fact_id:
                evidence.append(
                    DocumentEvidence(
                        doc_id=doc_id,
                        version=int(version),
                        char_start=span.start,
                        char_end=span.end,
                        quote=span.text,
                    )
                )
    return evidence


def build_case(
    bundle: WorldSpecBundle, state: WorldState, transcripts: Transcripts, spec: CaseSpec
) -> EvalCase:
    answers: list[str] = []
    evidence: list[GoldEvidence] = []
    forbidden = list(spec.forbidden)
    for fact_id in spec.facts:
        resolution = state.resolve(fact_id, spec.at_step)
        if spec.historical:
            statement, sources = resolution.previous[0]
            answers.append(statement.display)
            evidence += _evidence(transcripts, fact_id, sources)
            continue
        if resolution.correction is not None:
            answers.append(resolution.correction.corrected_value or "")
            evidence.append(CorrectionEvidence(step=resolution.correction.step, fact_id=fact_id))
        else:
            for statement, sources in resolution.current:
                if resolution.status == "current" and statement.display not in answers:
                    answers.append(statement.display)
                evidence += _evidence(transcripts, fact_id, sources)
        if spec.category in AUTO_FORBID:
            stale = [s.display for s, _ in resolution.outranked + resolution.previous]
            if resolution.correction is not None:
                stale += [s.display for s, _ in resolution.current]
            # A written answer that names the old value ("it was £500") must not fail on it.
            forbidden += [
                v
                for v in stale
                if v not in answers and v not in forbidden and v not in (spec.answer or "")
            ]
    for ref in spec.calendar:
        evidence.append(CalendarEvidence(calendar_id=ref["calendar_id"], event_id=ref["event_id"]))
    if spec.expect == "abstain":
        evidence, answers = [], []
    gold = spec.answer or ("; ".join(answers) if answers else None)
    return EvalCase(
        case_id=f"{bundle.world.world_id}-{spec.id}",
        world_id=bundle.world.world_id,
        partition=bundle.world.partition,
        time_point=spec.at_step,
        language=spec.language,
        category=spec.category,
        difficulty=spec.difficulty,
        severity=spec.severity,
        question=spec.question,
        expected_behaviour=spec.expect,
        gold_answer=gold if spec.expect != "abstain" else None,
        acceptable_variants=spec.variants,
        forbidden_claims=forbidden,
        gold_evidence=evidence,
        preconditions=spec.preconditions or f"after timeline step {spec.at_step}",
        notes=spec.notes,
    )


def build_cases(
    bundle: WorldSpecBundle, state: WorldState, transcripts: Transcripts
) -> list[EvalCase]:
    return [build_case(bundle, state, transcripts, spec) for spec in bundle.cases]


def _value_text(value: object) -> str:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


_TITLES = ("Dr. ", "Prof. ", "Mr. ", "Ms. ", "Mrs. ")

_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DUE_TEXT = re.compile(
    rf"(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) )?"
    rf"\d{{1,2}} (?:{_MONTHS})(?: \d{{4}})?"
)


def _mentions(
    bundle: WorldSpecBundle, text: str, refs: list[str | None]
) -> list[tuple[int, int, str, EntityType]]:
    """Where the people and projects ``refs`` are named inside a claim value or commitment.

    A placeholder that states a fact or a commitment replaces the entity placeholder, so a
    name inside it (a supervisor, a commitment's owner) would otherwise have no entity span.
    A person is found by full name, else by first name (commitments say "Ali will …").
    """
    found: list[tuple[int, int, str, EntityType]] = []
    for ref in dict.fromkeys(r for r in refs if r):
        person = next((p for p in bundle.persona.people if p.person_id == ref), None)
        if person is not None:
            bare = person.name
            for title in _TITLES:
                bare = bare.removeprefix(title)
            for name in (person.name, bare, bare.split()[0]):
                match = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)
                if match:
                    entity_type = (
                        EntityType.ORGANIZATION if person.role_mailbox else EntityType.PERSON
                    )
                    found.append((match.start(), match.end(), ref, entity_type))
                    break
            continue
        project = next((p for p in bundle.persona.projects if p.project_id == ref), None)
        if project is None:
            continue
        for label in (project.title, project.code):
            match = re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text) if label else None
            if match:
                found.append((match.start(), match.end(), ref, EntityType.PROJECT))
                break
    return sorted(found)


def build_gold(bundle: WorldSpecBundle, transcripts: Transcripts) -> list[ExtractionGoldSpan]:
    spans: list[ExtractionGoldSpan] = []
    for (doc_id, version), transcript in sorted(transcripts.items()):
        source = f"{doc_id}@{version}"
        spans += transcript_gold(bundle, transcript.spans, doc_id, version, source)
    return spans


def transcript_gold(
    bundle: WorldSpecBundle,
    rendered: Iterable[Span],
    doc_id: str,
    version: int,
    span_prefix: str,
    origin: Callable[[Span], str] | None = None,
) -> list[ExtractionGoldSpan]:
    """The extraction gold of one text's spans (the DS2 rule).

    ``origin`` names the source whose ledger statement a fact span is; by default the text's
    own ``doc_id@version``. An email that forwards another states the original's statements.
    """
    world_id = bundle.world.world_id
    own = f"{doc_id}@{version}"
    spans: list[ExtractionGoldSpan] = []
    for index, span in enumerate(rendered):
        source = origin(span) if origin is not None else own
        refs: list[str | None] = []
        base = {
            "span_id": f"{span_prefix}#{index:03d}",
            "world_id": world_id,
            "doc_id": doc_id,
            "version": version,
            "char_start": span.start,
            "char_end": span.end,
            "quote": span.text,
        }
        if span.kind in ("mention", "header"):  # a name that only refers; a forward's header
            continue
        if span.kind == "entity":
            entity_type = {
                "person": EntityType.PERSON,
                "organization": EntityType.ORGANIZATION,
            }.get(span.detail or "", EntityType.PROJECT)
            spans.append(
                ExtractionGoldSpan(
                    **base,
                    kind=GoldSpanKind.ENTITY,
                    entity_type=entity_type,
                    entity_ref=span.ref,
                )
            )
        elif span.kind == "email":
            spans.append(
                ExtractionGoldSpan(
                    **base,
                    kind=GoldSpanKind.CLAIM,
                    predicate=Predicate.EMAIL_OF,
                    entity_ref=span.ref,
                    value=span.text,
                )
            )
        elif span.kind == "commitment":
            commitment = next(c for c in bundle.ledger.commitments if c.commitment_id == span.ref)
            spans.append(
                ExtractionGoldSpan(
                    **base,
                    kind=GoldSpanKind.COMMITMENT,
                    entity_ref=commitment.owner,
                    value=commitment.due or None,
                )
            )
            refs = [commitment.owner, commitment.counterparty]
            due_text = _DUE_TEXT.findall(span.text) if commitment.due else []
            if len(due_text) == 1:  # "… by Friday 6 February": the due date is a date span
                start = span.text.index(due_text[0])
                spans.append(
                    ExtractionGoldSpan(
                        **{
                            **base,
                            "span_id": f"{span_prefix}#{index:03d}.d1",
                            "char_start": span.start + start,
                            "char_end": span.start + start + len(due_text[0]),
                            "quote": due_text[0],
                        },
                        kind=GoldSpanKind.DATE,
                        entity_ref=commitment.owner or bundle.persona.self_id,
                        predicate=Predicate.DUE_DATE,
                        value=commitment.due,
                    )
                )
        else:
            fact = bundle.fact(span.ref)
            statement = next(s for s in fact.statements if source in s.stated_in)
            is_date = isinstance(statement.value, datetime | date)
            spans.append(
                ExtractionGoldSpan(
                    **base,
                    kind=GoldSpanKind.DATE if is_date else GoldSpanKind.CLAIM,
                    fact_id=fact.fact_id,
                    entity_ref=fact.subject if fact.subject != "self" else bundle.persona.self_id,
                    predicate=fact.predicate,
                    value=_value_text(statement.value),
                )
            )
            value = statement.value if isinstance(statement.value, str) else None
            refs = [value, fact.subject]
        if span.kind in ("fact", "commitment"):
            for number, (start, end, ref, entity_type) in enumerate(
                _mentions(bundle, span.text, refs), start=1
            ):
                spans.append(
                    ExtractionGoldSpan(
                        **{
                            **base,
                            "span_id": f"{span_prefix}#{index:03d}.e{number}",
                            "char_start": span.start + start,
                            "char_end": span.start + end,
                            "quote": span.text[start:end],
                        },
                        kind=GoldSpanKind.ENTITY,
                        entity_type=entity_type,
                        entity_ref=ref,
                    )
                )
    return spans
