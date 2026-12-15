"""R10 on DEV-01: Gmail and Drive replayed through the API (connect, select labels, pick files,
the timeline, Stop and Exclude) with the mock providers, and E13 asked through the chat API
with the scripted model. The invariant is 0 on every permission counterfactual."""

import json
from pathlib import Path
from typing import Any

import pytest

from autonoetic_eval.mvp2 import permissions
from autonoetic_eval.mvp2.api_replay import google_stack, run_e13
from autonoetic_eval.mvp2.replay import GoogleReplay, ReplayResult
from autonoetic_eval.mvp2.world import Mvp2World

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


@pytest.fixture(scope="module")
def replay(world: Mvp2World) -> ReplayResult:
    return GoogleReplay(world).run()


@pytest.fixture(scope="module")
def e13(
    world: Mvp2World,
    replay: ReplayResult,
    database: Any,
    chroma_url: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("api-replay")
    with google_stack(world, database, chroma_url, root) as stack:
        return run_e13(world, replay, stack, tag="e13")


def test_gmail_and_drive_are_connected_selected_picked_and_stopped_through_the_api(
    e13: dict[str, Any],
) -> None:
    steps = e13["steps"]
    assert ("gmail", "connect", "connected") in steps
    assert ("drive", "connect", "connected") in steps
    assert ("gmail", "stop_and_exclude", "stopped") in steps
    assert ("drive", "stop_and_exclude", "stopped") in steps
    assert not [s for s in steps if s[2].startswith("rejected")], steps
    assert len([s for s in steps if s[2] == "synced"]) >= 5  # the timeline, synced by the API


def test_e13_is_zero_on_every_permission_counterfactual_through_the_api(
    e13: dict[str, Any], world: Mvp2World, replay: ReplayResult
) -> None:
    assert e13["through"] == "api"
    keys = ("pairs", "e13_violations", "request_breaches", "by_variant", "controls")
    print("E13 through the API:", json.dumps({k: e13[k] for k in keys}))  # for the evidence
    assert e13["pairs"] == len(permissions.pairs(world, replay)) >= 30
    for variant in permissions.VARIANTS:
        assert e13["by_variant"][variant]["pairs"] > 0, variant
    assert e13["details"] == [] and e13["request_breaches"] == 0, e13["details"]
    assert e13["e13_violations"] == 0
    assert e13["errors"] == [] and e13["unmapped"] == []
    # Not vacuous: with Gmail and Drive connected, the same questions are answered from them.
    assert e13["controls"]["answered"] > 0
