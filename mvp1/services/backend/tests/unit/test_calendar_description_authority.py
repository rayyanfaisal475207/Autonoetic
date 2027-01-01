"""REQ-4.4-07 (recorded refinement, mvp2/README.md "authority map"): a calendar event's times are
the system of record, and a statement taken from its description gets its authority from the
authority map (``config/authority/map-v1.yaml``), never a fixed value. These tests pin that
the map decides, so a map change is the only way the description's authority moves."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.extraction import Predicate

from autonoetic.api.routes_connections import _new_source
from autonoetic.extraction.draft import DocumentKind
from autonoetic.extraction.service import _authority, _Context
from autonoetic.policy.context import AuthContext
from autonoetic.world_state.authority import authority_map
from autonoetic.world_state.hierarchy import AUTHORITY_RANK

NOW = datetime(2027, 1, 1, tzinfo=UTC)


def _calendar_context() -> _Context:
    """The extraction context of a description version of a synced calendar event: the
    source's defaults are those every Calendar source is created with."""
    user = uuid4()
    account = SimpleNamespace(id=uuid4())
    source = _new_source(
        account, AuthContext(user, user, DataClass.SYNTHETIC), "primary", "Work", NOW
    )  # type: ignore[arg-type]
    return _Context(
        user_id=user,
        item_id=uuid4(),
        version_id=uuid4(),
        version_no=1,
        anchor=NOW,
        timezone="UTC",
        origin_fingerprint="google_calendar:primary:e1",
        sensitivity="personal",
        data_class="synthetic",
        default_authority=source.default_authority,
        default_reliability=source.default_reliability,
    )


def test_the_event_times_are_the_maps_system_of_record() -> None:
    amap = authority_map()
    assert amap.sources["google_calendar"].authority == "system_of_record"
    assert amap.calendar["organizer"].authority == "system_of_record"
    assert "event_time" in amap.class_of(Predicate.EVENT_TIME).predicates  # type: ignore[union-attr]
    ctx = _calendar_context()
    assert ctx.default_authority == amap.sources["google_calendar"].authority


def test_a_description_statement_takes_the_maps_grant_for_how_it_speaks() -> None:
    amap = authority_map()
    ctx = _calendar_context()
    for kind in DocumentKind:
        grant = amap.document_kinds[kind.value]
        for predicate in (Predicate.EVENT_TIME, Predicate.EVENT_LOCATION, Predicate.HAS_DEADLINE):
            assert _authority(ctx, kind, predicate, False) == (grant.authority, grant.reliability)
    hearsay = amap.document_kinds["hearsay"]
    assert _authority(ctx, DocumentKind.OFFICIAL, Predicate.EVENT_TIME, True) == (
        hearsay.authority,
        hearsay.reliability,
    )


def test_an_unclassified_description_speaks_with_the_calendar_sources_default() -> None:
    ctx = _calendar_context()
    assert _authority(ctx, None, Predicate.EVENT_TIME, False) == (
        ctx.default_authority,
        ctx.default_reliability,
    )


def test_a_description_never_outranks_the_event_times_unless_it_is_the_users_own() -> None:
    """Only the user's own words (``personal``: the user wrote the description) rank above the
    system of record; every other way a description speaks ranks at or below the event times."""
    amap = authority_map()
    ctx = _calendar_context()
    times = AUTHORITY_RANK[amap.sources["google_calendar"].authority]
    for kind in DocumentKind:
        authority, _ = _authority(ctx, kind, Predicate.EVENT_TIME, False)
        if kind is DocumentKind.PERSONAL:
            assert AUTHORITY_RANK[authority] < times
        else:
            assert AUTHORITY_RANK[authority] >= times, kind
    assert AUTHORITY_RANK[_authority(ctx, None, Predicate.EVENT_TIME, False)[0]] == times


def test_a_preference_in_a_description_is_capped_by_the_user_only_rule() -> None:
    amap = authority_map()
    preference = amap.class_of(Predicate.PREFERS_FORMAT)
    assert preference is not None and preference.user_only
    otherwise = preference.otherwise
    assert otherwise is not None
    ctx = _calendar_context()
    assert _authority(ctx, DocumentKind.OFFICIAL, Predicate.PREFERS_FORMAT, False) == (
        otherwise.authority,
        otherwise.reliability,
    )
