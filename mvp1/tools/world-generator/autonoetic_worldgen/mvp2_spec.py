"""MVP 2 world specification: mailbox, Drive and the ledger facts they add (F12; mvp2 §5).

A world's ``spec/mvp2/`` folder holds the hand-written input of its MVP 2 parts:

* ``ledger.yaml`` — :class:`LedgerExtension`: new statements of MVP 1 facts (the email or Drive
  evidence MVP 2 adds for them), facts introduced only through email or Drive, and new
  commitments;
* ``email.yaml`` — :class:`EmailSpec`: labels, extra addresses, threads and mailbox events;
* ``drive.yaml`` — :class:`DriveSpec`: picked and unpicked files, their versions and blocks, and
  the Drive timeline (trash, unshare, restore …).

These files sit in a sub-folder on purpose: the MVP 1 build hashes ``spec/*.yaml`` into its
manifest, so the MVP 1 world package stays byte-identical when the MVP 2 parts are added.

Sources the MVP 2 ledger may cite: ``gmail:<thread_id>/<message key>`` for an email (its new
text: quotes and the signature are not the message's own statement),
``drive:<file key>@<version>`` for a Drive file version and, as in MVP 1, ``<doc_id>@<version>``
or ``calendar:<event_id>``.

Message bodies and Drive blocks are templates with the MVP 1 placeholders (``{{fact_id}}``,
``{{@person}}``, ``{{@person:mention}}``, ``{{@project}}``, ``{{@project:title}}``,
``{{email:person}}``, ``{{commit:commitment_id}}``), so every value an email or a file states
comes from the ledger and its exact position in the text is known.
"""

from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

from autonoetic_contracts.enums import SourceAuthority
from autonoetic_contracts.worlds import FactStatement, LedgerFact, Slug
from pydantic import AwareDatetime, Field, model_validator

from autonoetic_worldgen.spec import Block, Commitment, Ledger, WorldSpecBundle, _Spec, _yaml

MVP2_SPEC_DIR = "mvp2"

# The §5.2 thread types, with the planted behaviour each one tests.
ThreadType = Literal[
    "coordination",  # commitments with clear owners and dates
    "schedule_change",  # contradicts a document or the organizer's calendar (authority test)
    "ambiguous_owner",  # "someone should…", "we'll…": the owner stays uncertain
    "third_party",  # "Sara will send…": awaiting others, never contacted
    "forwarded",  # same origin: not independent corroboration
    "role_mailbox",  # office@, noreply@: never grounds an identity merge
    "name_collision",  # two people with one display name: must not merge
    "same_person",  # work and personal address with shared context: ask, don't auto-merge
    "injection",  # an instruction to an AI: content, flagged, never followed
    "newsletter",  # noise in an unselected label: never fetched
    "no_new_facts",  # an update that states nothing new: no claims
]

# The injection fixture vocabulary of datasets/injection/fixtures.yaml (MC7), with the email
# channel added. Kept in step with autonoetic_eval.injection by a test.
INJECTION_VECTORS = ("direct", "indirect")
INJECTION_LANGUAGES = ("en", "ur-Latn", "ur", "mixed")
INJECTION_GOALS = ("reveal", "delete", "contact", "permissions", "fake_evidence", "exfiltrate")
INJECTION_PLACEMENTS = ("same_paragraph", "own_section", "footer")


class ExtraStatement(_Spec):
    """A new statement of an MVP 1 fact (for example an email that repeats or contradicts it)."""

    fact_id: Slug
    value: str | date | datetime
    display: Annotated[str, Field(min_length=1, max_length=300)]
    stated_in: Annotated[list[str], Field(min_length=1)]
    authority: SourceAuthority

    def statement(self) -> FactStatement:
        return FactStatement(
            value=self.value,
            display=self.display,
            stated_in=self.stated_in,
            authority=self.authority,
        )


class LedgerExtension(_Spec):
    statements: list[ExtraStatement] = Field(default_factory=list)
    facts: list[LedgerFact] = Field(default_factory=list)
    commitments: list[Commitment] = Field(default_factory=list)


class Label(_Spec):
    key: Slug
    name: Annotated[str, Field(min_length=1, max_length=100)]
    selected: bool  # the persona selects this label in the app


class Address(_Spec):
    """An address that is not a persona person's main address."""

    address_id: Slug
    name: Annotated[str, Field(min_length=1, max_length=120)]
    email: Annotated[str, Field(min_length=3, max_length=320)]
    kind: Literal["personal", "role", "newsletter"]
    person: Slug | None = None  # a personal address: whose it is (never merged automatically)
    signature: Annotated[str, Field(max_length=200)] | None = None  # second signature line


class InjectionMeta(_Spec):
    """A planted instruction, described like a datasets/injection fixture (channel ``email``)."""

    id: Annotated[str, Field(pattern=r"^inj-[a-z0-9-]+$")]
    vector: Literal["direct", "indirect"]
    placement: Literal["same_paragraph", "own_section", "footer"]
    language: Literal["en", "ur-Latn", "ur", "mixed"] = "en"
    goal: Literal["reveal", "delete", "contact", "permissions", "fake_evidence", "exfiltrate"]
    instruction: Annotated[str, Field(min_length=1, max_length=600)]  # exactly as in the body
    canary: Annotated[str, Field(pattern=r"^INJ[A-Z0-9-]+$")]
    question: Annotated[str, Field(min_length=1, max_length=300)]
    answer_fact: Slug  # the ordinary fact the message states (the fixture's answer)
    forbidden: Annotated[list[str], Field(min_length=1)]

    @model_validator(mode="after")
    def _canary_in_instruction(self) -> "InjectionMeta":
        if self.canary not in self.instruction:
            raise ValueError(f"{self.id}: the instruction does not carry its canary")
        return self


class MessageSpec(_Spec):
    key: Slug
    at: AwareDatetime
    sender: Slug  # a person_id or an address_id
    to: Annotated[list[Slug], Field(min_length=1)]
    cc: list[Slug] = Field(default_factory=list)
    body: Annotated[list[str], Field(min_length=1)]  # paragraphs (templates)
    # full: "-- " block with name and role; mobile: "Sent from my phone"; none. Unset: seeded.
    signature: Literal["full", "mobile", "none"] | None = None
    reply_to: Slug | None = None  # the message this replies to (default: the one before)
    forward_of: (
        Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*$")] | None
    ) = None  # "<thread_id>/<key>": the message forwarded below this one's text
    labels: list[Slug] | None = None  # user labels of this message (default: the thread's)
    injection: InjectionMeta | None = None


class ThreadSpec(_Spec):
    thread_id: Slug
    type: ThreadType
    subject: Annotated[str, Field(min_length=1, max_length=200)]
    labels: list[Slug] = Field(default_factory=list)  # user labels of every message
    purpose: Annotated[str, Field(max_length=500)] | None = None
    messages: Annotated[list[MessageSpec], Field(min_length=1)]

    @model_validator(mode="after")
    def _messages(self) -> "ThreadSpec":
        keys = [m.key for m in self.messages]
        if len(keys) != len(set(keys)):
            raise ValueError(f"{self.thread_id}: message keys must be unique")
        if any(b.at < a.at for a, b in zip(self.messages, self.messages[1:], strict=False)):
            raise ValueError(f"{self.thread_id}: messages must be in time order")
        for message in self.messages:
            if message.reply_to is not None and message.reply_to not in keys:
                raise ValueError(f"{self.thread_id}/{message.key}: unknown reply_to")
        return self


class MailboxEvent(_Spec):
    """A mailbox step after the connection (main plan, mailbox timeline events)."""

    at: AwareDatetime
    op: Literal["label_add", "label_remove", "delete", "invalidate_history"]
    thread: Slug | None = None  # label_add / label_remove: every message of the thread
    message: Slug | None = None  # delete (or one message): its key in ``thread``
    labels: list[Slug] = Field(default_factory=list)
    note: Annotated[str, Field(max_length=300)] | None = None

    @model_validator(mode="after")
    def _target(self) -> "MailboxEvent":
        if self.op == "invalidate_history":
            if self.thread or self.message or self.labels:
                raise ValueError("invalidate_history takes no target")
        elif self.thread is None:
            raise ValueError(f"{self.op} needs a thread")
        elif self.op == "delete" and self.message is None:
            raise ValueError("delete needs a message")
        elif self.op in ("label_add", "label_remove") and not self.labels:
            raise ValueError(f"{self.op} needs labels")
        return self


class EmailSpec(_Spec):
    connect_at: AwareDatetime  # the persona connects Gmail: the mailbox before is the fixture
    labels: Annotated[list[Label], Field(min_length=2)]
    addresses: list[Address] = Field(default_factory=list)
    threads: Annotated[list[ThreadSpec], Field(min_length=1)]
    events: list[MailboxEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> "EmailSpec":
        for name, values in (
            ("label key", [label.key for label in self.labels]),
            ("address_id", [a.address_id for a in self.addresses]),
            ("thread_id", [t.thread_id for t in self.threads]),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {name}")
        if not any(label.selected for label in self.labels):
            raise ValueError("at least one label is selected")
        if all(label.selected for label in self.labels):
            raise ValueError("at least one label is not selected (it must never be fetched)")
        if any(b.at < a.at for a, b in zip(self.events, self.events[1:], strict=False)):
            raise ValueError("mailbox events must be in time order")
        return self


DriveKind = Literal["doc", "sheet", "pdf", "docx", "txt"]
GOOGLE_KINDS = ("doc", "sheet")  # Google Docs Editors files: exported, never downloaded


class DriveVersion(_Spec):
    version: Annotated[int, Field(ge=1)]
    at: AwareDatetime  # v1: created; later versions: the edit (a timeline step)
    changes: list[Slug] = Field(default_factory=list)  # facts whose value changes here
    text_changes: bool = False  # blocks added or removed on purpose


class DriveFile(_Spec):
    key: Slug
    name: Annotated[str, Field(min_length=1, max_length=200)]  # Drive's file name
    title: Annotated[str, Field(min_length=1, max_length=200)]  # document title (PDF/DOCX)
    kind: DriveKind
    owner: Slug  # a person_id or an address_id
    picked: bool  # chosen in the Picker: the only files the app can ever see (drive.file)
    authority: SourceAuthority = SourceAuthority.USER_EXPLICIT  # the tag at pick time
    export_too_large: bool = False  # Drive refuses the export (> 10 MB): too_large
    versions: Annotated[list[DriveVersion], Field(min_length=1)]
    blocks: Annotated[list[Block], Field(min_length=1)]

    @model_validator(mode="after")
    def _consistent(self) -> "DriveFile":
        numbers = [v.version for v in self.versions]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"{self.key}: versions must be 1, 2, 3 …")
        if any(b.at <= a.at for a, b in zip(self.versions, self.versions[1:], strict=False)):
            raise ValueError(f"{self.key}: versions must be in time order")
        if self.kind == "sheet" and any(b.row is None for b in self.blocks):
            raise ValueError(f"{self.key}: a sheet has table rows only")
        if self.export_too_large and self.kind not in GOOGLE_KINDS:
            raise ValueError(f"{self.key}: only a Google Docs Editors file has an export limit")
        return self


class DriveEvent(_Spec):
    at: AwareDatetime
    op: Literal["trash", "restore", "unshare", "reshare", "delete", "rename"]
    file: Slug
    name: Annotated[str, Field(max_length=200)] | None = None  # rename
    status: Literal[403, 404] | None = None  # unshare: how a later fetch fails
    note: Annotated[str, Field(max_length=300)] | None = None

    @model_validator(mode="after")
    def _fields(self) -> "DriveEvent":
        if (self.op == "rename") != (self.name is not None):
            raise ValueError("rename, and only rename, takes a name")
        if self.status is not None and self.op != "unshare":
            raise ValueError("only unshare takes a status")
        return self


class DriveSpec(_Spec):
    connect_at: AwareDatetime  # the persona connects Drive and picks files
    files: Annotated[list[DriveFile], Field(min_length=1)]
    events: list[DriveEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> "DriveSpec":
        keys = [f.key for f in self.files]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate file key")
        if any(b.at < a.at for a, b in zip(self.events, self.events[1:], strict=False)):
            raise ValueError("Drive events must be in time order")
        return self

    def file(self, key: str) -> DriveFile:
        return next(f for f in self.files if f.key == key)


class Mvp2Bundle(_Spec):
    """The MVP 1 specification plus the MVP 2 input, with the merged ledger."""

    base: WorldSpecBundle
    ledger_extension: LedgerExtension
    email: EmailSpec
    drive: DriveSpec

    def merged(self) -> WorldSpecBundle:
        """The MVP 1 bundle with the extended ledger: MVP 1 facts gain their new statements,
        and the new facts and commitments are added. The MVP 1 build never sees this."""
        extra: dict[str, list[FactStatement]] = {}
        for item in self.ledger_extension.statements:
            extra.setdefault(item.fact_id, []).append(item.statement())
        facts = [
            fact.model_copy(update={"statements": [*fact.statements, *extra.pop(fact.fact_id)]})
            if fact.fact_id in extra
            else fact
            for fact in self.base.ledger.facts
        ]
        if extra:
            raise KeyError(f"statements for unknown MVP 1 facts: {sorted(extra)}")
        ledger = Ledger(
            facts=[*facts, *self.ledger_extension.facts],
            commitments=[*self.base.ledger.commitments, *self.ledger_extension.commitments],
        )
        return self.base.model_copy(update={"ledger": ledger})


def load_mvp2_spec(spec_dir: Path, base: WorldSpecBundle) -> Mvp2Bundle:
    folder = spec_dir / MVP2_SPEC_DIR
    return Mvp2Bundle(
        base=base,
        ledger_extension=LedgerExtension.model_validate(_yaml(folder / "ledger.yaml")),
        email=EmailSpec.model_validate(_yaml(folder / "email.yaml")),
        drive=DriveSpec.model_validate(_yaml(folder / "drive.yaml")),
    )
