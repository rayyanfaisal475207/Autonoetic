"""Email thread builder: the mailbox spec and the ledger → messages (F12; mvp2/README.md §5.2).

Each message gets what a real one has, built deterministically:

* **Headers.** ``Message-ID`` (``<token@sender domain>``), ``In-Reply-To`` and ``References``
  (the parent's references plus the parent), ``Date`` in the world's time zone, ``Subject``
  (``Re:`` for replies, ``Fwd:`` for forwards), ``From``, ``To`` and ``Cc``.
* **Body.** The message's own paragraphs, rendered from the ledger with exact spans. This is
  the *new text*: what ``autonoetic.email`` keeps after it removes quotes and the signature, and
  what the evidence offsets point into.
* **Signature.** ``full`` (the RFC 3676 ``-- `` block with name and role), ``mobile`` ("Sent
  from my phone") or ``none``; unset in the spec, the seed chooses.
* **Quoting.** A reply quotes its parent Gmail-style: "On <date>, <name> <address> wrote:"
  and the parent's whole text with ``> `` prefixes (nested quotes nest).
* **Forwarding.** A forward has its own text, then Gmail's "---------- Forwarded message
  ---------" block (header lines and the original's text). The forwarded text is content, so it
  is in the new text, but its statements are the original's: both messages share the
  original's ``origin_fingerprint`` and the copy is never independent corroboration.
* **Labels.** ``INBOX`` for received mail, ``SENT`` for the persona's own, plus the thread's
  (or the message's) user labels; Gmail label IDs ``Label_<n>`` in spec order.
* **Arrival.** Messages up to the Gmail connection are the mailbox the mock starts with; later
  ones arrive as timeline steps.
"""

import hashlib
import html
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import format_datetime, formataddr
from zoneinfo import ZoneInfo

from autonoetic_worldgen.evidence import PARAGRAPH_SEPARATOR, Item, Seeded, render_paragraphs
from autonoetic_worldgen.mvp2_spec import EmailSpec, InjectionMeta, MessageSpec, ThreadSpec
from autonoetic_worldgen.spec import WorldSpecBundle
from autonoetic_worldgen.text import Span, TemplateError, Transcript

FORWARD_MARKER = "---------- Forwarded message ---------"
MOBILE_SIGNATURE = "Sent from my phone"
SYSTEM_LABELS = ("INBOX", "SENT", "UNREAD", "IMPORTANT", "TRASH", "SPAM")


@dataclass(frozen=True)
class Party:
    """A sender or recipient: a persona person (main address) or an extra address."""

    ref: str
    name: str
    email: str
    person_id: str | None  # the persona person this address belongs to
    kind: str  # person | personal | role | newsletter
    signature: str | None  # the line under the name in a full signature

    @property
    def header(self) -> str:
        return formataddr((self.name, self.email))

    @property
    def domain(self) -> str:
        return self.email.rsplit("@", 1)[1]


@dataclass
class BuiltMessage:
    source: str  # gmail:<thread_id>/<key>
    thread: ThreadSpec
    spec: MessageSpec
    gmail_id: str
    gmail_thread_id: str
    message_id: str  # the Message-ID header, with angle brackets
    in_reply_to: str | None
    references: list[str]
    subject: str
    sender: Party
    to: list[Party]
    cc: list[Party]
    sent_at: datetime  # aware, the world's time zone
    body: Transcript  # the new text and its spans
    plain: str  # the whole text/plain part
    html: str | None  # the text/html alternative, when the message has one
    label_keys: list[str]  # user labels at arrival
    label_ids: list[str]  # Gmail label IDs at arrival
    arrives_initially: bool  # in the mailbox when Gmail is connected
    origin_fingerprint: str  # what this message duplicates: a forward shares its original's
    own_fingerprint: str  # this message's own text only (without a forwarded block)
    forwarded_from: str | None  # the original source this message forwards
    signature_style: str  # full | mobile | none
    origin_ranges: list[tuple[int, int, str]] = field(default_factory=list)  # forwarded text
    injection: InjectionMeta | None = None

    @property
    def internal_date_ms(self) -> int:
        return int(self.sent_at.astimezone(UTC).timestamp() * 1000)

    @property
    def date_header(self) -> str:
        return format_datetime(self.sent_at)

    def origin_of(self, span: Span) -> str:
        """The source whose statement a span is: this message, or the forwarded original."""
        for start, end, origin in self.origin_ranges:
            if start <= span.start and span.end <= end:
                return origin
        return self.source


@dataclass
class Mailbox:
    address: str
    labels: list[tuple[str, str, bool]]  # (key, Gmail label ID, selected)
    messages: list[BuiltMessage]  # in time order

    def label_id(self, key: str) -> str:
        return next(label_id for k, label_id, _ in self.labels if k == key)

    @property
    def selected_ids(self) -> list[str]:
        return [label_id for _, label_id, selected in self.labels if selected]

    def message(self, source: str) -> BuiltMessage:
        return next(m for m in self.messages if m.source == source)

    def items(self) -> list[Item]:
        selected = set(self.selected_ids)
        return [Item(m.source, m.body, bool(selected & set(m.label_ids))) for m in self.messages]


class EmailBuildError(ValueError):
    pass


def _source(thread_id: str, key: str) -> str:
    return f"gmail:{thread_id}/{key}"


def parties(bundle: WorldSpecBundle, spec: EmailSpec) -> dict[str, Party]:
    found: dict[str, Party] = {}
    for person in bundle.persona.people:
        if person.email:
            role = person.role
            line = (
                f"{role[:1].upper()}{role[1:]}, {person.organization}"
                if person.organization
                else role
            )
            found[person.person_id] = Party(
                person.person_id,
                person.name,
                person.email,
                person.person_id,
                "role" if person.role_mailbox else "person",
                None if person.role_mailbox else line,
            )
    for address in spec.addresses:
        if address.address_id in found:
            raise EmailBuildError(f"address_id {address.address_id} is also a person_id")
        found[address.address_id] = Party(
            address.address_id,
            address.name,
            address.email,
            address.person,
            address.kind,
            address.signature,
        )
    return found


def fingerprint(text: str) -> str:
    """The origin of a statement: the whitespace-normalized text of the message that first
    wrote it. A forward of that message carries the same fingerprint."""
    return "email-origin:sha256:" + hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


def _quote_date(moment: datetime) -> str:
    return f"{moment:%a}, {moment.day} {moment:%b %Y} at {moment:%H:%M}"


def _quoted(parent: BuiltMessage) -> str:
    lines = [
        f"On {_quote_date(parent.sent_at)}, {parent.sender.name} <{parent.sender.email}> wrote:",
        "",
    ]
    lines += [f"> {line}" if line else ">" for line in parent.plain.rstrip("\n").split("\n")]
    return "\n".join(lines)


def _signature(style: str, sender: Party) -> str | None:
    if style == "full":
        return "-- \n" + sender.name + (f"\n{sender.signature}" if sender.signature else "")
    if style == "mobile":
        return MOBILE_SIGNATURE
    return None


def _html(body: str, signature: str | None, quote_html: str | None) -> str:
    def paragraph(text: str) -> str:
        return "<div>" + "<br>".join(html.escape(line) for line in text.split("\n")) + "</div>"

    parts = [paragraph(p) for p in body.split(PARAGRAPH_SEPARATOR)]
    out = '<div dir="ltr">' + "<div><br></div>".join(parts)
    if signature is not None:
        out += (
            '<div><br></div><div class="gmail_signature">'
            + "<br>".join(html.escape(line) for line in signature.split("\n"))
            + "</div>"
        )
    out += "</div>"
    if quote_html is not None:
        out += quote_html
    return out + "\n"


def build_mailbox(bundle: WorldSpecBundle, spec: EmailSpec, seed: int) -> Mailbox:
    """Every message of every thread, in time order. ``bundle`` has the merged ledger."""
    seeded = Seeded(seed)
    zone = ZoneInfo(bundle.world.timezone)
    people = parties(bundle, spec)
    me = next(p for p in bundle.persona.people if p.is_self)
    if not me.email:
        raise EmailBuildError("the persona has no email address")
    labels = [(label.key, f"Label_{i}", label.selected) for i, label in enumerate(spec.labels, 1)]
    label_ids = {key: label_id for key, label_id, _ in labels}
    built: dict[str, BuiltMessage] = {}
    threads = {t.thread_id: t for t in spec.threads}

    def party(ref: str, where: str) -> Party:
        if ref not in people:
            raise EmailBuildError(f"{where}: unknown person or address {ref!r}")
        return people[ref]

    # Threads may forward messages of other threads: build in time order across threads.
    ordered = sorted(
        ((t, m) for t in spec.threads for m in t.messages),
        key=lambda tm: (tm[1].at, tm[0].thread_id, tm[1].key),
    )
    for thread, message in ordered:
        source = _source(thread.thread_id, message.key)
        sender = party(message.sender, source)
        to = [party(r, source) for r in message.to]
        cc = [party(r, source) for r in message.cc]
        sent_at = message.at.astimezone(zone)
        index = [m.key for m in thread.messages].index(message.key)
        parent_key = message.reply_to or (thread.messages[index - 1].key if index else None)
        parent = built[_source(thread.thread_id, parent_key)] if parent_key else None
        forwarded = None
        if message.forward_of is not None:
            forwarded_thread, _, forwarded_key = message.forward_of.partition("/")
            forwarded = built.get(_source(forwarded_thread, forwarded_key))
            if forwarded is None or forwarded_thread not in threads:
                raise EmailBuildError(f"{source}: forwards {message.forward_of}, not sent before")

        try:
            body_text, spans = render_paragraphs(bundle, source, message.body)
        except TemplateError as exc:
            raise EmailBuildError(str(exc)) from exc
        own_fingerprint = fingerprint(body_text)
        origin_ranges: list[tuple[int, int, str]] = []
        if forwarded is not None:
            header = "\n".join(
                [
                    FORWARD_MARKER,
                    f"From: {forwarded.sender.name} <{forwarded.sender.email}>",
                    f"Date: {_quote_date(forwarded.sent_at)}",
                    f"Subject: {forwarded.subject}",
                    "To: " + ", ".join(f"{p.name} <{p.email}>" for p in forwarded.to),
                ]
                + (
                    ["Cc: " + ", ".join(f"{p.name} <{p.email}>" for p in forwarded.cc)]
                    if forwarded.cc
                    else []
                )
            )
            start = len(body_text) + len(PARAGRAPH_SEPARATOR)
            spans.append(Span("header", forwarded.source, start, start + len(header), header))  # type: ignore[arg-type]
            original_start = start + len(header) + len(PARAGRAPH_SEPARATOR)
            for span in forwarded.body.spans:
                spans.append(
                    Span(
                        span.kind,
                        span.ref,
                        original_start + span.start,
                        original_start + span.end,
                        span.text,
                        span.detail,
                    )
                )
            # Innermost first: a forward of a forward keeps each part's own origin.
            origin_ranges += [
                (original_start + s, original_start + e, o) for s, e, o in forwarded.origin_ranges
            ]
            origin_ranges.append(
                (original_start, original_start + len(forwarded.body.text), forwarded.source)
            )
            body_text = PARAGRAPH_SEPARATOR.join([body_text, header, forwarded.body.text])
        transcript = Transcript(doc_id=source, version=1, text=body_text, spans=spans)

        rng = seeded.rng("signature", source)
        style: str = message.signature or (
            "none"
            if sender.kind in ("role", "newsletter")
            else rng.choice(["full", "full", "mobile", "none"])
        )
        if forwarded is not None:
            style = "none"  # the forwarded block ends the message (and has its own signature)
        signature = _signature(style, sender)
        plain_parts = [body_text]
        if forwarded is not None:
            original_signature = _signature(forwarded.signature_style, forwarded.sender)
            if original_signature is not None:
                plain_parts.append(original_signature)
        if signature is not None:
            plain_parts.append(signature)
        quote_html = None
        if parent is not None and forwarded is None:
            plain_parts.append(_quoted(parent))
            quote_html = (
                '<div class="gmail_quote"><div dir="ltr" class="gmail_attr">'
                + html.escape(
                    f"On {_quote_date(parent.sent_at)}, {parent.sender.name} "
                    f"<{parent.sender.email}> wrote:"
                )
                + '<br></div><blockquote class="gmail_quote">'
                + (parent.html or html.escape(parent.plain).replace("\n", "<br>\n"))
                + "</blockquote></div>"
            )
        plain = PARAGRAPH_SEPARATOR.join(plain_parts) + "\n"
        with_html = sender.kind in ("person", "personal", "newsletter") and (
            sender.kind == "newsletter" or seeded.rng("html", source).random() < 0.7
        )
        html_part = _html(body_text, signature, quote_html) if with_html else None

        if parent is not None:
            references = [*parent.references, parent.message_id]
            in_reply_to: str | None = parent.message_id
            root = built[_source(thread.thread_id, thread.messages[0].key)]
            subject = root.subject if root.subject.startswith("Re: ") else f"Re: {root.subject}"
        else:
            references, in_reply_to = [], None
            subject = f"Fwd: {forwarded.subject}" if forwarded is not None else thread.subject
            if subject != thread.subject:
                raise EmailBuildError(
                    f"{thread.thread_id}: the subject is {subject!r} (Gmail's Fwd: of the original)"
                )
        gmail_id = f"{sent_at.astimezone(UTC).timestamp() * 1000:.0f}"
        gmail_id = format(int(gmail_id), "x") + seeded.hex("gmail-id", source, length=5)
        first = built.get(_source(thread.thread_id, thread.messages[0].key))
        user_labels = message.labels if message.labels is not None else thread.labels
        unknown = [k for k in user_labels if k not in label_ids]
        if unknown:
            raise EmailBuildError(f"{source}: unknown labels {unknown}")
        system = (
            ["SENT"] if sender.person_id == me.person_id and sender.kind == "person" else ["INBOX"]
        )
        result = BuiltMessage(
            source=source,
            thread=thread,
            spec=message,
            gmail_id=gmail_id,
            gmail_thread_id=first.gmail_id if first is not None else gmail_id,
            message_id=f"<{seeded.token('message-id', source)}@{sender.domain}>",
            in_reply_to=in_reply_to,
            references=references,
            subject=subject,
            sender=sender,
            to=to,
            cc=cc,
            sent_at=sent_at,
            body=transcript,
            plain=plain,
            html=html_part,
            label_keys=list(user_labels),
            label_ids=[*system, *(label_ids[k] for k in user_labels)],
            arrives_initially=message.at <= spec.connect_at,
            origin_fingerprint=forwarded.origin_fingerprint
            if forwarded is not None
            else own_fingerprint,
            own_fingerprint=own_fingerprint,
            forwarded_from=(forwarded.forwarded_from or forwarded.source) if forwarded else None,
            signature_style=style,
            origin_ranges=origin_ranges,
            injection=message.injection,
        )
        built[source] = result
    messages = sorted(built.values(), key=lambda m: (m.sent_at, m.source))
    return Mailbox(me.email, labels, messages)
