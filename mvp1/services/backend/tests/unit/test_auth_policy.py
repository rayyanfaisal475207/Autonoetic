import pytest

from autonoetic.auth.passwords import (
    WeakPasswordError,
    hash_client_value,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)
from autonoetic.config import Settings
from autonoetic.db.roles import API_LOGIN, EVAL_LOGIN, RELAY_LOGIN, SYNC_LOGIN
from autonoetic.policy.audit import _check_details
from autonoetic.policy.consent import ConsentError, validate_consent_type

GOOD = "a long enough passphrase"


def test_password_hash_round_trip() -> None:
    stored = hash_password(GOOD)
    assert stored.startswith("$argon2id$")
    assert verify_password(stored, GOOD)
    assert not verify_password(stored, GOOD + "!")


def test_unknown_account_never_verifies() -> None:
    assert not verify_password(None, GOOD)
    assert not verify_password("not-a-hash", GOOD)


@pytest.mark.parametrize("password", ["short", "x" * 1025])
def test_password_policy(password: str) -> None:
    with pytest.raises(WeakPasswordError):
        hash_password(password)


def test_session_tokens_are_random_and_only_hashes_are_kept() -> None:
    token_a, hash_a = new_session_token()
    token_b, _ = new_session_token()
    assert token_a != token_b
    assert hash_a == hash_token(token_a) != token_a
    assert len(hash_a) == 64


def test_client_values_are_hashed() -> None:
    assert hash_client_value(None) is None
    hashed = hash_client_value("203.0.113.7")
    assert hashed is not None and "203" not in hashed


@pytest.mark.parametrize(
    "consent_type",
    ["product", "research_reporting", "source:0190f5c9-0000-7000-8000-000000000001"],
)
def test_valid_consent_types(consent_type: str) -> None:
    assert validate_consent_type(consent_type) == consent_type


@pytest.mark.parametrize("consent_type", ["marketing", "source:not-a-uuid", ""])
def test_invalid_consent_types(consent_type: str) -> None:
    with pytest.raises(ConsentError):
        validate_consent_type(consent_type)


def test_audit_details_reject_content() -> None:
    _check_details({"consent_type": "product", "ids": ["a", "b"]})
    with pytest.raises(ValueError):
        _check_details({"text": "x" * 129})
    with pytest.raises(ValueError):
        _check_details({"nested": {"a": 1}})


def test_login_role_passwords_are_required() -> None:
    with pytest.raises(ValueError, match="autonoetic_api"):
        Settings(api_db_password=None).login_role_passwords()
    settings = Settings(
        api_db_password="a", eval_db_password="b", relay_db_password="c", sync_db_password="d"
    )
    assert settings.login_role_passwords() == {
        API_LOGIN: "a",
        EVAL_LOGIN: "b",
        RELAY_LOGIN: "c",
        SYNC_LOGIN: "d",
    }


def test_cookies_are_secure_outside_local_development() -> None:
    assert Settings(environment="local").secure_cookies is False
    assert Settings(environment="staging").secure_cookies is True
    assert Settings(environment="local", cookie_secure=True).secure_cookies is True
