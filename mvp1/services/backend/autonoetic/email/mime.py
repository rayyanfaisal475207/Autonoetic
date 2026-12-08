"""Gmail message resources and ``.eml`` files to :class:`NormalizedEmail` (MVP2 5, A17).

Both inputs are first read into the same small part tree, and everything after that is shared:
body choice (``text/plain`` preferred over ``text/html`` in ``multipart/alternative``), HTML to
text, quote and signature stripping, headers to identity observations, and attachment listing.
Attachment content is never read here; the connector fetches an allowed attachment only when
the user has turned attachments on (REQ-4.5-07).
"""

import base64
import binascii
import email
import email.policy
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any

from autonoetic.email.html_text import html_to_text
from autonoetic.email.model import (
    ATTACHMENT_MAX_BYTES,
    ATTACHMENT_TYPES,
    AddressRole,
    AttachmentInfo,
    IdentityObservation,
    NormalizedEmail,
)
from autonoetic.email.quotes import split_reply

# Local parts of shared or automated mailboxes (REQ-4.8-03: never an automatic merge).
_ROLE_LOCAL_PARTS = frozenset(
    {
        "accounts", "admin", "admissions", "billing", "careers", "contact", "do-not-reply",
        "donotreply", "enquiries", "finance", "help", "helpdesk", "hello", "hr", "info", "jobs",
        "mailer-daemon", "marketing", "news", "newsletter", "no-reply", "noreply", "notification",
        "notifications", "office", "postmaster", "registrar", "reply", "sales", "support", "team",
    }
)  # fmt: skip
_MESSAGE_ID = re.compile(r"<([^<>\s]+)>")


class EmailParseError(ValueError):
    """The input is not a readable email."""


@dataclass
class _Part:
    mime_type: str
    headers: dict[str, str]  # lower-cased names
    text: str | None = None  # decoded text of a text/* part
    filename: str = ""
    size: int | None = None
    provider_ref: str | None = None
    children: list["_Part"] = field(default_factory=list)

    @property
    def is_attachment(self) -> bool:
        disposition = self.headers.get("content-disposition", "").lower()
        return bool(self.filename) or disposition.startswith("attachment")


# --- reading the two inputs ------------------------------------------------------------------


def _charset(content_type: str) -> str:
    match = re.search(r'charset="?([\w.:-]+)"?', content_type, re.IGNORECASE)
    return match.group(1) if match else "utf-8"


def _decode(data: bytes, charset: str) -> str:
    try:
        return data.decode(charset)
    except (LookupError, UnicodeDecodeError):
        return data.decode("utf-8", errors="replace")


def _gmail_part(part: dict[str, Any]) -> _Part:
    headers = {h["name"].lower(): h["value"] for h in part.get("headers", [])}
    body = part.get("body", {})
    node = _Part(
        mime_type=part.get("mimeType", "text/plain").lower(),
        headers=headers,
        filename=part.get("filename", ""),
        size=body.get("size"),
        provider_ref=body.get("attachmentId") or part.get("partId") or None,
    )
    if node.mime_type.startswith("multipart/"):
        node.children = [_gmail_part(child) for child in part.get("parts", [])]
    elif node.mime_type.startswith("text/") and "data" in body and not node.is_attachment:
        data = body["data"]
        try:
            raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        except (binascii.Error, ValueError) as exc:
            raise EmailParseError("a Gmail part body is not base64url") from exc
        node.text = _decode(raw, _charset(headers.get("content-type", "")))
    return node


def _eml_part(message: EmailMessage) -> _Part:
    headers = {name.lower(): str(value) for name, value in message.items()}
    node = _Part(
        mime_type=message.get_content_type(), headers=headers, filename=message.get_filename() or ""
    )
    if message.is_multipart():
        node.children = [_eml_part(child) for child in message.iter_parts()]  # type: ignore[arg-type]
    elif node.mime_type.startswith("text/") and not node.is_attachment:
        try:
            node.text = message.get_content()
        except (LookupError, UnicodeDecodeError):
            payload = message.get_payload(decode=True)
            node.text = _decode(payload if isinstance(payload, bytes) else b"", "utf-8")
    else:
        payload = message.get_payload(decode=True)
        node.size = len(payload) if isinstance(payload, bytes) else None
    return node


# --- shared normalization --------------------------------------------------------------------


def _body_parts(node: _Part) -> list[_Part]:
    """The text parts that make up the body, in order."""
    if node.is_attachment:
        return []
    if node.mime_type == "multipart/alternative":
        for preferred in ("text/plain", "text/html"):
            for child in node.children:
                found = _body_parts(child)
                if found and all(p.mime_type == preferred for p in found):
                    return found
        return next((found for c in node.children if (found := _body_parts(c))), [])
    if node.mime_type.startswith("multipart/"):
        return [part for child in node.children for part in _body_parts(child)]
    if node.mime_type in ("text/plain", "text/html") and node.text is not None:
        return [node]
    return []


def _attachments(node: _Part) -> list[AttachmentInfo]:
    if node.mime_type.startswith("multipart/"):
        return [info for child in node.children for info in _attachments(child)]
    if not node.is_attachment:
        return []
    mime_type = node.mime_type
    allowed = mime_type in ATTACHMENT_TYPES and (node.size or 0) <= ATTACHMENT_MAX_BYTES
    return [AttachmentInfo(node.filename, mime_type, node.size, node.provider_ref, allowed)]


def _message_ids(value: str) -> tuple[str, ...]:
    return tuple(_MESSAGE_ID.findall(value)) or tuple(value.split())


def is_role_account(address: str) -> bool:
    local = address.split("@", 1)[0].split("+", 1)[0].lower()
    return local in _ROLE_LOCAL_PARTS


def _observations(headers: dict[str, str]) -> tuple[IdentityObservation, ...]:
    seen: set[tuple[str, AddressRole]] = set()
    found: list[IdentityObservation] = []
    for header, role in (
        ("from", AddressRole.FROM),
        ("sender", AddressRole.SENDER),
        ("reply-to", AddressRole.REPLY_TO),
        ("to", AddressRole.TO),
        ("cc", AddressRole.CC),
    ):
        for name, address in getaddresses([headers[header]] if header in headers else []):
            address = address.strip().lower()
            if "@" not in address or (address, role) in seen:
                continue
            seen.add((address, role))
            found.append(
                IdentityObservation(address, name.strip() or None, role, is_role_account(address))
            )
    return tuple(found)


def _sent_at(headers: dict[str, str]) -> datetime | None:
    try:
        moment = parsedate_to_datetime(headers["date"])
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


def _normalize(root: _Part, warnings: list[str], **provider: Any) -> NormalizedEmail:
    headers = root.headers
    texts: list[str] = []
    quoted: list[str] = []
    forwarded = False
    for part in _body_parts(root):
        text = part.text or ""
        if part.mime_type == "text/html":
            text, html_quote = html_to_text(text)
            if html_quote:
                quoted.append(html_quote)
        new, removed, forwards = split_reply(text)
        texts.append(new)
        forwarded = forwarded or forwards
        if removed:
            quoted.append(removed)
    if not any(texts):
        warnings.append("no_text_body")
    message_id = _message_ids(headers.get("message-id", ""))
    in_reply_to = _message_ids(headers.get("in-reply-to", ""))
    return NormalizedEmail(
        message_id=message_id[0] if message_id else None,
        in_reply_to=in_reply_to[0] if in_reply_to else None,
        references=_message_ids(headers.get("references", "")),
        subject=" ".join(headers.get("subject", "").split()),
        sent_at=_sent_at(headers),
        observations=_observations(headers),
        body="\n\n".join(t for t in texts if t),
        quoted="\n\n".join(quoted),
        forwarded=forwarded,
        attachments=tuple(_attachments(root)),
        warnings=tuple(warnings),
        **provider,
    )


def from_gmail(resource: dict[str, Any]) -> NormalizedEmail:
    """A Gmail ``users.messages.get`` resource with ``format=full``."""
    if "payload" not in resource:
        raise EmailParseError("the Gmail message has no payload (fetch it with format=full)")
    return _normalize(
        _gmail_part(resource["payload"]),
        [],
        provider_id=resource.get("id"),
        provider_thread_id=resource.get("threadId"),
        label_ids=tuple(resource.get("labelIds", [])),
    )


def from_eml(data: bytes) -> NormalizedEmail:
    """An uploaded RFC 5322 message (the email fallback, REQ-4.5-12)."""
    message = email.message_from_bytes(data, policy=email.policy.default)
    if not isinstance(message, EmailMessage) or not (
        message.get("from") or message.get("subject") or message.get("message-id")
    ):
        raise EmailParseError("the file is not an RFC 5322 email")
    warnings = ["header_defects"] if message.defects else []
    return _normalize(_eml_part(message), warnings)
