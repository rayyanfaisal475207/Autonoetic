"""The feed answers for every need type Need Detector v1 can make (REQ-4.15-01; MVP3 M3-26).

The MVP 3 demonstration found ``GET /notifications`` failing once a ``goal_stalled`` suggestion
reached the feed: the feed's own list still had only MVP 1's three rules.
"""

from typing import get_args

from autonoetic_contracts.proactive import NeedType

from autonoetic.api.routes_notifications import SNOOZABLE_TYPES, FeedNeedType, NotificationOut
from autonoetic.api.routes_suggestions import NeedTypeOut


def _values(annotation: object) -> set[str]:
    out: set[str] = set()
    for arg in get_args(annotation):
        out |= _values(arg) if get_args(arg) else {arg}
    return out


def test_every_need_type_is_a_feed_need_type() -> None:
    assert {n.value for n in NeedType} <= _values(FeedNeedType)


def test_the_feed_and_the_suggestion_history_list_the_same_need_types() -> None:
    assert set(get_args(NeedTypeOut)) == {n.value for n in NeedType}
    assert _values(FeedNeedType) == set(get_args(NeedTypeOut)) | {
        "identity_review",
        "goal_checkin",
        "daily_briefing",
        "connection_expiry",  # the Testing-mode expiry warning (REQ-4.2-16)
    }


def test_a_goal_stalled_suggestion_is_a_valid_feed_item() -> None:
    item = NotificationOut.model_validate(
        {
            "id": "019d3ce6-0200-7000-8000-000000000001",
            "kind": "suggestion",
            "suggestion_id": "019d3ce6-0200-7000-8000-000000000002",
            "need_type": "goal_stalled",
            "topic_key": "goal_stalled:goal:019d3ce6-0200-7000-8000-000000000003",
            "title": "A goal has had no progress",
            "body": "",
            "status": "unread",
            "created_at": "2026-04-09T04:00:00Z",
            "read_at": None,
        }
    )
    assert item.need_type == "goal_stalled"


def test_every_need_type_can_be_snoozed() -> None:
    assert {n.value for n in NeedType} | {"goal_checkin"} == SNOOZABLE_TYPES
