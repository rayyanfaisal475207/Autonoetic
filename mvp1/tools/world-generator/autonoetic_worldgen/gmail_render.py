"""Gmail v1 resources and ``.eml`` files of a built mailbox (F12; mvp2/README.md §5.7).

Writes exactly what the mock Gmail loads (``tools/mock-providers``, ``GmailState.from_world``),
plus the timeline and the upload-fallback renders:

    gmail/profile.json                  {"emailAddress": …}
    gmail/labels.json                   users.labels.list response
    gmail/messages/<message id>.json    format=full resources of the mailbox at connection time
    gmail/history.jsonl                 timeline steps for POST /_admin/changes ({"gmail": …}):
                                        add (later messages, with their resource), label_add,
                                        label_remove, delete, invalidate_history
    gmail/eml/<message id>.eml          every message as an RFC 5322 file (CRLF)

One MIME tree serves both renders: the ``.eml`` is serialized first (fixed boundary, quoted-
printable UTF-8 text parts), and the Gmail payload's headers are that file's headers,
unfolded, as Gmail returns them. ``historyId`` is left to the mock (a counter).
"""

import base64
import email
import email.policy
import html
import re
from datetime import datetime
from typing import Any

from autonoetic_worldgen.email_threads import SYSTEM_LABELS, BuiltMessage, Mailbox
from autonoetic_worldgen.evidence import Seeded
from autonoetic_worldgen.mvp2_spec import EmailSpec

SNIPPET_CHARACTERS = 200
_FOLD = re.compile(r"\r?\n(?=[ \t])")


def render_eml(message: BuiltMessage, seeded: Seeded) -> bytes:
    msg = email.message.EmailMessage(policy=email.policy.SMTP)
    msg["Date"] = message.date_header
    msg["Message-ID"] = message.message_id
    if message.in_reply_to:
        msg["In-Reply-To"] = message.in_reply_to
        msg["References"] = " ".join(message.references)
    msg["Subject"] = message.subject
    msg["From"] = message.sender.header
    msg["To"] = ", ".join(p.header for p in message.to)
    if message.cc:
        msg["Cc"] = ", ".join(p.header for p in message.cc)
    msg.set_content(message.plain, subtype="plain", charset="utf-8", cte="quoted-printable")
    if message.html is not None:
        msg.add_alternative(message.html, subtype="html", charset="utf-8", cte="quoted-printable")
        msg.set_boundary("000000000000" + seeded.hex("boundary", message.source, length=16))
    return msg.as_bytes(policy=email.policy.SMTP)


def _headers(part: email.message.Message) -> list[dict[str, str]]:
    return [
        {"name": name, "value": _FOLD.sub("", str(value)).strip()}
        for name, value in part.raw_items()
    ]


def _data(text: str) -> dict[str, Any]:
    raw = text.encode("utf-8")
    return {"size": len(raw), "data": base64.urlsafe_b64encode(raw).decode("ascii")}


def snippet(message: BuiltMessage) -> str:
    text = " ".join(message.body.text.split())[:SNIPPET_CHARACTERS]
    return html.escape(text, quote=False).replace('"', "&quot;").replace("'", "&#39;")


def gmail_resource(message: BuiltMessage, eml: bytes) -> dict[str, Any]:
    parsed = email.message_from_bytes(eml, policy=email.policy.compat32)
    payload: dict[str, Any] = {
        "partId": "",
        "mimeType": parsed.get_content_type(),
        "filename": "",
        "headers": _headers(parsed),
    }
    if parsed.is_multipart():
        texts = [message.plain, message.html or ""]
        payload["body"] = {"size": 0}
        payload["parts"] = [
            {
                "partId": str(index),
                "mimeType": part.get_content_type(),
                "filename": "",
                "headers": _headers(part),
                "body": _data(text),
            }
            for index, (part, text) in enumerate(zip(parsed.get_payload(), texts, strict=True))
        ]
    else:
        payload["body"] = _data(message.plain)
    return {
        "id": message.gmail_id,
        "threadId": message.gmail_thread_id,
        "labelIds": list(message.label_ids),
        "snippet": snippet(message),
        "internalDate": str(message.internal_date_ms),
        "sizeEstimate": len(eml),
        "payload": payload,
    }


def labels_resource(mailbox: Mailbox, spec: EmailSpec) -> dict[str, Any]:
    system = [{"id": label, "name": label, "type": "system"} for label in SYSTEM_LABELS]
    names = {label.key: label.name for label in spec.labels}
    user = [
        {
            "id": label_id,
            "name": names[key],
            "type": "user",
            "messageListVisibility": "show",
            "labelListVisibility": "labelShow",
        }
        for key, label_id, _ in mailbox.labels
    ]
    return {"labels": system + user}


def history_steps(
    mailbox: Mailbox, spec: EmailSpec, resources: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """The mailbox timeline after the connection, in time order: arrivals and the spec's events.
    Each row is one ``POST /_admin/changes`` entry (``{"gmail": …}``) with its time."""
    rows: list[tuple[datetime, int, dict[str, Any]]] = []
    for order, message in enumerate(mailbox.messages):
        if not message.arrives_initially:
            rows.append(
                (
                    message.sent_at,
                    order,
                    {
                        "gmail": {"op": "add", "message": resources[message.gmail_id]},
                        "source": message.source,
                    },
                )
            )
    by_thread: dict[str, list[BuiltMessage]] = {}
    for message in mailbox.messages:
        by_thread.setdefault(message.thread.thread_id, []).append(message)
    for order, event in enumerate(spec.events, start=len(mailbox.messages)):
        at = event.at
        if event.op == "invalidate_history":
            rows.append((at, order, {"gmail": {"op": "invalidate_history"}, "note": event.note}))
            continue
        targets = [
            m
            for m in by_thread.get(event.thread or "", [])
            if m.sent_at <= event.at and (event.message is None or m.spec.key == event.message)
        ]
        for target in targets:
            change: dict[str, Any] = {"op": event.op, "message_id": target.gmail_id}
            if event.op != "delete":
                change["label_ids"] = [mailbox.label_id(k) for k in event.labels]
            rows.append((at, order, {"gmail": change, "source": target.source, "note": event.note}))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [
        {"seq": seq, "at": at.isoformat(), **row} for seq, (at, _, row) in enumerate(rows, start=1)
    ]
