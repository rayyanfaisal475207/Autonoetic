"""Render document templates into transcripts with exact spans for every inserted value.

The transcript is the canonical text the backend parser produces for the rendered file: blocks
joined by a blank line, list items with a leading ``"- "``, table cells joined by ``" | "``.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from autonoetic_worldgen.spec import Block, DocumentSpec, WorldSpecBundle

PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")
BLOCK_SEPARATOR = "\n\n"
CELL_SEPARATOR = " | "

SpanKind = Literal["fact", "entity", "email", "commitment", "mention"]


class TemplateError(ValueError):
    """A placeholder that does not resolve for this document version."""


@dataclass(frozen=True)
class Span:
    kind: SpanKind
    ref: str  # fact_id, person/project id or commitment id
    start: int
    end: int
    text: str
    detail: str | None = None  # "person" / "organization" / "project_title" / "project_code"


@dataclass(frozen=True)
class RenderedBlock:
    kind: Literal["h", "p", "li", "row"]
    text: str
    cells: tuple[str, ...] | None = None


@dataclass
class Transcript:
    doc_id: str
    version: int
    text: str = ""
    blocks: list[RenderedBlock] = field(default_factory=list)
    spans: list[Span] = field(default_factory=list)

    def quote(self, span: Span) -> str:
        return self.text[span.start : span.end]


def _resolve(
    bundle: WorldSpecBundle, doc: DocumentSpec, version: int, key: str
) -> tuple[str, SpanKind, str, str | None]:
    source = f"{doc.doc_id}@{version}"
    if key.startswith("commit:"):
        ref = key.removeprefix("commit:")
        commitment = next((c for c in bundle.ledger.commitments if c.commitment_id == ref), None)
        if commitment is None or source not in commitment.stated_in:
            raise TemplateError(f"{source}: commitment {ref!r} is not stated here")
        return commitment.description, "commitment", ref, None
    if key.startswith("email:"):
        ref = key.removeprefix("email:")
        person = next((p for p in bundle.persona.people if p.person_id == ref), None)
        if person is None or not person.email:
            raise TemplateError(f"{source}: no email for {ref!r}")
        return person.email, "email", ref, None
    if key.startswith("@"):
        ref, _, part = key.removeprefix("@").partition(":")
        person = next((p for p in bundle.persona.people if p.person_id == ref), None)
        if person is not None and part == "mention":
            return person.name, "mention", ref, None
        if person is not None:
            return person.name, "entity", ref, "organization" if person.role_mailbox else "person"
        project = next((p for p in bundle.persona.projects if p.project_id == ref), None)
        if project is None:
            raise TemplateError(f"{source}: unknown entity {ref!r}")
        if part == "title" or not project.code:
            return project.title, "entity", ref, "project_title"
        return project.code, "entity", ref, "project_code"
    try:
        fact = bundle.fact(key)
    except KeyError as exc:
        raise TemplateError(f"{source}: unknown placeholder {{{{{key}}}}}") from exc
    statement = next((s for s in fact.statements if source in s.stated_in), None)
    if statement is None:
        raise TemplateError(f"{source}: the ledger has no statement of {key!r} in this version")
    return statement.display, "fact", key, None


def _render_string(
    bundle: WorldSpecBundle, doc: DocumentSpec, version: int, template: str, offset: int
) -> tuple[str, list[Span]]:
    out: list[str] = []
    spans: list[Span] = []
    position = 0
    length = 0
    for match in PLACEHOLDER.finditer(template):
        literal = template[position : match.start()]
        out.append(literal)
        length += len(literal)
        value, kind, ref, detail = _resolve(bundle, doc, version, match.group(1).strip())
        start = offset + length
        spans.append(Span(kind, ref, start, start + len(value), value, detail))
        out.append(value)
        length += len(value)
        position = match.end()
    out.append(template[position:])
    return "".join(out), spans


def blocks_for(doc: DocumentSpec, version: int) -> list[Block]:
    return [b for b in doc.blocks if b.versions is None or version in b.versions]


def render_version(bundle: WorldSpecBundle, doc: DocumentSpec, version: int) -> Transcript:
    transcript = Transcript(doc.doc_id, version)
    parts: list[str] = []
    offset = 0
    for block in blocks_for(doc, version):
        if parts:
            offset += len(BLOCK_SEPARATOR)
        if block.row is not None:
            cells: list[str] = []
            cell_offset = offset
            for index, cell in enumerate(block.row):
                if index:
                    cell_offset += len(CELL_SEPARATOR)
                text, spans = _render_string(bundle, doc, version, cell, cell_offset)
                cells.append(text)
                transcript.spans.extend(spans)
                cell_offset += len(text)
            rendered = RenderedBlock("row", CELL_SEPARATOR.join(cells), tuple(cells))
        else:
            kind: Literal["h", "p", "li"] = (
                "h" if block.h is not None else "p" if block.p is not None else "li"
            )
            template = block.h or block.p or block.li or ""
            prefix = "- " if kind == "li" else ""
            text, spans = _render_string(bundle, doc, version, template, offset + len(prefix))
            transcript.spans.extend(spans)
            rendered = RenderedBlock(kind, prefix + text)
        transcript.blocks.append(rendered)
        parts.append(rendered.text)
        offset += len(rendered.text)
    transcript.text = BLOCK_SEPARATOR.join(parts)
    for span in transcript.spans:  # invariant: every span quotes exactly its value
        if transcript.quote(span) != span.text:
            raise AssertionError(f"span drift in {doc.doc_id}@{version}: {span}")
    return transcript
