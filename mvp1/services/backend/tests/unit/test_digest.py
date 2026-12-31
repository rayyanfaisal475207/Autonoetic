"""The email digest's message, its one recipient and its relay (MVP3 M3-14; REQ-4.16-09, SAFE-06).

The database side (which items, the switch, once a day) is in ``tests/integration/test_digest.py``.
"""

import ast
from datetime import UTC, date, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from autonoetic_mock_providers.smtp import MockSmtpRelay
from pydantic import ValidationError
from sqlalchemy.engine import Engine

import autonoetic
from autonoetic.clock import SimulatedClock
from autonoetic.config.settings import Settings
from autonoetic.email.digest import (
    Digest,
    DigestGroup,
    DigestSendError,
    check_only_to_holder,
    clean,
    render,
    run_digest,
    smtp_send,
)

NOW = datetime(2026, 3, 2, 13, 0, tzinfo=UTC)
HOLDER = "ayesha@student.example.edu"


def settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "smtp_host": "127.0.0.1",
        "smtp_port": 2525,
        "smtp_security": "none",
        "smtp_from": "Autonoetic <digest@autonoetic.example>",
        "smtp_timeout_s": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def digest() -> Digest:
    return Digest(
        recipient=HOLDER,
        local_date=date(2026, 3, 2),
        notification_ids=(),
        groups=(
            DigestGroup(
                "Thesis chapter 3", ("5 h spare before 15 March", "Literature table due 8 March")
            ),
            DigestGroup("Prepare for the review with Omar", ()),
        ),
    )


def test_the_digest_is_plain_text_to_the_holder_with_grouped_titles() -> None:
    message = render(digest(), settings(), NOW)
    assert message["To"] == HOLDER
    assert message["From"] == "Autonoetic <digest@autonoetic.example>"
    assert message["Subject"] == "Your Autonoetic digest — 2 Mar"
    assert message["Auto-Submitted"] == "auto-generated"
    for header in ("Cc", "Bcc", "Reply-To"):
        assert message[header] is None
    assert message.get_content() == (
        "Thesis chapter 3 (2 items)\n"
        "  · 5 h spare before 15 March\n"
        "  · Literature table due 8 March\n"
        "\n"
        "Prepare for the review with Omar\n"
        "\n"
        "Open Autonoetic to see the sources. Change this in Settings.\n"
    )


def test_titles_are_one_clean_line() -> None:
    assert clean("Reply to\r\nBcc: someone@example.com") == "Reply to Bcc: someone@example.com"
    assert len(clean("x" * 500)) == 200


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("Cc", "someone@example.com"),
        ("Bcc", "someone@example.com"),
        ("Reply-To", "someone@example.com"),
    ],
)
def test_a_message_naming_anyone_else_is_refused(header: str, value: str) -> None:
    message = render(digest(), settings(), NOW)
    message[header] = value
    with pytest.raises(DigestSendError):
        check_only_to_holder(message, HOLDER)


def test_a_message_to_another_address_is_refused() -> None:
    message = render(digest(), settings(), NOW)
    with pytest.raises(DigestSendError):
        check_only_to_holder(message, "someone@example.com")
    del message["To"]
    message["To"] = f"{HOLDER}, someone@example.com"
    with pytest.raises(DigestSendError):
        check_only_to_holder(message, HOLDER)


def test_the_relay_gets_one_message_for_the_holder_alone() -> None:
    with MockSmtpRelay() as relay:
        chosen = settings(smtp_port=relay.port, smtp_username="relay", smtp_password="pw")
        smtp_send(chosen, render(digest(), chosen, NOW), HOLDER)
        captured = relay.captured
    assert len(captured) == 1
    assert captured[0].rcpt_to == [HOLDER]
    assert captured[0].mail_from == "digest@autonoetic.example"
    assert captured[0].auth_user == "relay"
    assert captured[0].message["Subject"] == "Your Autonoetic digest — 2 Mar"


def test_nothing_reaches_the_relay_when_the_message_names_someone_else() -> None:
    with MockSmtpRelay() as relay:
        chosen = settings(smtp_port=relay.port)
        message = render(digest(), chosen, NOW)
        message["Bcc"] = "someone@example.com"
        with pytest.raises(DigestSendError):
            smtp_send(chosen, message, HOLDER)
        assert relay.captured == []
        assert relay.state.commands == []  # no connection was even opened


def test_no_relay_means_no_digest() -> None:
    def never(_: Settings, __: EmailMessage, ___: str) -> None:
        raise AssertionError("nothing is sent")

    unconfigured = Settings(environment="test")
    assert not unconfigured.smtp_enabled
    assert not Settings(environment="test", smtp_host="relay.example.org").smtp_enabled
    clock = SimulatedClock(NOW)
    outcome = run_digest(cast(Engine, None), clock, UUID(int=1), unconfigured, never)
    assert outcome == "relay_off"


def test_unencrypted_smtp_is_for_local_and_test_only() -> None:
    assert settings(environment="local").smtp_security == "none"
    with pytest.raises(ValidationError, match="SMTP_SECURITY"):
        settings(environment="staging")
    assert settings(environment="staging", smtp_security="starttls").smtp_enabled


def test_only_the_digest_imports_a_mail_library() -> None:
    """SAFE-06: the digest is the product's only way to send email."""
    package = Path(autonoetic.__file__).parent
    senders = set()
    for path in package.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n.split(".")[0] in ("smtplib", "aiosmtplib") for n in names):
                senders.add(path.relative_to(package).as_posix())
    assert senders == {"email/digest.py"}
