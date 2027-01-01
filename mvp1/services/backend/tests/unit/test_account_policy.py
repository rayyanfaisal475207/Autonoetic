"""Account policy (MVP 1–3 completion R4): common passwords (REQ-4.1-02), the server's own
product terms and the registration time zone (REQ-4.1-01)."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from autonoetic.api.fields import IanaTimezone
from autonoetic.api.routes_auth import RegisterRequest
from autonoetic.api.routes_profile import ProfileUpdate
from autonoetic.auth import terms as terms_module
from autonoetic.auth.passwords import (
    COMMON_PASSWORDS_PATH,
    WeakPasswordError,
    check_password_policy,
    common_passwords,
    is_common_password,
)
from autonoetic.auth.terms import OutdatedTermsError, current_terms, product_terms

MVP1 = Path(__file__).resolve().parents[4]


def test_the_bundled_list_is_seclists_top_10k_with_its_licence() -> None:
    listed = common_passwords()
    assert len(listed) >= 9_900
    assert {"password", "123456", "qwerty", "iloveyou"} <= listed
    licence = (COMMON_PASSWORDS_PATH.parent / "common-passwords-LICENSE.txt").read_text()
    assert licence.startswith("MIT License") and "Daniel Miessler" in licence
    register = (MVP1 / "datasets" / "LICENCES.md").read_text(encoding="utf-8")
    assert "| common-passwords-10k |" in register


@pytest.mark.parametrize(
    "password",
    [
        "password1234",  # listed word, digits added
        "Football2024!",
        "P@ssw0rd2024!",  # look-alike symbols
        "Pa$$w0rd!!!!",
        "qwertyqwerty",  # a listed word twice
        "iloveyou1234",
        "123456789012",  # a straight run
        "abcdefghijkl",
        "0987654321098",
        "aaaaaaaaaaaa",
        "   SUNSHINE2026   ",
    ],
)
def test_common_passwords_are_refused(password: str) -> None:
    assert is_common_password(password)
    with pytest.raises(WeakPasswordError, match="too common"):
        check_password_policy(password)


@pytest.mark.parametrize(
    "password",
    [
        "correct horse battery staple",
        "Meeting-notes-v3!",
        "Xy7!kQ9#mR2$",
        "dragon!8472$91kq",
        "Summer#Reading2027",
        "Tr0ub4dor&3xq",
    ],
)
def test_uncommon_passwords_pass(password: str) -> None:
    assert not is_common_password(password)
    check_password_policy(password)


def test_length_is_still_checked_first() -> None:
    with pytest.raises(WeakPasswordError, match="at least 12"):
        check_password_policy("Xy7!kQ9#")


def test_the_product_terms_come_from_the_config_file() -> None:
    raw = json.loads((MVP1 / "config" / "accounts" / "product-terms.json").read_text())
    terms = product_terms()
    assert terms.version == raw["version"]
    assert terms.text == "\n\n".join(raw["paragraphs"])
    assert terms.text_hash.startswith("sha256:")


def test_only_the_current_terms_are_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = product_terms()
    assert current_terms(None) == current
    assert current_terms(current.version, current.text) == current
    with pytest.raises(OutdatedTermsError) as stale:
        current_terms("0.1")
    assert stale.value.current == current
    with pytest.raises(OutdatedTermsError):
        current_terms(current.version, current.text + " (edited by the client)")
    # A new version in the file is the only way the terms change.
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"version": "2.0", "paragraphs": ["One.", "Two."]}))
    monkeypatch.setenv(terms_module.PRODUCT_TERMS_ENV, str(path))
    assert product_terms().version == "2.0" and product_terms().text == "One.\n\nTwo."
    with pytest.raises(OutdatedTermsError):
        current_terms(current.version)


def test_every_tenant_transaction_names_the_current_terms_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Migration 0063: ``product_consent_active()`` counts only a consent to the version the
    tenant statement sets, so that version always follows the terms file."""
    from uuid import uuid4

    from autonoetic.db import engine as engine_module

    user = uuid4()
    assert engine_module._tenant(user) == {
        "user_id": str(user),
        "terms_version": product_terms().version,
    }
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"version": "9.9", "paragraphs": ["New."]}))
    monkeypatch.setenv(terms_module.PRODUCT_TERMS_ENV, str(path))
    assert engine_module._tenant(user)["terms_version"] == "9.9"
    assert "app.product_terms_version" in str(engine_module._SET_TENANT)


class _Zone(BaseModel):
    zone: IanaTimezone


@pytest.mark.parametrize("zone", ["Mars/Olympus", "GMT+5", "../etc", "Asia/Karach"])
def test_unknown_time_zones_are_refused_at_registration_and_on_the_profile(zone: str) -> None:
    with pytest.raises(ValidationError, match="unknown IANA timezone"):
        _Zone(zone=zone)
    with pytest.raises(ValidationError, match="unknown IANA timezone"):
        RegisterRequest.model_validate(
            {
                "email": "a@example.edu",
                "password": "x" * 12,
                "display_name": "A",
                "timezone": zone,
                "accept_product_consent": True,
            }
        )
    with pytest.raises(ValidationError, match="unknown IANA timezone"):
        ProfileUpdate.model_validate({"timezone": zone})


def test_a_registration_needs_no_terms_text() -> None:
    body = RegisterRequest.model_validate(
        {
            "email": "a@example.edu",
            "password": "x" * 12,
            "display_name": "A",
            "timezone": "America/New_York",
            "accept_product_consent": True,
        }
    )
    assert body.product_consent_version is None and body.product_consent_text is None
