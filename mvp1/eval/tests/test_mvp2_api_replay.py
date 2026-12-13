"""R10 on DEV-01: Gmail and Drive replayed through the API (connect, select labels, pick files,
the timeline, Stop and Exclude) with the mock providers, and the permission questions asked
through the chat API with the scripted model."""

from pathlib import Path
from typing import Any

import pytest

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
