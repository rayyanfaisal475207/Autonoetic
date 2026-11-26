"""The mock's mutable runtime: state (replaced on reset) and the clock."""

from dataclasses import dataclass

from fastapi import Request

from mock_ext_backend.clock import MockClock
from mock_ext_backend.seed import new_state
from mock_ext_backend.state import MockState


@dataclass
class Mock:
    clock: MockClock
    state: MockState

    @classmethod
    def create(cls, clock: MockClock) -> "Mock":
        return cls(clock=clock, state=new_state(clock.now()))

    def reset(self) -> None:
        self.state = new_state(self.clock.now())


def get_mock(request: Request) -> Mock:
    mock: Mock = request.app.state.mock
    return mock
