"""MVP2 1: the logistic score and the per-source policy table (TC-4.8-01, REQ-4.8-02/-03)."""

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from autonoetic.identity.features import Features
from autonoetic.identity.mentions import SourceType
from autonoetic.identity.policy import (
    DEFAULT_PATH,
    Band,
    PolicyError,
    load_policy,
    parse_policy,
)

POLICY = load_policy()
BASE = Features(
    email_exact=False,
    email_domain_match=False,
    name_jw=0.0,
    token_overlap=0.0,
    context_overlap=False,
    role_account=False,
    source_type="gmail",
    conflicting_attribute=False,
)


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def band(**kw: object) -> tuple[Band, str, float]:
    f = replace(BASE, **kw)  # type: ignore[arg-type]
    score = POLICY.score(f)
    d = POLICY.decide(f, score)
    return d.band, d.reason_code, score


def test_the_policy_file_is_yaml_and_reads_the_same_without_a_yaml_library() -> None:
    raw = DEFAULT_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert data["policy_version"] == POLICY.version == "identity-policy-v1"
    assert data["weights"]["role_account"] == POLICY.weights["role_account"] == -3.0
    assert {s.value for s in SourceType} <= set(data["source_policy"])
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    assert json.loads(body) == data


def test_the_score_is_the_main_plans_weighted_logistic() -> None:
    f = replace(BASE, email_exact=True, name_jw=0.95, context_overlap=True)
    assert POLICY.score(f) == pytest.approx(sigmoid(3.0 + 1.5 + 1.0 - 1.0))
    g = replace(BASE, name_jw=0.91, email_domain_match=True, role_account=True)
    assert POLICY.score(g) == pytest.approx(sigmoid(0.5 - 3.0 - 1.0))
    h = replace(BASE, name_jw=1.0, conflicting_attribute=True)
    assert POLICY.score(h) == pytest.approx(sigmoid(1.5 - 2.5 - 1.0))


# --- TC-4.8-01 -----------------------------------------------------------------------------


def test_same_non_role_email_auto_merges() -> None:
    assert band(email_exact=True, name_jw=1.0)[:2] == (Band.AUTO_MERGE, "EMAIL_EXACT")
    assert band(email_exact=True, source_type="extraction")[0] is Band.AUTO_MERGE


def test_a_display_name_alone_never_merges_for_gmail_calendar_or_drive() -> None:
    for source in ("gmail", "calendar", "eml", "drive"):
        for context in (False, True):
            for domain in (False, True):
                b, _, score = band(
                    source_type=source, name_jw=1.0, token_overlap=1.0,
                    context_overlap=context, email_domain_match=domain,
                )  # fmt: skip
                assert b is not Band.AUTO_MERGE, (source, context, domain, score)
    assert band(source_type="calendar", name_jw=1.0)[:2] == (
        Band.KEEP_SEPARATE,
        "NAME_ONLY_NO_CONTEXT",
    )


def test_a_role_account_never_merges() -> None:
    for source in ("gmail", "calendar", "extraction", "browser", "contacts", "github"):
        assert band(source_type=source, role_account=True, email_exact=True, name_jw=1.0,
                    context_overlap=True)[:2] == (Band.KEEP_SEPARATE, "ROLE_ACCOUNT")  # fmt: skip


def test_an_extracted_name_never_auto_merges_without_an_exact_address() -> None:
    for context in (False, True):
        for domain in (False, True):
            b, _, _ = band(source_type="extraction", name_jw=1.0, token_overlap=1.0,
                           context_overlap=context, email_domain_match=domain)  # fmt: skip
            assert b is not Band.AUTO_MERGE
    # With context, a name match is a question (score 0.82 >= 0.70); without, kept separate.
    assert band(source_type="extraction", name_jw=1.0, context_overlap=True)[0] is Band.ASK_USER
    assert band(source_type="extraction", name_jw=1.0)[0] is Band.KEEP_SEPARATE


def test_mid_band_goes_to_review() -> None:
    b, reason, score = band(source_type="gmail", name_jw=0.95, context_overlap=True)
    assert b is Band.ASK_USER and reason == "REVIEW_GMAIL_CALENDAR"
    assert 0.60 <= score <= 0.90


def test_conflicting_verified_addresses_keep_separate() -> None:
    b, reason, _ = band(name_jw=1.0, context_overlap=True, conflicting_attribute=True)
    assert (b, reason) == (Band.KEEP_SEPARATE, "CONFLICTING_ATTRIBUTE")


def test_browser_needs_a_high_score_and_context_or_a_verified_address() -> None:
    assert band(source_type="browser", email_exact=True)[0] is not Band.AUTO_MERGE
    f = replace(BASE, source_type="browser", email_exact=True)
    assert POLICY.decide(f, POLICY.score(f), verified_email=True).band is Band.AUTO_MERGE
    hi = replace(BASE, source_type="browser", email_exact=True, name_jw=1.0, context_overlap=True)
    assert POLICY.decide(hi, POLICY.score(hi)).reason_code in ("SCORE_AND_CONTEXT",)


def test_contacts_link_authoritatively_and_ask_nothing() -> None:
    assert band(source_type="contacts", email_exact=True)[0] is Band.AUTO_MERGE
    assert band(source_type="contacts", name_jw=1.0, context_overlap=True)[:2] == (
        Band.KEEP_SEPARATE,
        "NO_REVIEW_BAND",
    )


# --- the policy file's checks -------------------------------------------------------------


def _edited(tmp_path: Path, change: str, to: str) -> str:
    raw = DEFAULT_PATH.read_text(encoding="utf-8")
    assert change in raw
    return raw.replace(change, to, 1)


def test_a_name_based_auto_merge_for_header_sources_is_refused(tmp_path: Path) -> None:
    raw = _edited(
        tmp_path, '"auto_merge": ["exact_email"],', '"auto_merge": ["score_and_context"],'
    )
    with pytest.raises(PolicyError, match="REQ-4.8-03"):
        parse_policy(raw)


def test_weights_that_reward_a_role_account_are_refused(tmp_path: Path) -> None:
    raw = _edited(tmp_path, '"role_account": -3.0', '"role_account": 3.0')
    with pytest.raises(PolicyError):
        parse_policy(raw)


def test_a_broken_band_is_refused(tmp_path: Path) -> None:
    raw = _edited(tmp_path, '"ask_min": 0.60,', '"ask_min": 0.95,')
    with pytest.raises(PolicyError, match="band"):
        parse_policy(raw)
