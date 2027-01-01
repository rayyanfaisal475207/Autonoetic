"""The feedback pipeline's rules, model-free (REQ-4.17-02, -04, -07; R2)."""

import typing
from uuid import uuid4

import pytest
from autonoetic_contracts.events import EventType, FeedbackAcceptedPayload
from autonoetic_contracts.feedback import (
    FEEDBACK_HANDLER_ATTEMPTS,
    FEEDBACK_HANDLER_RETRIES,
    FEEDBACK_STATUS_MOVES,
    FeedbackHandlerStatus,
    FeedbackRejectReason,
    FeedbackType,
)

from autonoetic.api.routes_feedback import FeedbackIn, FeedbackOut
from autonoetic.feedback.handlers import (
    ALLOWED,
    REFUSALS,
    FeedbackRefusedError,
    check_request,
    family,
    next_status,
)
from autonoetic.workers.dispatch import CONSUMERS

P, A, R, D = (
    FeedbackHandlerStatus.PENDING,
    FeedbackHandlerStatus.APPLIED,
    FeedbackHandlerStatus.REJECTED,
    FeedbackHandlerStatus.DEAD,
)


def test_five_retries_after_the_first_attempt() -> None:
    assert FEEDBACK_HANDLER_RETRIES == 5 and FEEDBACK_HANDLER_ATTEMPTS == 6


@pytest.mark.parametrize(
    ("current", "outcome", "attempts", "expected"),
    [
        (P, "applied", 1, A),  # pending -> applied
        (P, "applied", 6, A),  # the last attempt can still apply it
        (P, "refused", 1, R),  # pending -> rejected: the target refused it, never retried
        (P, "refused", 4, R),
        (P, "failed", 1, P),  # pending -> pending: retried
        (P, "failed", 5, P),  # the fifth failure leaves the fifth retry to come
        (P, "failed", 6, D),  # pending -> dead after the first attempt and 5 retries
        (D, "retry", 0, P),  # dead -> pending: the user retries, a new round
    ],
)
def test_every_status_move(
    current: FeedbackHandlerStatus, outcome: str, attempts: int, expected: FeedbackHandlerStatus
) -> None:
    moved = next_status(current, outcome, attempts)
    assert moved is expected
    if moved is not current:
        assert moved in FEEDBACK_STATUS_MOVES[current]


@pytest.mark.parametrize("final", [A, R])
@pytest.mark.parametrize("outcome", ["applied", "refused", "failed", "retry"])
def test_applied_and_rejected_are_final(final: FeedbackHandlerStatus, outcome: str) -> None:
    assert FEEDBACK_STATUS_MOVES[final] == frozenset()
    with pytest.raises(ValueError):
        next_status(final, outcome, 1)


def test_a_dead_event_moves_only_by_the_users_retry() -> None:
    for outcome in ("applied", "refused", "failed"):
        with pytest.raises(ValueError):
            next_status(D, outcome, 1)
    assert FEEDBACK_STATUS_MOVES[D] == {P}
    assert FEEDBACK_STATUS_MOVES[P] == {A, R, D}


def test_the_api_offers_every_type_of_req_4_17_02() -> None:
    offered = set(typing.get_args(FeedbackIn.model_fields["feedback_type"].annotation))
    assert offered == {t.value for t in FeedbackType} - {"undo"}
    assert {"save", "ignore", "acted", "completed", "not_completed"} <= offered
    statuses = set(typing.get_args(FeedbackOut.model_fields["handler_status"].annotation))
    assert statuses == {s.value for s in FeedbackHandlerStatus}
    assert set().union(*ALLOWED.values()) == offered


def test_the_new_types_have_their_targets() -> None:
    assert "save" in ALLOWED["fact"] and "save" not in ALLOWED["suggestion"]
    for kind in ("ignore", "acted", "completed", "not_completed"):
        assert kind in ALLOWED["suggestion"]
        assert all(kind not in ALLOWED[t] for t in ("fact", "message", "citation"))


def test_each_type_supersedes_only_its_family() -> None:
    assert family("save") == family("confirm") == {"correct", "confirm", "save", "delete"}
    assert family("acted") == {"ignore", "acted", "completed", "not_completed"}
    assert "accept" in family("snooze") and "acted" not in family("accept")
    assert family("relevant") == {"relevant", "not_relevant"}
    assert family("convincing") == {"convincing", "partial", "not_convincing"}


@pytest.mark.parametrize(
    ("target", "kind", "ref", "value", "reason", "status"),
    [
        ("message", "delete", None, None, FeedbackRejectReason.TYPE_NOT_ALLOWED, 422),
        ("fact", "acted", None, None, FeedbackRejectReason.TYPE_NOT_ALLOWED, 422),
        ("citation", "relevant", None, None, FeedbackRejectReason.CITATION_REF_MISMATCH, 422),
        ("message", "relevant", uuid4(), None, FeedbackRejectReason.CITATION_REF_MISMATCH, 422),
        ("fact", "correct", None, None, FeedbackRejectReason.VALUE_REQUIRED, 422),
    ],
)
def test_invalid_feedback_is_refused_with_a_reason(
    target: str,
    kind: str,
    ref: object,
    value: str | None,
    reason: FeedbackRejectReason,
    status: int,
) -> None:
    with pytest.raises(FeedbackRefusedError) as refused:
        check_request(target, kind, ref, value)  # type: ignore[arg-type]
    assert refused.value.reason is reason and refused.value.status == status
    assert refused.value.problem()["status"] == status


def test_valid_feedback_passes_the_request_checks() -> None:
    check_request("fact", "save", None, None)
    check_request("fact", "correct", None, "Friday")
    check_request("citation", "not_relevant", uuid4(), None)
    check_request("suggestion", "not_completed", None, None)


def test_every_reason_has_its_problem() -> None:
    assert set(REFUSALS) == set(FeedbackRejectReason)
    assert REFUSALS[FeedbackRejectReason.TARGET_NOT_FOUND][0] == 404


def test_the_accepted_event_is_typed_and_has_a_consumer() -> None:
    payload = FeedbackAcceptedPayload(
        feedback_id=uuid4(),
        target_type="fact",
        target_id=uuid4(),
        feedback_type="save",
        handler_status="pending",
        round=1,
    )
    assert payload.to_payload()["feedback_type"] == "save"
    assert [name for name, _ in CONSUMERS[EventType.FEEDBACK_ACCEPTED]] == ["feedback_handler"]
