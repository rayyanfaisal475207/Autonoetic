"""ext-contract 1.0.0 (extension plan module M01)."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from autonoetic_contracts.enums import RetainedDataPolicy
from autonoetic_contracts.errors import ErrorCode, ProblemDetails
from autonoetic_contracts.ext import EXT_CONTRACT_VERSION
from autonoetic_contracts.ext.auth import AuthorizationCodeGrant, RefreshTokenGrant, TokenRequest
from autonoetic_contracts.ext.compat import ContractVersion, is_supported, supported_range
from autonoetic_contracts.ext.events import (
    BatchRequest,
    ContentEvent,
    EventResult,
    FeedbackEvent,
    MetadataEvent,
)
from autonoetic_contracts.ext.lifecycle import (
    DeletionRequest,
    DeletionStatus,
    DisconnectResult,
)
from autonoetic_contracts.ext.review import IdentityReview, MemoryAction
from autonoetic_contracts.ext.sync import Command, PrivacyRuleSet, ScoreBands, ScoreWeights
from autonoetic_contracts.ids import content_hash, uuid7
from autonoetic_contracts.schema_export import EXT_CONTRACTS, render

EPOCH = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
LATER = EPOCH + timedelta(hours=1)
URL_ID = content_hash("https://arxiv.org/abs/2501.00001")
TEXT = "Personal world models keep an evidence-backed state of a user's work."


def v7(offset_s: int = 0) -> UUID:
    return uuid7(EPOCH + timedelta(seconds=offset_s))


def metadata(**changes: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": str(v7()),
        "event_version": EXT_CONTRACT_VERSION,
        "install_id": str(uuid4()),
        "consent_epoch": EPOCH.isoformat(),
        "observed_at": LATER.isoformat(),
        "visit_session_id": str(uuid4()),
        "privacy_level": "full",
        "privacy_rule_ref": {"scope": "site", "rule_version": 12},
        "url_id": URL_ID,
        "normalized_url": "https://arxiv.org/abs/2501.00001",
        "domain": "arxiv.org",
        "title": "Personal World Models",
        "visit_count_in_session": 1,
        "engagement_active_s": 312,
        "is_revisit": True,
        "importance": {
            "score": 64,
            "components": {"G": 70, "P": 55, "I": 40, "V": 30, "E": 52, "F": 0},
            "weights_version": "extw_1",
        },
        "content_version_id": content_hash(TEXT),
        "processing_state": "queued_content",
        "retry_count": 0,
    }
    event.update(changes)
    return event


def content(**changes: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": str(v7(1)),
        "event_version": EXT_CONTRACT_VERSION,
        "install_id": str(uuid4()),
        "metadata_event_id": str(v7()),
        "observed_at": LATER.isoformat(),
        "privacy_level": "full",
        "url_id": URL_ID,
        "content_version_id": content_hash(TEXT),
        "readable_text": TEXT,
        "truncated": False,
        "extraction_method": "readability@0.6.0",
        "language": "en",
    }
    event.update(changes)
    return event


# --- metadata events ---------------------------------------------------------------------------


def test_valid_metadata_event() -> None:
    event = MetadataEvent.model_validate(metadata())
    assert event.importance.components.G == 70


def test_metadata_only_event_without_content() -> None:
    MetadataEvent.model_validate(
        metadata(
            privacy_level="metadata_only", processing_state="metadata_only", content_version_id=None
        )
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"privacy_level": "private"},
        {"readable_text": "leaked page text"},
        {"password": "x"},
        {"event_id": str(uuid4())},
        {"event_version": "2.0.0"},
        {"observed_at": (EPOCH - timedelta(seconds=1)).isoformat()},
        {"engagement_active_s": 1801},
        {"visit_count_in_session": 0},
        {"url_id": "deadbeef"},
        {"consent_epoch": "2026-12-01T10:00:00"},
        {"privacy_level": "metadata_only"},
        {"processing_state": "queued_content", "content_version_id": None},
    ],
)
def test_invalid_metadata_events(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MetadataEvent.model_validate(metadata(**changes))


# --- content events ----------------------------------------------------------------------------


def test_valid_content_event() -> None:
    ContentEvent.model_validate(content())


def test_content_hash_must_match_the_text() -> None:
    with pytest.raises(ValidationError, match="sha256 of readable_text"):
        ContentEvent.model_validate(content(content_version_id=content_hash("other text")))


def test_content_is_capped_at_100_kb_of_utf8() -> None:
    text = "é" * 60_000  # 60 000 characters, 120 000 bytes
    with pytest.raises(ValidationError, match="bytes"):
        ContentEvent.model_validate(
            content(readable_text=text, content_version_id=content_hash(text))
        )


@pytest.mark.parametrize(
    "changes",
    [{"privacy_level": "metadata_only"}, {"extraction_method": "Readability"}, {"cookie": "a=b"}],
)
def test_invalid_content_events(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ContentEvent.model_validate(content(**changes))


# --- batches and results -----------------------------------------------------------------------


def test_batch_limits_and_unique_ids() -> None:
    BatchRequest.model_validate({"events": [metadata(event_id=str(v7(i))) for i in range(50)]})
    with pytest.raises(ValidationError):
        BatchRequest.model_validate({"events": [metadata(event_id=str(v7(i))) for i in range(51)]})
    same_id = str(v7())
    with pytest.raises(ValidationError, match="unique"):
        BatchRequest.model_validate(
            {"events": [metadata(event_id=same_id), metadata(event_id=same_id)]}
        )
    with pytest.raises(ValidationError):
        BatchRequest.model_validate({"events": []})


def test_event_result_rules() -> None:
    EventResult(event_id=v7(), status="accepted")
    EventResult(event_id=v7(), status="rejected", code=ErrorCode.CONSENT_EPOCH_STALE)
    with pytest.raises(ValidationError):
        EventResult(event_id=v7(), status="rejected")
    with pytest.raises(ValidationError):
        EventResult(event_id=v7(), status="duplicate", retryable=True)


def test_feedback_needs_a_target() -> None:
    base = {
        "event_id": str(v7()),
        "event_version": "1.0.0",
        "install_id": str(uuid4()),
        "observed_at": LATER.isoformat(),
        "feedback_type": "save",
    }
    FeedbackEvent.model_validate({**base, "target": {"url_id": URL_ID}})
    FeedbackEvent.model_validate({**base, "target": {"memory_id": str(uuid4())}})
    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate({**base, "target": {}})
    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate({**base, "target": {"content_version_id": content_hash(TEXT)}})


# --- config, rules, commands -------------------------------------------------------------------


def test_default_weights_and_bands_are_the_spec_values() -> None:
    weights, bands = ScoreWeights(), ScoreBands()
    assert (weights.G, weights.P, weights.I, weights.V, weights.E, weights.F) == (
        0.30,
        0.20,
        0.15,
        0.10,
        0.10,
        0.15,
    )
    assert (bands.low_max, bands.medium_max, bands.important_max) == (30, 60, 80)
    with pytest.raises(ValidationError, match="sum to 1.0"):
        ScoreWeights(G=0.5)
    with pytest.raises(ValidationError):
        ScoreBands(low_max=60, medium_max=30)


def rule(pattern: str, level: str = "private") -> dict[str, Any]:
    return {
        "rule_id": str(uuid4()),
        "scope": "site",
        "pattern_normalized": pattern,
        "level": level,
        "origin": "user",
        "author": "extension",
        "updated_at": EPOCH.isoformat(),
    }


def test_rule_sets_are_unique_per_pattern() -> None:
    PrivacyRuleSet.model_validate(
        {"rule_version": 3, "rules": [rule("bank.example"), rule("arxiv.org", "full")]}
    )
    with pytest.raises(ValidationError, match="one rule per"):
        PrivacyRuleSet.model_validate(
            {"rule_version": 3, "rules": [rule("a.org"), rule("a.org", "full")]}
        )


def test_command_payloads() -> None:
    base = {"command_id": str(uuid4()), "issued_at": EPOCH.isoformat()}
    Command.model_validate({**base, "type": "pause_collection"})
    Command.model_validate({**base, "type": "disconnect", "choice": "stop_and_exclude"})
    Command.model_validate(
        {**base, "type": "update_rules", "rules": {"rule_version": 1, "rules": []}}
    )
    with pytest.raises(ValidationError):
        Command.model_validate({**base, "type": "disconnect"})
    with pytest.raises(ValidationError):
        Command.model_validate({**base, "type": "purge_queue", "choice": "stop_collection"})


# --- deletion and disconnect -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("scope", "fields", "valid"),
    [
        ("item", {"url_id": URL_ID}, True),
        ("item", {"memory_id": str(uuid4())}, True),
        ("item", {}, False),
        ("site", {"domain": "example.org"}, True),
        ("site", {"domain": "example.org", "url_id": URL_ID}, False),
        ("period", {"period_start": EPOCH.isoformat(), "period_end": LATER.isoformat()}, True),
        ("period", {"period_start": LATER.isoformat(), "period_end": EPOCH.isoformat()}, False),
        ("period", {"period_start": EPOCH.isoformat()}, False),
        ("all", {}, True),
        ("all", {"domain": "example.org"}, False),
    ],
)
def test_deletion_scopes(scope: str, fields: dict[str, Any], valid: bool) -> None:
    body = {"request_id": str(v7()), "scope": scope, "requested_at": EPOCH.isoformat(), **fields}
    if valid:
        DeletionRequest.model_validate(body)
    else:
        with pytest.raises(ValidationError):
            DeletionRequest.model_validate(body)


def test_deletion_status_rules() -> None:
    base = {"deletion_id": str(uuid4()), "scope": "all", "requested_at": EPOCH.isoformat()}
    DeletionStatus.model_validate({**base, "state": "in_progress"})
    DeletionStatus.model_validate({**base, "state": "completed", "completed_at": LATER.isoformat()})
    DeletionStatus.model_validate(
        {**base, "state": "partially_failed", "failed_stores": ["chroma"]}
    )
    with pytest.raises(ValidationError):
        DeletionStatus.model_validate({**base, "state": "completed"})
    with pytest.raises(ValidationError):
        DeletionStatus.model_validate({**base, "state": "partially_failed"})


def test_disconnect_choices_map_to_retained_data_policy() -> None:
    DisconnectResult(choice="stop_collection", retained_data_policy=RetainedDataPolicy.USABLE)
    DisconnectResult(choice="stop_and_exclude", retained_data_policy=RetainedDataPolicy.EXCLUDED)
    DisconnectResult(
        choice="stop_and_delete",
        retained_data_policy=RetainedDataPolicy.DELETE_REQUESTED,
        deletion_id=uuid4(),
    )
    with pytest.raises(ValidationError):
        DisconnectResult(choice="stop_collection", retained_data_policy=RetainedDataPolicy.DELETED)
    with pytest.raises(ValidationError):
        DisconnectResult(
            choice="stop_and_delete", retained_data_policy=RetainedDataPolicy.DELETE_REQUESTED
        )


# --- review -----------------------------------------------------------------------------------


def test_memory_action_label_rules() -> None:
    MemoryAction(request_id=v7(), action="correct", corrected_label="Researching RAG")
    MemoryAction(request_id=v7(), action="save")
    with pytest.raises(ValidationError):
        MemoryAction(request_id=v7(), action="correct")
    with pytest.raises(ValidationError):
        MemoryAction(request_id=v7(), action="ignore", corrected_label="x")


@pytest.mark.parametrize(
    ("confidence", "valid"), [(0.5, True), (0.9, True), (0.95, False), (0.4, False)]
)
def test_identity_reviews_only_cover_the_ask_band(confidence: float, valid: bool) -> None:
    candidate = {"display_name": "Ali", "context": "Supervisor", "source": "calendar"}
    body = {
        "review_id": str(uuid4()),
        "candidates": [{**candidate, "candidate_id": str(uuid4())} for _ in range(2)],
        "confidence": confidence,
        "created_at": EPOCH.isoformat(),
    }
    if valid:
        IdentityReview.model_validate(body)
    else:
        with pytest.raises(ValidationError):
            IdentityReview.model_validate(body)


# --- auth and compatibility --------------------------------------------------------------------

REDIRECT = "https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/cb"


def test_token_request_is_discriminated_by_grant_type() -> None:
    adapter: TypeAdapter[AuthorizationCodeGrant | RefreshTokenGrant] = TypeAdapter(TokenRequest)
    code = adapter.validate_python(
        {
            "grant_type": "authorization_code",
            "code": "c" * 32,
            "code_verifier": "v" * 43,
            "redirect_uri": REDIRECT,
            "install_id": str(uuid4()),
            "ext_version": "0.1.0",
            "contract_version": EXT_CONTRACT_VERSION,
        }
    )
    assert isinstance(code, AuthorizationCodeGrant)
    refresh = adapter.validate_python(
        {"grant_type": "refresh_token", "refresh_token": "r" * 32, "install_id": str(uuid4())}
    )
    assert isinstance(refresh, RefreshTokenGrant)
    with pytest.raises(ValidationError):
        adapter.validate_python({"grant_type": "password", "username": "a", "password": "b"})
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {**code.model_dump(mode="json"), "redirect_uri": "https://evil.example.org/cb"}
        )
    with pytest.raises(ValidationError):
        adapter.validate_python({**code.model_dump(mode="json"), "code_verifier": "short"})


def test_contract_compatibility_serves_current_and_previous_minor() -> None:
    assert supported_range("1.0.0") == (ContractVersion(1, 0, 0), ContractVersion(1, 0, 0))
    assert supported_range("1.3.2") == (ContractVersion(1, 2, 0), ContractVersion(1, 3, 2))
    assert is_supported("1.0.0", "1.0.0")
    assert is_supported("1.0.7", "1.0.0")
    assert is_supported("1.2.0", "1.3.0")
    assert not is_supported("1.1.0", "1.3.0")
    assert not is_supported("1.4.0", "1.3.0")
    assert not is_supported("2.0.0", "1.3.0")
    with pytest.raises(ValueError, match="MAJOR.MINOR.PATCH"):
        ContractVersion.parse("1.0")


def test_extension_403_codes_keep_their_status() -> None:
    problem = ProblemDetails.build(403, ErrorCode.DEVICE_REVOKED)
    assert (problem.status, problem.code, problem.retryable) == (
        403,
        ErrorCode.DEVICE_REVOKED,
        False,
    )


# --- schema-wide privacy rules -----------------------------------------------------------------

FORBIDDEN_FIELD = re.compile(r"password|passwd|cookie|credential|secret|form|token", re.IGNORECASE)
AUTH_SCHEMAS = {"ext-token-request", "ext-token-response", "ext-revoke-request"}


def _property_names(node: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                names.update(value)
            names |= _property_names(value)
    elif isinstance(node, list):
        for item in node:
            names |= _property_names(item)
    return names


@pytest.mark.parametrize("name", sorted(EXT_CONTRACTS))
def test_no_ext_schema_has_a_sensitive_field(name: str) -> None:
    schema = json.loads(render()[f"{name}.schema.json"])
    names = _property_names(schema)
    if name in AUTH_SCHEMAS:
        names -= {"access_token", "refresh_token", "token_type"}
    assert not {n for n in names if FORBIDDEN_FIELD.search(n)}, names


@pytest.mark.parametrize("name", sorted(EXT_CONTRACTS))
def test_every_ext_object_forbids_unknown_fields(name: str) -> None:
    def objects(node: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                found.append(node)
            for value in node.values():
                found += objects(value)
        elif isinstance(node, list):
            for item in node:
                found += objects(item)
        return found

    schema = json.loads(render()[f"{name}.schema.json"])
    assert objects(schema)
    for obj in objects(schema):
        assert obj.get("additionalProperties") is False, obj.get("title")


def test_private_is_never_a_wire_privacy_level() -> None:
    for name in ("ext-metadata-event", "ext-content-event", "ext-activity-page"):
        assert '"private"' not in render()[f"{name}.schema.json"]
