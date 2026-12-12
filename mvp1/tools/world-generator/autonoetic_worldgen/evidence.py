"""Ledger placeholders for any source, seeded identifiers and the evidence checks (F12).

MVP 1 renders templates per document version (``text.py``). MVP 2 items are emails and Drive
files, so the source a statement must name is passed in: ``gmail:<thread>/<key>`` or
``drive:<file key>@<version>``. The placeholder grammar is the same as MVP 1's.

Every random-looking value (Gmail message IDs, ``Message-ID`` headers, Drive file IDs, the
signature style of a message) comes from :class:`Seeded`: a SHA-256 of the world's seed and the
item's own key. Same seed, same bytes; and adding a message never changes another one's IDs.
"""

import contextlib
import hashlib
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from autonoetic_worldgen.audit import accepted, reserved
from autonoetic_worldgen.checks import DATE_LIKE
from autonoetic_worldgen.spec import Block, WorldSpecBundle
from autonoetic_worldgen.text import (
    BLOCK_SEPARATOR,
    CELL_SEPARATOR,
    PLACEHOLDER,
    RenderedBlock,
    Span,
    SpanKind,
    TemplateError,
    Transcript,
)

PARAGRAPH_SEPARATOR = "\n\n"
_BASE32 = "abcdefghijklmnopqrstuvwxyz234567"
_DRIVE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


class Seeded:
    """Deterministic values from the world's seed and an item key."""

    def __init__(self, seed: int) -> None:
        self.seed = seed

    def digest(self, *parts: str) -> bytes:
        return hashlib.sha256("|".join([str(self.seed), *parts]).encode("utf-8")).digest()

    def hex(self, *parts: str, length: int = 16) -> str:
        return self.digest(*parts).hex()[:length]

    def token(self, *parts: str, length: int = 24) -> str:
        number = int.from_bytes(self.digest(*parts), "big")
        out = []
        for _ in range(length):
            number, index = divmod(number, 32)
            out.append(_BASE32[index])
        return "".join(out)

    def drive_id(self, *parts: str) -> str:
        """A Drive-style file ID: ``1`` and 32 URL-safe characters."""
        number = int.from_bytes(self.digest("drive-id", *parts), "big")
        out = ["1"]
        for _ in range(32):
            number, index = divmod(number, 64)
            out.append(_DRIVE_ALPHABET[index])
        return "".join(out)

    def rng(self, *parts: str) -> random.Random:
        return random.Random(int.from_bytes(self.digest(*parts)[:8], "big"))  # noqa: S311


def resolve(
    bundle: WorldSpecBundle, source: str, key: str
) -> tuple[str, SpanKind, str, str | None]:
    """A placeholder's value as ``source`` states it: (value, span kind, ref, detail)."""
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
        if person is not None and part == "initials":  # "Y. Darwish" (DS5a identity gold)
            return initials(person.name), "entity", ref, "person"
        if person is not None and part.startswith("nickname="):  # "{{@vikram:nickname=Vik}}"
            nickname = part.removeprefix("nickname=").strip()
            if not nickname or nickname == person.name:
                raise TemplateError(f"{source}: {{{{{key}}}}} needs a nickname")
            return nickname, "entity", ref, "person"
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
        raise TemplateError(f"{source}: the ledger has no statement of {key!r} here")
    return statement.display, "fact", key, None


TITLES = ("Dr. ", "Prof. ", "Mr. ", "Ms. ", "Mrs. ")


def initials(name: str) -> str:
    """A person's name as an initial and surname: "Dr. Yousef Darwish" -> "Y. Darwish"."""
    bare = name
    for title in TITLES:
        bare = bare.removeprefix(title)
    first, _, rest = bare.partition(" ")
    if not rest:
        raise TemplateError(f"{name!r} has no surname to write with an initial")
    return f"{first[0]}. {rest}"


def alias_form(name: str, written: str) -> str | None:
    """How ``written`` names the person called ``name``: ``initials``, ``nickname`` or None
    (the name itself). A nickname is any other form a template gives the person."""
    if written == name:
        return None
    try:
        if written == initials(name):
            return "initials"
    except TemplateError:
        pass
    return "nickname"


def render_template(
    bundle: WorldSpecBundle, source: str, template: str, offset: int
) -> tuple[str, list[Span]]:
    """One template string; spans are offsets from ``offset``."""
    out: list[str] = []
    spans: list[Span] = []
    position = length = 0
    for match in PLACEHOLDER.finditer(template):
        literal = template[position : match.start()]
        out.append(literal)
        length += len(literal)
        value, kind, ref, detail = resolve(bundle, source, match.group(1).strip())
        start = offset + length
        spans.append(Span(kind, ref, start, start + len(value), value, detail))
        out.append(value)
        length += len(value)
        position = match.end()
    out.append(template[position:])
    return "".join(out), spans


def render_paragraphs(
    bundle: WorldSpecBundle, source: str, paragraphs: Iterable[str], offset: int = 0
) -> tuple[str, list[Span]]:
    """Paragraph templates joined by a blank line."""
    texts: list[str] = []
    spans: list[Span] = []
    cursor = offset
    for index, template in enumerate(paragraphs):
        if index:
            cursor += len(PARAGRAPH_SEPARATOR)
        text, found = render_template(bundle, source, template, cursor)
        texts.append(text)
        spans.extend(found)
        cursor += len(text)
    return PARAGRAPH_SEPARATOR.join(texts), spans


def render_blocks(
    bundle: WorldSpecBundle, source: str, doc_id: str, version: int, blocks: Iterable[Block]
) -> Transcript:
    """Document blocks to a transcript, as MVP 1's ``text.render_version`` does (headings and
    paragraphs as written, list items with ``"- "``, table cells joined by ``" | "``, blocks
    joined by a blank line), with placeholders resolved for ``source``."""
    transcript = Transcript(doc_id, version)
    parts: list[str] = []
    offset = 0
    for block in blocks:
        if parts:
            offset += len(BLOCK_SEPARATOR)
        if block.row is not None:
            cells: list[str] = []
            cell_offset = offset
            for index, cell in enumerate(block.row):
                if index:
                    cell_offset += len(CELL_SEPARATOR)
                text, spans = render_template(bundle, source, cell, cell_offset)
                cells.append(text)
                transcript.spans.extend(spans)
                cell_offset += len(text)
            rendered = RenderedBlock("row", CELL_SEPARATOR.join(cells), tuple(cells))
        else:
            kind: Literal["h", "p", "li"] = (
                "h" if block.h is not None else "p" if block.p is not None else "li"
            )
            prefix = "- " if kind == "li" else ""
            template = block.h or block.p or block.li or ""
            text, spans = render_template(bundle, source, template, offset + len(prefix))
            transcript.spans.extend(spans)
            rendered = RenderedBlock(kind, prefix + text)
        transcript.blocks.append(rendered)
        parts.append(rendered.text)
        offset += len(rendered.text)
    transcript.text = BLOCK_SEPARATOR.join(parts)
    return transcript


@dataclass(frozen=True)
class Item:
    """One rendered MVP 2 item's canonical text and spans, with where it is visible."""

    source: str  # gmail:<thread>/<key> or drive:<file>@<version>
    transcript: Transcript
    visible: bool  # in a selected label or a picked file when the account is connected


def check_spans(items: Iterable[Item]) -> list[str]:
    """Every span quotes exactly its value."""
    problems = []
    for item in items:
        for span in item.transcript.spans:
            if item.transcript.quote(span) != span.text:
                problems.append(f"{item.source}: span drift {span}")
    return problems


def check_aliases(bundle: WorldSpecBundle, items: Iterable[Item]) -> list[str]:
    """Initials and nicknames (DS5a): a person has one nickname, and no alias is another
    person's name, first name, initials or nickname (or it would ground a wrong merge)."""
    people = {p.person_id: p for p in bundle.persona.people}
    nicknames: dict[str, set[str]] = {}
    owners: dict[str, set[str]] = {}
    for item in items:
        for span in item.transcript.spans:
            person = people.get(span.ref) if span.kind == "entity" else None
            if person is None or person.role_mailbox:
                continue
            form = alias_form(person.name, span.text)
            if form is None:
                continue
            owners.setdefault(span.text, set()).add(person.person_id)
            if form == "nickname":
                nicknames.setdefault(person.person_id, set()).add(span.text)
    problems = [
        f"{ref}: more than one nickname ({', '.join(sorted(names))})"
        for ref, names in sorted(nicknames.items())
        if len(names) > 1
    ]
    for alias, refs in sorted(owners.items()):
        if len(refs) > 1:
            problems.append(f"alias {alias!r} names {len(refs)} people: {', '.join(sorted(refs))}")
            continue
        (ref,) = refs
        for other in people.values():
            if other.person_id == ref:
                continue
            taken = {other.name, other.name.split()[0]}
            for title in TITLES:
                taken.add(other.name.removeprefix(title).split()[0])
            with contextlib.suppress(TemplateError):
                taken.add(initials(other.name))
            if alias in taken:
                problems.append(f"alias {alias!r} of {ref} is also how {other.person_id} is named")
    return problems


def check_text(bundle: WorldSpecBundle, items: Iterable[Item]) -> list[str]:
    """No unplanned dates or literal names: as MVP 1's text check, over MVP 2 items. Spans of
    kind ``header`` (a forwarded message's header block, written by the builder) cover dates
    and names too."""
    problems: list[str] = []
    names = {p.name for p in bundle.persona.people}
    codes = {p.code for p in bundle.persona.projects if p.code}
    for item in items:
        transcript = item.transcript

        def covered(
            start: int, end: int, kinds: tuple[str, ...], t: Transcript = transcript
        ) -> bool:
            return any(s.kind in kinds and s.start <= start and end <= s.end for s in t.spans)

        for match in DATE_LIKE.finditer(transcript.text):
            if not covered(match.start(), match.end(), ("fact", "commitment", "header")):
                problems.append(f"{item.source}: unplanned date or time {match.group(0)!r}")
        for name in names | codes:
            for match in re.finditer(re.escape(name), transcript.text):
                if not covered(
                    match.start(),
                    match.end(),
                    ("entity", "mention", "commitment", "fact", "header"),
                ):
                    problems.append(f"{item.source}: {name!r} written literally; use a placeholder")
    return problems


def check_statements(
    bundle: WorldSpecBundle, items: dict[str, Item], prefixes: tuple[str, ...]
) -> list[str]:
    """Gold → evidence: every statement or commitment that names an MVP 2 source is stated in
    that item (and the resolver already refuses a value the ledger does not place there)."""
    problems: list[str] = []
    for fact in bundle.ledger.facts:
        for statement in fact.statements:
            for source in statement.stated_in:
                if not source.startswith(prefixes):
                    continue
                item = items.get(source)
                if item is None:
                    problems.append(f"{fact.fact_id}: {source} does not exist")
                elif not any(
                    s.kind == "fact" and s.ref == fact.fact_id for s in item.transcript.spans
                ):
                    problems.append(f"{fact.fact_id}: planned in {source} but not stated there")
    for commitment in bundle.ledger.commitments:
        for source in commitment.stated_in:
            if not source.startswith(prefixes):
                continue
            item = items.get(source)
            if item is None or not any(
                s.kind == "commitment" and s.ref == commitment.commitment_id
                for s in item.transcript.spans
            ):
                problems.append(f"{commitment.commitment_id}: not stated in {source}")
    return problems


def unreserved(addresses: Iterable[str]) -> list[str]:
    """Addresses whose domain is not reserved (RFC 2606) or accepted (``example.edu``)."""
    found = []
    for address in addresses:
        domain = address.rsplit("@", 1)[-1]
        if "@" not in address or not (reserved(domain) or accepted(domain)):
            found.append(address)
    return sorted(set(found))
