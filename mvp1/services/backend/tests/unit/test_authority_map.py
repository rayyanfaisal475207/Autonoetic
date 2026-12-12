"""MVP2 2: the authority map (config/authority/map-v1.yaml) and the hierarchy's pure rules."""

import json
from dataclasses import dataclass
from uuid import uuid4

import pytest
import yaml
from autonoetic_contracts.extraction import Predicate

from autonoetic.extraction.service import AUTHORITY_BY_KIND, HEARSAY, extraction_config
from autonoetic.world_state.authority import (
    DEFAULT_PATH,
    AuthorityMapError,
    Grant,
    authority_map,
    parse_map,
    resolve_authority,
)
from autonoetic.world_state.hierarchy import AUTHORITY_RANK, corroboration_leader


def test_the_map_is_yaml_and_reads_the_same_without_a_yaml_library() -> None:
    raw = DEFAULT_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    amap = parse_map(raw)
    assert amap.version == data["map_version"] == "authority-map-v1"
    assert amap.ranks == data["ranks"]
    assert {k: (g.authority, g.reliability) for k, g in amap.document_kinds.items()} == {
        k: (v["authority"], v["reliability"]) for k, v in data["document_kinds"].items()
    }


def test_the_map_keeps_mvp1_values_and_ranks() -> None:
    """v1 changes no recorded MVP 1 number: the document kinds, hearsay and the ranks are the
    values MVP 1 used, and extraction's configuration version is the one it recorded."""
    amap = authority_map()
    assert amap.ranks == AUTHORITY_RANK
    for kind, (authority, reliability) in AUTHORITY_BY_KIND.items():
        assert amap.document_kinds[kind.value] == Grant(authority, reliability)
    assert amap.document_kinds["hearsay"] == Grant(*HEARSAY)
    version, config = extraction_config("stub/stub")
    assert "authority_map" not in config["thresholds"]


def test_resolution_order() -> None:
    amap = authority_map()
    default = Grant("direct_participant", 0.8)

    def decide(**kw: object) -> tuple[str, float, str]:
        d = resolve_authority(amap, default=default, **kw)  # type: ignore[arg-type]
        return d.authority, d.reliability, d.rule

    # Hearsay first, whatever the document.
    assert decide(predicate="event_time", document_kind="official", hearsay=True)[0] == (
        "informal_third_party"
    )
    # The authoritative tag speaks as an issuer, over how the document speaks.
    assert decide(predicate="topic_of", document_kind="participant", authority_tag="authoritative")[
        :2
    ] == ("authoritative_issuer", 0.95)
    assert decide(predicate="topic_of", document_kind="participant", authority_tag="normal")[2] == (
        "document_kind:participant"
    )
    # The calendar organizer's copy is the system of record; an attendee's a participant's.
    assert decide(predicate="event_time", calendar_role="organizer")[0] == "system_of_record"
    assert decide(predicate="event_time", calendar_role="attendee")[0] == "direct_participant"
    # Provider default, then the source's own default.
    assert decide(predicate="event_time", source_type="gmail")[2] == "source:gmail"
    assert decide(predicate="event_time")[2] == "source_default"
    # Only the user is an authority for a personal preference.
    assert decide(predicate=Predicate.PREFERS_FORMAT, document_kind="official")[:2] == (
        "informal_third_party",
        0.5,
    )
    assert decide(predicate=Predicate.PREFERS_FORMAT, document_kind="personal")[0] == (
        "user_explicit"
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["ranks"].pop("unknown"), "every source authority"),
        (lambda d: d["ranks"].update(user_correction=9), "outrank"),
        (lambda d: d["document_kinds"]["official"].update(authority="oracle"), "unknown authority"),
        (lambda d: d["document_kinds"]["official"].update(reliability=2), r"\[0, 1\]"),
        (
            lambda d: d["predicate_classes"]["course_deadline"]["predicates"].append("vibes"),
            "unknown predicates",
        ),
        (
            lambda d: d["predicate_classes"]["meeting_time"]["predicates"].append("due_date"),
            "two classes",
        ),
        (lambda d: d["predicate_classes"]["personal_preference"].pop("otherwise"), "otherwise"),
    ],
)
def test_a_broken_map_is_refused(change: object, message: str) -> None:
    data = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
    change(data)  # type: ignore[operator]
    with pytest.raises(AuthorityMapError, match=message):
        parse_map(json.dumps(data))


@dataclass
class _V:
    value_hash: str
    independent_support_count: int
    id: object = None

    def __post_init__(self) -> None:
        self.id = uuid4()


def test_corroboration_needs_two_independent_origins_and_more_than_every_rival() -> None:
    assert corroboration_leader([_V("a", 1), _V("b", 1)]) is None  # one origin each
    assert corroboration_leader([_V("a", 2), _V("b", 2)]) is None  # a tie decides nothing
    leader = corroboration_leader([_V("a", 2), _V("b", 1)])
    assert leader is not None and leader.value_hash == "a"
    assert corroboration_leader([_V("a", 3), _V("b", 2), _V("c", 3)]) is None
    assert corroboration_leader([_V("a", 3)]) is None  # nothing to decide between
