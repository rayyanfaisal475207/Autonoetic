"""MVP2 1: identity normalization, mention intake values and pair features (no database)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from autonoetic.identity.features import Context, Profile, pair_features
from autonoetic.identity.mentions import Mention, Origin, SourceType, make_mention
from autonoetic.identity.normalize import (
    alias_hash,
    email_domain,
    is_role_account,
    is_self_word,
    jaro,
    jaro_winkler,
    name_block_key,
    normalize_email,
    strip_diacritics,
    token_overlap,
)

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
EMPTY = Context(frozenset(), frozenset())


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        # Winkler (1990) / the usual reference values.
        ("martha", "marhta", 0.9611),
        ("dwayne", "duane", 0.84),
        ("dixon", "dicksonx", 0.8133),
        ("ali khan", "ali khan", 1.0),
        ("", "", 0.0),
        ("abc", "", 0.0),
        ("abc", "xyz", 0.0),
    ],
)
def test_jaro_winkler_matches_reference_values(a: str, b: str, expected: float) -> None:
    assert jaro_winkler(a, b) == pytest.approx(expected, abs=1e-4)
    assert jaro_winkler(b, a) == pytest.approx(expected, abs=1e-4)  # symmetric


def test_jaro_is_below_jaro_winkler_for_a_shared_prefix() -> None:
    assert jaro("martha", "marhta") == pytest.approx(0.9444, abs=1e-4)
    assert jaro_winkler("martha", "marhta") > jaro("martha", "marhta")


def test_name_keys_fold_titles_case_diacritics_and_word_order() -> None:
    assert name_block_key("Dr. Ali Khan") == "ali khan"
    assert name_block_key("Khan, Ali") == "ali khan"
    assert name_block_key("ÁLI  Khän") == "ali khan"
    assert strip_diacritics("Zoë Saldaña") == "Zoe Saldana"
    assert name_block_key("   ") == ""


def test_addresses_are_normalized_and_role_accounts_flagged() -> None:
    assert normalize_email("  <Ali.Khan@Example.EDU> ") == "ali.khan@example.edu"
    assert normalize_email("not an address") is None
    assert normalize_email("ali@localhost") is None
    assert normalize_email(None) is None
    assert email_domain("ali@example.edu") == "example.edu"
    assert is_role_account("info@example.edu") and is_role_account("noreply+x@example.edu")
    assert not is_role_account("ali.khan@example.edu") and not is_role_account(None)


def test_alias_hash_is_the_sha256_the_backfill_writes() -> None:
    import hashlib

    assert alias_hash("name", "ali khan") == hashlib.sha256(b"name:ali khan").hexdigest()


def test_i_and_me_in_the_users_note_are_the_user() -> None:
    assert is_self_word("I") and is_self_word("me") and is_self_word("Myself")
    assert not is_self_word("Ian")
    note = make_mention(
        source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION, name="I", email=None,
        observed_at=NOW, evidence_id=uuid4(),
    )  # fmt: skip
    assert note.is_self
    header = make_mention(
        source_type=SourceType.GMAIL, origin=Origin.OBSERVATION, name="Me", email=None,
        observed_at=NOW,
    )  # fmt: skip
    assert not header.is_self  # only what the user wrote: a header's display name is not "I"


def _mention(**kw: object) -> Mention:
    values: dict[str, object] = {
        "source_type": SourceType.GMAIL,
        "origin": Origin.OBSERVATION,
        "name": "Ali Khan",
        "email": None,
        "observed_at": NOW,
    }
    values.update(kw)
    return make_mention(**values)  # type: ignore[arg-type]


def _profile(
    names: set[str], emails: frozenset[str] = frozenset(), verified: frozenset[str] = frozenset()
) -> Profile:
    return Profile(
        entity_id=uuid4(),
        member_ids=frozenset(),
        names=frozenset(names),
        emails=frozenset(emails),
        verified_emails=frozenset(verified),
        item_ids=frozenset(),
    )


def test_pair_features() -> None:
    profile = _profile({"ali khan"}, {"ali.khan@example.edu"})
    f = pair_features(_mention(email="ali.khan@example.edu"), EMPTY, profile, EMPTY)
    assert f.email_exact and f.email_domain_match and f.name_jw == 1.0 and f.token_overlap == 1.0
    assert not f.context_overlap and not f.role_account and not f.conflicting_attribute
    assert f.source_type == "gmail"

    other = pair_features(_mention(email="ali.k@other.example.com"), EMPTY, profile, EMPTY)
    assert not other.email_exact and not other.email_domain_match
    assert not other.conflicting_attribute  # the entity's address is observed, not verified

    verified = _profile({"ali khan"}, {"ali.khan@example.edu"}, {"ali.khan@example.edu"})
    assert pair_features(
        _mention(email="ali.k@x.example.com"), EMPTY, verified, EMPTY
    ).conflicting_attribute
    assert not pair_features(_mention(), EMPTY, verified, EMPTY).conflicting_attribute

    first = pair_features(_mention(name="Ali"), EMPTY, profile, EMPTY)
    assert first.token_overlap == 0.5 and first.name_jw < 0.92


def test_context_overlap_by_shared_keys_or_other_participants() -> None:
    profile = _profile({"ali khan"})
    thread = Context(frozenset({"thread:t1"}), frozenset())
    assert pair_features(_mention(), thread, profile, thread).context_overlap
    a = Context(frozenset({"item:1"}), frozenset({"email:sara@example.edu"}))
    b = Context(frozenset({"item:2"}), frozenset({"email:sara@example.edu", "name:omar"}))
    assert pair_features(_mention(), a, profile, b).context_overlap
    c = Context(frozenset({"item:3"}), frozenset({"name:omar farooq"}))
    assert not pair_features(_mention(), a, profile, c).context_overlap


def test_role_accounts_are_flagged_on_either_side() -> None:
    office = _profile({"office se"}, {"office@example.edu", "info@example.edu"})
    assert office.is_role_mailbox
    f = pair_features(_mention(name="SE Office"), EMPTY, office, EMPTY)
    assert f.role_account
    g = pair_features(_mention(email="info@example.edu"), EMPTY, _profile({"ali khan"}), EMPTY)
    assert g.role_account


def test_token_overlap() -> None:
    assert token_overlap({"ali", "khan"}, {"ali"}) == 0.5
    assert token_overlap(set(), {"ali"}) == 0.0


def test_same_full_name_is_a_full_name_of_the_entity_titles_aside() -> None:
    from dataclasses import replace
    from datetime import UTC, datetime
    from uuid import uuid4

    from autonoetic.identity.features import Context, Profile, is_full_name, pair_features
    from autonoetic.identity.mentions import Origin, SourceType, make_mention

    profile = Profile(
        entity_id=uuid4(),
        member_ids=frozenset(),
        names=frozenset({"hussain zara", "f. noor"}),
        emails=frozenset({"zara.hussain@student.example.edu"}),
        verified_emails=frozenset(),
        item_ids=frozenset(),
    )
    none = Context(frozenset(), frozenset())

    def same(name: str, email: str | None = None, p: Profile = profile) -> bool:
        mention = make_mention(
            source_type=SourceType.EXTRACTION if email is None else SourceType.GMAIL,
            origin=Origin.EXTRACTION if email is None else Origin.OBSERVATION,
            name=name,
            email=email,
            observed_at=datetime(2026, 3, 1, tzinfo=UTC),
        )
        return pair_features(mention, none, p, none).same_full_name

    assert same("Zara Hussain")
    assert same("Hussain, Zara")  # the key is token-sorted
    assert same("Dr. Zara Hussain")  # titles are dropped
    assert same("Zara Hussain", "zara.home@mail.example.com")  # a header's new address
    assert not same("Zara")  # one word: a short name, not a full name
    assert not same("F. Noor")  # an initial
    assert not same("Zara Hussaini")  # not one of the entity's names
    assert not same("Zara Hussain", "zara.hussain@student.example.edu")  # the same address
    assert not same("Zara Hussain", p=replace(profile, names=frozenset({"zara"})))
    assert is_full_name("javed sana") and not is_full_name("f. noor")
    assert not is_full_name("se") and not is_full_name("")
