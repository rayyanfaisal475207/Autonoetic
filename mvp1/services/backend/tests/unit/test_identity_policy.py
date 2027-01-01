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
    assert data["policy_version"] == POLICY.version == "identity-policy-v1.2"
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


def test_a_known_full_name_from_a_new_address_is_asked_about_without_context() -> None:
    """A personal address first seen in a header: the same full name, an address the entity
    lacks, no shared context. It is a question for the user, never a merge."""
    for source in ("gmail", "calendar", "eml", "drive"):
        b, reason, _ = band(
            source_type=source, name_jw=1.0, token_overlap=1.0, same_name_new_address=True
        )
        assert (b, reason) == (Band.ASK_USER, "REVIEW_GMAIL_CALENDAR"), source
    # Not for an extracted name, and not past a verified address that differs.
    assert band(source_type="extraction", name_jw=1.0, same_name_new_address=True)[0] is not (
        Band.ASK_USER
    )
    assert band(name_jw=1.0, same_name_new_address=True, conflicting_attribute=True)[:2] == (
        Band.KEEP_SEPARATE,
        "CONFLICTING_ATTRIBUTE",
    )


def test_same_name_new_address_needs_a_full_name_and_an_address_on_both_sides() -> None:
    from datetime import UTC, datetime
    from uuid import uuid4

    from autonoetic.identity.features import Context, Profile, pair_features
    from autonoetic.identity.mentions import Origin, make_mention

    profile = Profile(
        entity_id=uuid4(),
        member_ids=frozenset(),
        names=frozenset({"hussain zara", "zara"}),  # name keys: folded, tokens sorted
        emails=frozenset({"zara.hussain@student.example.edu"}),
        verified_emails=frozenset(),
        item_ids=frozenset(),
    )
    none = Context(frozenset(), frozenset())

    def new_address(name: str, email: str | None, emails: frozenset[str]) -> bool:
        mention = make_mention(
            source_type=SourceType.GMAIL,
            origin=Origin.OBSERVATION,
            name=name,
            email=email,
            observed_at=datetime(2026, 3, 1, tzinfo=UTC),
        )
        return pair_features(
            mention, none, replace(profile, emails=emails), none
        ).same_name_new_address

    home = "zara.hussain.home@mail.example.com"
    assert new_address("Zara Hussain", home, profile.emails)
    assert not new_address("Zara", home, profile.emails)  # a first name alone
    assert not new_address("Zara Hussain", None, profile.emails)  # no address
    assert not new_address("Zara Hussain", home, frozenset())  # the entity has none
    assert not new_address("Zara Hussain", "zara.hussain@student.example.edu", profile.emails)


def test_a_short_name_with_context_is_asked_about_and_never_merged() -> None:
    """M3-22b: a first name or initials beside a known full name. Below the review band on the
    score, it is a question when the two share context, for every source with a review band;
    never a merge, and nothing without context."""
    for source in ("gmail", "calendar", "extraction", "browser", "github"):
        got = band(source_type=source, short_name=True, context_overlap=True)
        assert got[0] is Band.ASK_USER, source
        if source in ("gmail", "calendar", "extraction"):  # the others ask from 0.5 anyway
            assert got[1] == "REVIEW_SHORT_NAME", source
        assert band(source_type=source, short_name=True)[0] is Band.KEEP_SEPARATE, source
    assert band(source_type="contacts", short_name=True, context_overlap=True)[0] is not (
        Band.ASK_USER
    )
    assert band(short_name=True, context_overlap=True, conflicting_attribute=True)[:2] == (
        Band.KEEP_SEPARATE,
        "CONFLICTING_ATTRIBUTE",
    )
    # The most a short name can add up to in a browser row is still a question.
    assert (
        band(source_type="browser", short_name=True, context_overlap=True, name_jw=0.5)[0]
        is Band.ASK_USER
    )


def test_short_form_is_fewer_words_each_a_word_or_an_initial() -> None:
    from autonoetic.identity.features import short_form
    from autonoetic.identity.normalize import name_block_key as key

    full = key("Usman Tariq")
    assert short_form(key("Usman"), full) and short_form(key("Tariq"), full)
    assert short_form(key("U. Tariq"), full) and short_form(key("Usman T"), full)
    assert short_form(key("Ayesha"), key("Dr. Ayesha Malik"))
    assert not short_form(key("Usman Tariq"), full)  # not shorter
    assert not short_form(key("U. T."), full)  # initials only
    assert not short_form(key("Usma"), full)  # not a word of it
    assert not short_form(key("Mimi"), key("Maryam Sheikh"))  # no nickname table
    assert not short_form(key("Ali"), key("Alina Khan"))  # a whole word, not a prefix
    assert not short_form("", full)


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


def test_the_same_full_name_is_asked_about_without_context_and_never_merged() -> None:
    """M3-26: a full name that is one of a known person's names, on any source with a review
    band, is a question even with no shared context; never a merge, whatever else is true."""
    for source in ("gmail", "calendar", "eml", "drive", "extraction", "github"):
        got = band(source_type=source, name_jw=1.0, token_overlap=1.0, same_full_name=True)
        assert got[:2] == (Band.ASK_USER, "REVIEW_SAME_FULL_NAME"), source
        with_context = band(
            source_type=source, name_jw=1.0, same_full_name=True, context_overlap=True
        )
        assert with_context[0] is Band.ASK_USER, source  # asked as before, by the score
    # A browser pair asks from the score already: the reason stays the row's.
    assert band(source_type="browser", name_jw=1.0, same_full_name=True)[:2] == (
        Band.ASK_USER,
        "REVIEW_BROWSER",
    )
    # Never a merge, never past the hard rules.
    for source in ("gmail", "calendar", "eml", "drive", "extraction", "browser", "github"):
        for context in (False, True):
            got = band(
                source_type=source, name_jw=1.0, same_full_name=True, context_overlap=context
            )
            assert got[0] is not Band.AUTO_MERGE, (source, context)
    assert band(source_type="contacts", name_jw=1.0, same_full_name=True)[0] is not (Band.ASK_USER)
    assert band(name_jw=1.0, same_full_name=True, conflicting_attribute=True)[:2] == (
        Band.KEEP_SEPARATE,
        "CONFLICTING_ATTRIBUTE",
    )
    assert band(name_jw=1.0, same_full_name=True, role_account=True)[:2] == (
        Band.KEEP_SEPARATE,
        "ROLE_ACCOUNT",
    )


def test_a_full_name_known_to_belong_to_two_people_is_not_asked_on_the_name_alone() -> None:
    f = replace(BASE, source_type="extraction", name_jw=1.0, same_full_name=True)
    d = POLICY.decide(f, POLICY.score(f), known_namesakes=True)
    assert (d.band, d.reason_code) == (Band.KEEP_SEPARATE, "NAME_ONLY_NO_CONTEXT")
    g = replace(f, source_type="gmail")
    assert POLICY.decide(g, POLICY.score(g), known_namesakes=True).band is Band.KEEP_SEPARATE
    # A header's new address for that name is still the M3-22b question (unchanged).
    h = replace(g, same_name_new_address=True)
    assert POLICY.decide(h, POLICY.score(h), known_namesakes=True).band is Band.ASK_USER
