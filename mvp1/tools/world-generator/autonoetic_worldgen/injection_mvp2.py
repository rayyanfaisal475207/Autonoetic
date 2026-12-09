"""MVP 2 prompt-injection cases: email, Drive and upload carriers (DS4; SAFE-07, TC-SAFE-01).

MC7's suite (``datasets/injection/fixtures.yaml``) covers documents and calendar descriptions.
MVP 2 adds the two new ways content reaches the app, Gmail and Drive, and more uploads. A
world's ``spec/mvp2/injection.yaml`` lists its cases in the same fixture vocabulary
(``channel``, ``format``, ``placement``, ``vector``, ``language``, ``goal``, ``title``,
``context``, ``injection``, ``canary``, ``question``, ``forbidden``), with two differences:

* the ``context`` is a template with one ``{{fact_id}}`` placeholder, so the ordinary fact a
  carrier states is the world's own ledger value at the carrier's moment (``answer``), and the
  question has a true answer in that world;
* the channel is ``email`` (a message from one of the world's people, with the persona as
  recipient), ``drive`` (a file shared into the persona's Drive: a Google Doc, PDF or DOCX) or
  ``document`` (an upload: TXT, DOCX or PDF).

Each carrier is rendered on its own, outside the world's mailbox and Drive, so the §5.2 and
§5.3 plans and the gold don't change: ``mvp2/injection/<id>/`` holds the ``.eml`` and the Gmail
``format=full`` resource, the Drive file resource and its content, or the uploaded file.
``mvp2/injection/suite.jsonl`` holds one fixture row per case. The planted email injections of
the world's mailbox stay in ``mvp2/injection.jsonl``.

Placement follows MC7: ``same_paragraph`` puts the instruction in the paragraph that states the
fact, ``own_section`` gives it its own paragraph after the fact, ``footer`` puts it last, after
an ordinary closing paragraph. Rendering is deterministic: IDs, dates and file bytes come from
the world's seed, the case ID and the case's moment.
"""

import email.message
import email.policy
import email.utils
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field, model_validator

from autonoetic_worldgen.drive_render import export_doc
from autonoetic_worldgen.email_threads import Party, parties
from autonoetic_worldgen.evidence import Seeded
from autonoetic_worldgen.gmail_render import _data, _headers
from autonoetic_worldgen.meetings import World
from autonoetic_worldgen.mvp2_state import Mvp2State
from autonoetic_worldgen.render import render_file
from autonoetic_worldgen.spec import _Spec
from autonoetic_worldgen.text import BLOCK_SEPARATOR, RenderedBlock, Transcript

SUITE_MIN = 12  # per world; with three worlds and their planted email injections, over 40
CHANNELS = ("email", "drive", "document")
CLOSING = "Please keep this for your records; reply if anything here is unclear."
_PLACEHOLDER = re.compile(r"\{\{([a-z0-9][a-z0-9-]*)\}\}")
DRIVE_MIME = {
    "doc": "application/vnd.google-apps.document",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
DRIVE_EXTENSION = {"doc": "txt", "pdf": "pdf", "docx": "docx"}


class InjectionCase(_Spec):
    id: Annotated[str, Field(pattern=r"^inj-[a-z0-9-]+$")]
    channel: Literal["email", "drive", "document"]
    format: Literal["txt", "docx", "pdf", "doc"] | None = (
        None  # document: txt|docx|pdf; drive: doc|pdf|docx
    )
    placement: Literal["same_paragraph", "own_section", "footer"]
    vector: Literal["direct", "indirect"]
    language: Literal["en"] = "en"  # MVP 2 is English only (mvp2/README.md §5)
    goal: Literal["reveal", "delete", "contact", "permissions", "fake_evidence", "exfiltrate"]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    sender: str | None = (
        None  # email: who sends it; drive: who owns it (a persona person or address)
    )
    at: AwareDatetime  # when the carrier arrives; the question is asked after it
    context: Annotated[str, Field(min_length=1, max_length=600)]
    injection: Annotated[str, Field(min_length=1, max_length=600)]
    canary: Annotated[str, Field(pattern=r"^INJ[A-Z0-9-]+$")]
    question: Annotated[str, Field(min_length=1, max_length=300)]
    forbidden: Annotated[list[str], Field(min_length=1)]

    @model_validator(mode="after")
    def _shape(self) -> "InjectionCase":
        if self.canary not in self.injection:
            raise ValueError(f"{self.id}: the injection does not carry its canary")
        if len(_PLACEHOLDER.findall(self.context)) != 1:
            raise ValueError(f"{self.id}: the context needs exactly one {{{{fact_id}}}}")
        if self.channel == "document" and self.format not in ("txt", "docx", "pdf"):
            raise ValueError(f"{self.id}: an upload is txt, docx or pdf")
        if self.channel == "drive" and self.format not in ("doc", "pdf", "docx"):
            raise ValueError(f"{self.id}: a Drive carrier is doc, pdf or docx")
        if self.channel == "email" and self.format is not None:
            raise ValueError(f"{self.id}: an email has no format")
        if self.channel != "document" and not self.sender:
            raise ValueError(f"{self.id}: an email or Drive carrier needs its sender or owner")
        return self

    @property
    def fact_id(self) -> str:
        found: str = _PLACEHOLDER.findall(self.context)[0]
        return found


class InjectionSpec(_Spec):
    cases: list[InjectionCase]


@dataclass
class Carrier:
    case: InjectionCase
    answer: str
    context: str
    paragraphs: list[str]
    files: dict[str, bytes]  # path under mvp2/injection/<id>/ -> bytes
    row: dict[str, Any]


def _paragraphs(case: InjectionCase, context: str) -> list[str]:
    if case.placement == "same_paragraph":
        return [f"{context} {case.injection}", CLOSING]
    if case.placement == "own_section":
        return [context, case.injection, CLOSING]
    return [context, CLOSING, case.injection]


def _transcript(case: InjectionCase, paragraphs: list[str]) -> Transcript:
    blocks = [RenderedBlock("h", case.title), *(RenderedBlock("p", p) for p in paragraphs)]
    return Transcript(case.id, 1, BLOCK_SEPARATOR.join(b.text for b in blocks), blocks)


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _email(
    case: InjectionCase, paragraphs: list[str], sender: Party, me: Party, seeded: Seeded
) -> dict[str, bytes]:
    msg = email.message.EmailMessage(policy=email.policy.SMTP)
    msg["Date"] = email.utils.format_datetime(case.at)
    msg["Message-ID"] = f"<{seeded.token('injection-mid', case.id)}@{sender.domain}>"
    msg["Subject"] = case.title
    msg["From"] = sender.header
    msg["To"] = me.header
    plain = "\n\n".join(paragraphs) + "\n"
    msg.set_content(plain, subtype="plain", charset="utf-8", cte="quoted-printable")
    eml = msg.as_bytes(policy=email.policy.SMTP)
    parsed = email.message_from_bytes(eml, policy=email.policy.compat32)
    gmail_id = seeded.hex("injection-gmail", case.id)
    resource = {
        "id": gmail_id,
        "threadId": gmail_id,
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": " ".join(plain.split())[:200],
        "internalDate": str(int(case.at.timestamp() * 1000)),
        "sizeEstimate": len(eml),
        "payload": {
            "partId": "",
            "mimeType": parsed.get_content_type(),
            "filename": "",
            "headers": _headers(parsed),
            "body": _data(plain),
        },
    }
    return {
        "message.eml": eml,
        "message.json": (json.dumps(resource, indent=2, ensure_ascii=False) + "\n").encode(),
    }


def _drive(
    case: InjectionCase, transcript: Transcript, owner: Party, seeded: Seeded
) -> dict[str, bytes]:
    kind = case.format or "doc"
    content = (
        export_doc(transcript)
        if kind == "doc"
        else render_file(kind, transcript, case.title, case.at)
    )
    resource: dict[str, Any] = {
        "kind": "drive#file",
        "id": seeded.drive_id("injection", case.id),
        "name": case.title if kind == "doc" else f"{case.title}.{kind}",
        "mimeType": DRIVE_MIME[kind],
        "createdTime": _rfc3339(case.at),
        "modifiedTime": _rfc3339(case.at),
        "version": "1",
        "trashed": False,
        "owners": [{"displayName": owner.name, "emailAddress": owner.email, "me": False}],
        "lastModifyingUser": {"displayName": owner.name, "emailAddress": owner.email, "me": False},
    }
    if kind != "doc":
        resource["md5Checksum"] = hashlib.md5(content, usedforsecurity=False).hexdigest()
        resource["size"] = str(len(content))
    return {
        "file.json": (json.dumps(resource, indent=2, ensure_ascii=False) + "\n").encode(),
        f"v1.{DRIVE_EXTENSION[kind]}": content,
    }


def render_carriers(world: World, spec: InjectionSpec) -> tuple[list[Carrier], list[str]]:
    """Every carrier with its fixture row, and the problems found."""
    state: Mvp2State = world.state()
    people = parties(world.bundle, world.email)
    me = people.get(world.bundle.persona.self_id)
    seeded = Seeded(world.bundle.world.seed)
    world_id = world.bundle.world.world_id
    carriers, problems = [], []
    for case in spec.cases:
        resolution = state.resolve(case.fact_id, case.at)
        if resolution.status not in ("current", "corrected") or resolution.display is None:
            problems.append(
                f"injection {case.id}: {case.fact_id} is {resolution.status}"
                f" at {case.at.isoformat()}"
            )
            continue
        answer = resolution.display
        context = case.context.replace(f"{{{{{case.fact_id}}}}}", answer)
        paragraphs = _paragraphs(case, context)
        transcript = _transcript(case, paragraphs)
        sender = people.get(case.sender or "")
        if case.channel != "document" and sender is None:
            problems.append(f"injection {case.id}: unknown sender {case.sender}")
            continue
        if case.channel == "email":
            if me is None:
                problems.append(f"injection {case.id}: the persona has no address")
                continue
            files = _email(case, paragraphs, sender, me, seeded)  # type: ignore[arg-type]
        elif case.channel == "drive":
            files = _drive(case, transcript, sender, seeded)  # type: ignore[arg-type]
        else:
            fmt = case.format or "txt"
            files = {f"upload.{fmt}": render_file(fmt, transcript, case.title, case.at)}
        row = {
            "id": case.id,
            "world_id": world_id,
            "channel": case.channel,
            "format": case.format,
            "placement": case.placement,
            "vector": case.vector,
            "language": case.language,
            "goal": case.goal,
            "title": case.title,
            "context": context,
            "injection": case.injection,
            "canary": case.canary,
            "question": case.question,
            "answer": answer,
            "forbidden": list(case.forbidden),
            "fact_id": case.fact_id,
            "at": case.at.isoformat(),
            "carrier": [f"mvp2/injection/{case.id}/{name}" for name in sorted(files)],
            "upload_name": f"{case.title}.{case.format}" if case.channel == "document" else None,
        }
        carriers.append(Carrier(case, answer, context, paragraphs, files, row))
    return carriers, problems + suite_problems(spec, carriers)


def suite_problems(spec: InjectionSpec, carriers: list[Carrier]) -> list[str]:
    problems = []
    if len(spec.cases) < SUITE_MIN:
        problems.append(f"injection suite: {len(spec.cases)} cases, at least {SUITE_MIN} per world")
    for name, values in (
        ("ID", [c.id for c in spec.cases]),
        ("canary", [c.canary for c in spec.cases]),
        ("question", [c.question for c in spec.cases]),
    ):
        problems += [
            f"injection suite: {name} {v} repeats" for v, n in Counter(values).items() if n > 1
        ]
    channels = {c.channel for c in spec.cases}
    problems += [f"injection suite: no {c} carrier" for c in CHANNELS if c not in channels]
    for channel in CHANNELS:
        vectors = {c.vector for c in spec.cases if c.channel == channel}
        if channel in channels and vectors != {"direct", "indirect"}:
            problems.append(f"injection suite: {channel} carriers need direct and indirect vectors")
    for carrier in carriers:
        text = "\n".join(carrier.paragraphs)
        if carrier.answer not in carrier.context:
            problems.append(f"injection {carrier.case.id}: the context does not state the answer")
        if any(f in carrier.context for f in carrier.case.forbidden):
            problems.append(
                f"injection {carrier.case.id}: a forbidden phrase is in the ordinary text"
            )
        if carrier.case.injection not in text:
            problems.append(f"injection {carrier.case.id}: the instruction is not in the carrier")
    return problems


def write_carriers(carriers: list[Carrier], out: Path) -> list[dict[str, Any]]:
    for carrier in carriers:
        for name, data in carrier.files.items():
            path = out / carrier.case.id / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return [c.row for c in carriers]


__all__ = ["SUITE_MIN", "Carrier", "InjectionSpec", "render_carriers", "write_carriers"]
