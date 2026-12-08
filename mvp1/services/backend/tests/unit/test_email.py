"""Email normalization shared by Gmail and .eml uploads (MVP2 5, A17; TC-4.5-04, TC-4.5-06)."""

import base64
import json
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import pytest
from autonoetic_mock_providers import SMOKE_WORLD

from autonoetic.email import (
    AddressRole,
    EmailParseError,
    NormalizedEmail,
    from_eml,
    from_gmail,
    group_threads,
    is_role_account,
    to_parsed_document,
)
from autonoetic.email.quotes import split_reply

MESSAGES = SMOKE_WORLD / "gmail" / "messages"


def _gmail(message_id: str) -> dict[str, Any]:
    resource: dict[str, Any] = json.loads((MESSAGES / f"{message_id}.json").read_text("utf-8"))
    return resource


def _eml(
    body: str,
    *,
    html: str | None = None,
    subject: str = "Subject",
    sender: str = "Dr. Sana Javed <sana.javed@example.edu>",
    to: str = "Ayesha Siddiqui <student@example.edu>",
    message_id: str = "<m1@example.edu>",
    extra: dict[str, str] | None = None,
    charset: str = "utf-8",
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = "Mon, 15 Dec 2025 11:40:00 +0500"
    message["Message-ID"] = message_id
    for name, value in (extra or {}).items():
        message[name] = value
    message.set_content(body, charset=charset)
    if html is not None:
        message.add_alternative(html, subtype="html")
    return message


def test_a_plain_gmail_message() -> None:
    message = from_gmail(_gmail("18c1a0001"))
    assert message.subject == "FYP progress review moved"
    assert message.sent_at == datetime(2025, 12, 15, 4, 12, tzinfo=UTC)
    assert message.message_id == "review-moved@example.edu"
    assert message.provider_id == "18c1a0001" and message.label_ids == ("INBOX", "Label_1")
    assert message.body.startswith("Dear Ayesha,")
    assert "Friday 19 December, 11:00, Room 1.02" in message.body
    assert [(o.address, o.role, o.display_name) for o in message.observations] == [
        ("sana.javed@example.edu", AddressRole.FROM, "Dr. Sana Javed"),
        ("student@example.edu", AddressRole.TO, "Ayesha Siddiqui"),
    ]


def test_a_reply_keeps_only_its_new_text() -> None:
    message = from_gmail(_gmail("18c1a0002"))
    # multipart/alternative: the text/plain part is used, the quote and attribution removed.
    assert (
        message.body == "Noted, I will send the updated Gantt chart by Thursday evening.\n\nAyesha"
    )
    assert message.quoted.startswith("On Mon, 15 Dec 2025 at 09:12")
    assert "> The FYP progress review moves" in message.quoted
    assert message.in_reply_to == "review-moved@example.edu"
    assert message.thread_root == "review-moved@example.edu"


def test_eml_and_gmail_give_the_same_message() -> None:
    """The upload fallback and Gmail normalize one message identically (A17)."""
    gmail = from_gmail(_gmail("18c1a0002"))
    resource = _gmail("18c1a0002")
    parts = resource["payload"]["parts"]
    plain, html = (base64.urlsafe_b64decode(p["body"]["data"] + "==").decode() for p in parts)
    eml = from_eml(
        bytes(
            _eml(
                plain,
                html=html,
                subject="Re: FYP progress review moved",
                sender="Ayesha Siddiqui <student@example.edu>",
                to="Dr. Sana Javed <sana.javed@example.edu>",
                message_id="<gantt-reply@example.edu>",
                extra={
                    "In-Reply-To": "<review-moved@example.edu>",
                    "References": "<review-moved@example.edu>",
                },
            )
        )
    )
    for name in ("subject", "sent_at", "body", "observations", "message_id", "references"):
        assert getattr(eml, name) == getattr(gmail, name), name
    assert to_parsed_document(eml).text == to_parsed_document(gmail).text


def test_the_parsed_document_has_subject_headers_and_body_only() -> None:
    document = to_parsed_document(from_gmail(_gmail("18c1a0002")))
    assert [b.kind.value for b in document.blocks] == [
        "heading",
        "paragraph",
        "paragraph",
        "paragraph",
    ]
    assert document.blocks[0].text == "Re: FYP progress review moved"
    assert document.blocks[1].text == (
        "From: Ayesha Siddiqui <student@example.edu>\n"
        "To: Dr. Sana Javed <sana.javed@example.edu>\n"
        "Date: 2025-12-15 06:40 UTC"
    )
    assert "wrote:" not in document.text and "BS Software Engineering" not in document.text


def test_html_only_bodies_drop_quotes_scripts_and_styles() -> None:
    html = (
        "<html><head><style>p{color:red}</style></head><body>"
        "<p>The budget is <b>PKR&nbsp;15,000</b>.</p><script>alert(1)</script>"
        '<div class="gmail_quote"><div>On Mon, X wrote:</div>'
        "<blockquote>The budget was PKR 12,000.</blockquote></div></body></html>"
    )
    message = EmailMessage()
    message["From"] = "a@example.com"
    message["Subject"] = "Budget"
    message.set_content(html, subtype="html")
    normalized = from_eml(bytes(message))
    assert normalized.body == "The budget is PKR 15,000."
    assert "12,000" in normalized.quoted


@pytest.mark.parametrize(
    ("text", "body"),
    [
        (
            "Thanks, see below.\n\n-----Original Message-----\nFrom: X\nOld text",
            "Thanks, see below.",
        ),
        (
            "Agreed.\n\nFrom: Sara Ahmed <sara@example.com>\nSent: Monday\nTo: Ali\n"
            "Subject: Quote\n\nOld text",
            "Agreed.",
        ),
        (
            "Will do.\n\nOn Mon, 15 Dec 2025 at 09:12, Dr. Sana Javed <\nsana@example.edu> wrote:\n"
            "> Please send it.",
            "Will do.",
        ),
        ("Short reply.\n\n-- \nAli Khan\nProject Lead", "Short reply."),
        ("On it.\n\nSent from my iPhone", "On it."),
    ],
)
def test_quotes_and_signatures_are_removed(text: str, body: str) -> None:
    assert split_reply(text)[0] == body


def test_text_that_only_looks_like_a_quote_is_kept() -> None:
    # "From:" at the very top is content (a forwarded header block quoted in prose), and a
    # long tail after "--" is not a signature.
    assert split_reply("From: the syllabus, the exam is on 21 March.")[0].startswith("From:")
    tail = "\n".join(f"line {i}" for i in range(20))
    assert split_reply(f"Notes\n--\n{tail}")[0].endswith("line 19")


def test_a_forwarded_message_is_content() -> None:
    text = (
        "FYI, see the vendor's note.\n\n---------- Forwarded message ---------\n"
        "From: Vendor <sales@example.com>\nDate: Tue\nSubject: Quote\nTo: Sara\n\n"
        "The quote is PKR 90,000, valid until 30 January."
    )
    body, quoted, forwarded = split_reply(text)
    assert forwarded and quoted == ""
    assert "PKR 90,000" in body


def test_role_accounts_are_flagged() -> None:
    for address in ("office@example.edu", "noreply@example.com", "info+events@example.org"):
        assert is_role_account(address), address
    assert not is_role_account("sana.javed@example.edu")
    message = from_eml(
        bytes(_eml("Your books are due.", sender="Library Office <office@example.edu>"))
    )
    assert message.observations[0].role_account is True
    assert message.observations[1].role_account is False


def test_attachments_are_listed_not_read() -> None:
    message = _eml("See the attached plan.")
    message.add_attachment(
        b"%PDF-1.4 tiny", maintype="application", subtype="pdf", filename="plan.pdf"
    )
    message.add_attachment(
        b"x" * (11 * 1024 * 1024), maintype="application", subtype="pdf", filename="big.pdf"
    )
    message.add_attachment(b"PK", maintype="application", subtype="zip", filename="code.zip")
    message.add_attachment("secret attachment text", filename="notes.txt")
    normalized = from_eml(bytes(message))
    assert [(a.filename, a.allowed) for a in normalized.attachments] == [
        ("plan.pdf", True),
        ("big.pdf", False),
        ("code.zip", False),
        ("notes.txt", True),
    ]
    assert normalized.body == "See the attached plan."


def test_a_latin1_email_is_decoded() -> None:
    normalized = from_eml(bytes(_eml("Café meeting at 10:00.", charset="latin-1")))
    assert normalized.body == "Café meeting at 10:00."


def test_threads_follow_headers_not_subjects() -> None:
    def msg(
        mid: str, day: int, reply_to: str | None = None, refs: tuple[str, ...] = ()
    ) -> NormalizedEmail:
        return NormalizedEmail(
            message_id=mid,
            in_reply_to=reply_to,
            references=refs,
            subject="Re: Meeting",
            sent_at=datetime(2025, 12, day, tzinfo=UTC),
            observations=(),
            body="",
            quoted="",
            forwarded=False,
            attachments=(),
        )

    root, reply, reply2 = msg("a", 1), msg("b", 2, "a", ("a",)), msg("c", 3, "b", ("a", "b"))
    late = msg("d", 4, "missing-middle", ("a", "missing-middle"))  # its parent never arrived
    other = msg("x", 2)  # same subject, unrelated
    threads = group_threads([late, other, reply2, root, reply])
    assert [[m.message_id for m in t] for t in threads] == [["a", "b", "c", "d"], ["x"]]


def test_unreadable_inputs_are_refused() -> None:
    with pytest.raises(EmailParseError):
        from_eml(b"\x00\x01 not an email")
    with pytest.raises(EmailParseError):
        from_gmail({"id": "1", "threadId": "1"})
