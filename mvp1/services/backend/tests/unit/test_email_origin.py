"""MVP2 2: origin fingerprints for email evidence; a forward is not an independent origin."""

from email.message import EmailMessage

from autonoetic.email import from_eml
from autonoetic.email.document import to_parsed_document
from autonoetic.email.origin import canonical_from_chunks, origin_at, origin_ranges

NOTICE = "The CS-401 midterm moves to Hall C.\n\nBring your student card."


def _eml(body: str, *, subject: str, sender: str, message_id: str) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "Ayesha Siddiqui <student@example.edu>"
    message["Subject"] = subject
    message["Date"] = "Mon, 15 Dec 2025 11:40:00 +0500"
    message["Message-ID"] = message_id
    message.set_content(body)
    return bytes(message)


def _ranges(raw: bytes) -> tuple[str, tuple]:  # type: ignore[type-arg]
    message = from_eml(raw)
    text = to_parsed_document(message).text
    return text, origin_ranges(text)


def test_a_forward_shares_the_origin_of_the_message_it_forwards() -> None:
    original_text, original = _ranges(
        _eml(
            NOTICE + "\n\n-- \nRegistrar's Office",
            subject="Midterm room",
            sender="Registrar <registrar@example.edu>",
            message_id="<r1@example.edu>",
        )
    )
    forward_text, forward = _ranges(
        _eml(
            "FYI, see below.\n\n---------- Forwarded message ---------\n"
            "From: Registrar <registrar@example.edu>\nDate: Mon, 15 Dec 2025 at 11:40\n"
            "Subject: Midterm room\nTo: Ayesha Siddiqui <student@example.edu>\n\n"
            + NOTICE
            + "\n\n-- \nRegistrar's Office",
            subject="Fwd: Midterm room",
            sender="Sara Iqbal <sara@example.edu>",
            message_id="<f1@example.edu>",
        )
    )
    assert len(original) == 1 and not original[0].forwarded
    assert [r.forwarded for r in forward] == [False, True]
    # The forwarded block has the original's origin; Sara's own line has her own.
    assert forward[1].fingerprint == original[0].fingerprint
    assert forward[0].fingerprint != original[0].fingerprint
    hall = forward_text.index("Hall C")
    assert origin_at(forward, hall, "item") == original[0].fingerprint
    assert origin_at(forward, forward_text.index("FYI"), "item") == forward[0].fingerprint
    assert origin_at(original, original_text.index("Hall C"), "item") == original[0].fingerprint


def test_the_same_text_from_another_sender_is_the_same_origin_and_new_text_is_not() -> None:
    _, first = _ranges(
        _eml(NOTICE, subject="Room", sender="A <a@example.edu>", message_id="<a@example.edu>")
    )
    _, second = _ranges(
        _eml(NOTICE, subject="Room!", sender="B <b@example.edu>", message_id="<b@example.edu>")
    )
    _, other = _ranges(
        _eml(
            "The CS-401 midterm moves to Hall D.",
            subject="Room",
            sender="A <a@example.edu>",
            message_id="<c@example.edu>",
        )
    )
    assert first[0].fingerprint == second[0].fingerprint
    assert other[0].fingerprint != first[0].fingerprint


def test_canonical_text_is_rebuilt_from_chunks() -> None:
    text = "Subject\n\nFrom: A\n\nBody line."
    chunks = [(0, "Subject"), (9, "From: A"), (18, "Body line.")]
    assert canonical_from_chunks(chunks) == text
    assert canonical_from_chunks([]) == ""
    assert origin_at((), 3, "item") == "item"
