"""What a goal operation refuses, with a code the API returns."""


class GoalNotFoundError(LookupError):
    """No such goal, milestone, checkpoint or offer for this user."""


class StaleGoalError(Exception):
    """The row changed since the client read it (``row_version``)."""


class GoalStateError(Exception):
    """The goal, milestone or checkpoint is not in a state that allows this (409)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class GoalValueError(Exception):
    """A value breaks a rule (422)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
