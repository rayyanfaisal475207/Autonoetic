"""The mock SMTP relay captures what ``smtplib`` sends and relays nothing (MVP3 M3-14)."""

import smtplib
from email.message import EmailMessage

import pytest

from autonoetic_mock_providers.smtp import MockSmtpRelay


def message(to: str) -> EmailMessage:
    out = EmailMessage()
    out["From"] = "Autonoetic <digest@autonoetic.example>"
    out["To"] = to
    out["Subject"] = "Your Autonoetic digest"
    out.set_content("Two items.\n.leading dot\n")
    return out


def test_every_message_is_captured_with_its_envelope() -> None:
    with MockSmtpRelay() as relay, smtplib.SMTP(relay.host, relay.port, timeout=5) as smtp:
        smtp.login("relay-user", "relay-pass")
        smtp.send_message(message("me@example.edu"), to_addrs=["me@example.edu"])
        captured = relay.captured
    assert len(captured) == 1
    mail = captured[0]
    assert mail.mail_from == "digest@autonoetic.example"
    assert mail.rcpt_to == ["me@example.edu"]
    assert mail.auth_user == "relay-user"
    assert mail.message["Subject"] == "Your Autonoetic digest"
    assert ".leading dot" in mail.message.get_content()  # dot-stuffing undone


def test_a_temporary_failure_is_answered_once() -> None:
    with MockSmtpRelay() as relay:
        relay.fail_next()
        with smtplib.SMTP(relay.host, relay.port, timeout=5) as smtp:
            with pytest.raises(smtplib.SMTPSenderRefused):
                smtp.send_message(message("me@example.edu"))
            smtp.send_message(message("me@example.edu"))
        assert len(relay.captured) == 1
        relay.clear()
        assert relay.captured == []
