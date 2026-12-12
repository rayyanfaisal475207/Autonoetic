"""What the agent guardrails raise.

A :class:`GuardrailError` is a call the guardrails refused. The runner records it as an
``agent_tool_calls`` row (``outcome`` and ``reason_code`` come from the exception) and stops the
run with no answer. A :class:`LimitReachedError` is a run limit: the run stops with a disclosed
partial answer or an abstention, never an error (REQ-4.22-10).
"""


class GuardrailError(Exception):
    """A call the guardrails refused (REQ-4.22-09, REQ-4.22-11)."""

    outcome = "not_allowed"
    reason_code = "GUARDRAIL_VIOLATION"


# The refusals keep the names SRS REQ-4.22-09 gives them (``ToolNotAllowed``), without "Error".
class ToolNotAllowed(GuardrailError):  # noqa: N818
    """The tool is not on the calling role's allow-list, or no such tool is registered."""

    reason_code = "TOOL_NOT_ALLOWED"

    def __init__(self, role: str, tool: str, reason_code: str = "TOOL_NOT_ALLOWED") -> None:
        super().__init__(f"role {role!r} may not call tool {tool!r}")
        self.role = role
        self.tool = tool
        self.reason_code = reason_code


class DelegationNotAllowed(GuardrailError):  # noqa: N818
    """The role may not delegate to that role (or the target is not a role)."""

    reason_code = "DELEGATION_NOT_ALLOWED"

    def __init__(self, role: str, target: str) -> None:
        super().__init__(f"role {role!r} may not delegate to {target!r}")
        self.role = role
        self.target = target


class SourceNotAllowed(GuardrailError):  # noqa: N818
    """A call asked for a source outside the run's allowed sources (never widened)."""

    outcome = "source_not_allowed"
    reason_code = "SOURCE_NOT_ALLOWED"


class CanonicalWriteRefused(GuardrailError):  # noqa: N818
    """An agent or one of its tools tried to write. Writes go only through the world-state
    service, never through an agent (REQ-4.22-09; BR-03)."""

    outcome = "write_refused"
    reason_code = "CANONICAL_WRITE_REFUSED"


class RoleCeilingError(ValueError):
    """More than three agent roles, or a role defined twice (REQ-4.22-08)."""


class UnknownRoleError(ValueError):
    """Not one of the registered agent roles. Roles are never created at runtime."""


class LimitReachedError(Exception):
    """A run or delegation limit was reached (REQ-4.22-10). Ends the run, not an error."""

    def __init__(self, reason_code: str, limit: str, cap: float) -> None:
        super().__init__(f"{limit} limit reached ({cap:g})")
        self.reason_code = reason_code
        self.limit = limit
        self.cap = cap


class RunNotResumableError(Exception):
    """No such run for this user, the run has finished, or it is not an agent run."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code
