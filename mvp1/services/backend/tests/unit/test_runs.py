"""Run records (MC3): configuration versions and the IDs-only decision trace rule."""

import pytest

from autonoetic.runs.config import config_version
from autonoetic.runs.record import Steps, TraceTextError, check_trace


def test_the_same_configuration_gives_the_same_version() -> None:
    a, content = config_version("cross_source_qa", {"prompts": {"p": "1"}, "limits": {"k": 10}})
    b, _ = config_version("cross_source_qa", {"limits": {"k": 10}, "prompts": {"p": "1"}})
    assert a == b and a.startswith("cross_source_qa-") and content["workflow"] == "cross_source_qa"
    c, _ = config_version("cross_source_qa", {"prompts": {"p": "2"}, "limits": {"k": 10}})
    assert c != a


def test_a_trace_of_ids_codes_numbers_and_times_passes() -> None:
    check_trace(
        {
            "condition": "C",
            "retrieved": [
                {"label": "E1", "kind": "chunk", "id": "0193a1b2-0000-7000-8000-000000000001"},
            ],
            "plan": {"include_history": False, "time_point": "2026-03-01T09:00:00+05:00"},
            "score": 0.42,
            "reason_code": None,
        }
    )


@pytest.mark.parametrize(
    "trace",
    [
        {"answer": "The midterm is on Saturday"},
        {"terms": ["midterm", "the exam is in Hall B"]},
        {"The midterm": 1},
        {"canary": "x" * 65},
        {"object": object()},
    ],
)
def test_text_in_a_trace_is_refused(trace: dict[str, object]) -> None:
    with pytest.raises(TraceTextError):
        check_trace(trace)


def test_steps_are_timed_in_order() -> None:
    steps = Steps()
    with steps.step("retrieve"):
        pass
    steps.add("generate", 12.3456)
    assert steps.names == ["retrieve", "generate"]
    assert steps.items[1] == {"name": "generate", "ms": 12.346}
