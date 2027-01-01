"""Typed feedback: types, targets, handler statuses and rejection reasons (SRS 4.17, C27).

The API's ``POST /feedback`` takes one of :class:`FeedbackType` on one of
:class:`FeedbackTargetType` (REQ-4.17-02). Every event is stored, and its
:class:`FeedbackHandlerStatus` says what became of it (REQ-4.17-04, -07):

* ``pending``: stored and accepted; its typed handler hasn't applied it yet. The handler runs
  outside the event's transaction and is retried :data:`FEEDBACK_HANDLER_RETRIES` times
  (:data:`FEEDBACK_HANDLER_ATTEMPTS` attempts in all) before the event is dead-lettered.
* ``applied``: its handler applied it.
* ``rejected``: invalid feedback, stored with a :class:`FeedbackRejectReason`; nothing changed.
* ``dead``: every attempt failed; nothing changed. The user can retry it, which makes it
  ``pending`` again with a new round of attempts.

``applied`` and ``rejected`` are final (:data:`FEEDBACK_STATUS_MOVES`).
"""

from enum import StrEnum

FEEDBACK_HANDLER_RETRIES = 5
FEEDBACK_HANDLER_ATTEMPTS = 1 + FEEDBACK_HANDLER_RETRIES  # the first attempt and 5 retries


class FeedbackTargetType(StrEnum):
    FACT = "fact"
    MESSAGE = "message"  # an answer
    CITATION = "citation"  # a cited item of an answer (``citation_ref``)
    SUGGESTION = "suggestion"


class FeedbackType(StrEnum):
    """The feedback types of REQ-4.17-02, as the API names them."""

    # A fact: correct fact, confirm or save (save is confirm's synonym), delete.
    CORRECT = "correct"
    CONFIRM = "confirm"
    SAVE = "save"
    DELETE = "delete"
    # Relevance of an answer or of one of its cited items.
    RELEVANT = "relevant"
    NOT_RELEVANT = "not_relevant"
    # Convincing (yes, partial, no) of an answer's or a suggestion's explanation.
    CONVINCING = "convincing"
    PARTIAL = "partial"
    NOT_CONVINCING = "not_convincing"
    # A suggestion: accept or reject, timing, ignore and the action outcomes.
    ACCEPT = "accept"
    REJECT = "reject"
    DISMISS = "dismiss"
    SNOOZE = "snooze"
    NOT_NOW = "not_now"
    IGNORE = "ignore"
    ACTED = "acted"
    COMPLETED = "completed"
    NOT_COMPLETED = "not_completed"
    # A compensating event for a relevance or convincing rating (``POST /feedback/{id}/undo``).
    UNDO = "undo"


class FeedbackHandlerStatus(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    DEAD = "dead"


FEEDBACK_STATUS_MOVES: dict[FeedbackHandlerStatus, frozenset[FeedbackHandlerStatus]] = {
    FeedbackHandlerStatus.PENDING: frozenset(
        {FeedbackHandlerStatus.APPLIED, FeedbackHandlerStatus.REJECTED, FeedbackHandlerStatus.DEAD}
    ),
    FeedbackHandlerStatus.DEAD: frozenset({FeedbackHandlerStatus.PENDING}),  # the user retries
    FeedbackHandlerStatus.APPLIED: frozenset(),
    FeedbackHandlerStatus.REJECTED: frozenset(),
}
"""The moves a stored event's handler status may make (the database enforces the same)."""


class FeedbackRejectReason(StrEnum):
    """Why feedback was stored as rejected (REQ-4.17-04). Another user's target is
    ``target_not_found``, exactly like a missing one: the caller learns nothing about it."""

    TYPE_NOT_ALLOWED = "type_not_allowed"  # the type doesn't apply to the target type
    CITATION_REF_MISMATCH = "citation_ref_mismatch"  # citation_ref with a non-citation, or none
    VALUE_REQUIRED = "value_required"  # a correction without a value
    TARGET_NOT_FOUND = "target_not_found"  # missing, or not the caller's
    TARGET_CLOSED = "target_closed"  # a withdrawn or expired suggestion
    TARGET_CHANGED = "target_changed"  # the fact changed since the caller read it
    TARGET_DELETED = "target_deleted"  # the fact was deleted
    NOTHING_TO_CONFIRM = "nothing_to_confirm"  # the fact has no current version
