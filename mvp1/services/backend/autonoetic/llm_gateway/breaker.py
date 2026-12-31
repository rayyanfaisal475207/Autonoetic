"""Circuit breakers, one per route target (REQ-4.22-04, REQ-4.22-05).

A target is a route's champion or its fallback (``route``, ``adapter:model``). Its circuit is:

* **closed**: calls go through; ``failures`` provider failures in a row open it;
* **open**: calls skip the target (the chain moves to its next step) for ``open_s`` seconds;
* **half-open**: after that, one trial call goes through; a success closes the circuit and a
  failure opens it again.

Only provider failures count (the model could not be reached or answered with an error). An
output that fails its schema, a policy refusal and the spend cap do not: the model is up.
Time is the machine's monotonic clock, not the simulated clock: availability is real time.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class BreakerRule:
    failures: int  # consecutive provider failures that open a target's circuit
    open_s: float  # how long it stays open before one trial call (half-open)


DEFAULT_RULE = BreakerRule(failures=3, open_s=30.0)


class BreakerState(StrEnum):
    CLOSED = "closed"
    HALF_OPEN = "half_open"
    OPEN = "open"


_GAUGE = {BreakerState.CLOSED: 0, BreakerState.HALF_OPEN: 1, BreakerState.OPEN: 2}


@dataclass(frozen=True, slots=True)
class BreakerSnapshot:
    route: str
    target: str
    state: BreakerState
    failures: int


class _Circuit:
    __slots__ = ("failures", "opened_at", "state", "trial")

    def __init__(self) -> None:
        self.state = BreakerState.CLOSED
        self.failures = 0
        self.opened_at = 0.0
        self.trial = False  # a half-open trial call is in flight


class Breakers:
    """Every route target's circuit for one gateway. Thread-safe."""

    def __init__(
        self,
        rule: BreakerRule = DEFAULT_RULE,
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rule = rule
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._circuits: dict[tuple[str, str], _Circuit] = {}

    def _circuit(self, key: tuple[str, str]) -> _Circuit:
        circuit = self._circuits.get(key)
        if circuit is None:
            circuit = self._circuits[key] = _Circuit()
        return circuit

    def allow(self, route: str, target: str) -> bool:
        """Whether a call may go to the target now. An open circuit whose time is up lets
        exactly one trial through (half-open)."""
        with self._lock:
            circuit = self._circuit((route, target))
            if circuit.state is BreakerState.CLOSED:
                return True
            if circuit.state is BreakerState.OPEN:
                if self._monotonic() - circuit.opened_at < self.rule.open_s:
                    return False
                self._set(route, target, circuit, BreakerState.HALF_OPEN)
            if circuit.trial:
                return False  # half-open: one trial at a time
            circuit.trial = True
            return True

    def success(self, route: str, target: str) -> None:
        with self._lock:
            circuit = self._circuit((route, target))
            circuit.failures = 0
            circuit.trial = False
            if circuit.state is not BreakerState.CLOSED:
                self._set(route, target, circuit, BreakerState.CLOSED)

    def failure(self, route: str, target: str) -> None:
        with self._lock:
            circuit = self._circuit((route, target))
            circuit.failures += 1
            circuit.trial = False
            if circuit.state is BreakerState.HALF_OPEN or circuit.failures >= self.rule.failures:
                circuit.opened_at = self._monotonic()
                self._set(route, target, circuit, BreakerState.OPEN)

    def release(self, route: str, target: str) -> None:
        """A trial call ended in neither success nor provider failure (for example the
        output failed its schema): let the next call try again."""
        with self._lock:
            self._circuit((route, target)).trial = False

    def state(self, route: str, target: str) -> BreakerState:
        with self._lock:
            circuit = self._circuits.get((route, target))
            return circuit.state if circuit is not None else BreakerState.CLOSED

    def snapshot(self) -> list[BreakerSnapshot]:
        with self._lock:
            return [
                BreakerSnapshot(route, target, c.state, c.failures)
                for (route, target), c in sorted(self._circuits.items())
            ]

    @staticmethod
    def _set(route: str, target: str, circuit: _Circuit, state: BreakerState) -> None:
        circuit.state = state
        from autonoetic.metrics import MODEL_BREAKER_STATE

        MODEL_BREAKER_STATE.labels(route, target).set(_GAUGE[state])


_SHARED: dict[BreakerRule, Breakers] = {}
_SHARED_LOCK = threading.Lock()


def shared_breakers(rule: BreakerRule = DEFAULT_RULE) -> Breakers:
    """The process's breakers for ``rule``: every gateway ``build_gateway`` makes in one process
    (the answers, briefs and planning gateways) shares them, so a model that is down is down
    for all of them and ``/health`` reports one state (REQ-4.22-05)."""
    with _SHARED_LOCK:
        if rule not in _SHARED:
            _SHARED[rule] = Breakers(rule)
        return _SHARED[rule]


@dataclass(frozen=True, slots=True)
class ModelHealth:
    """The ``model`` component of ``/health`` (REQ-4.22-05): ``degraded`` while any route
    target's circuit is not closed; the targets as codes, no user data."""

    status: str
    targets: list[BreakerSnapshot]

    def detail(self) -> dict[str, object]:
        return {
            "circuits": len(self.targets),
            "not_closed": [
                {"route": t.route, "target": t.target, "state": t.state.value}
                for t in self.targets
                if t.state is not BreakerState.CLOSED
            ],
        }


def model_health() -> ModelHealth:
    with _SHARED_LOCK:
        breakers = list(_SHARED.values())
    targets = [s for b in breakers for s in b.snapshot()]
    degraded = any(t.state is not BreakerState.CLOSED for t in targets)
    return ModelHealth("degraded" if degraded else "ok", targets)


def reset_shared_breakers() -> None:
    """Forget the process's breakers (tests only)."""
    with _SHARED_LOCK:
        _SHARED.clear()
