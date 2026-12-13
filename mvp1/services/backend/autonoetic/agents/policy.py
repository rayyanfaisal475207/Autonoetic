"""The policy gate every agent tool call passes through (REQ-4.22-09, REQ-4.22-11; BR-03).

For each call, in order:

1. the tool must be on the calling role's allow-list and registered, else ``ToolNotAllowed``;
2. the sources it asks for must be within the run's allowed sources (never widened), else
   ``SourceNotAllowed``;
3. the tool runs in a **read-only** tenant transaction: ``SET TRANSACTION READ ONLY`` before
   anything else, then the RLS tenant, then the Policy Enforcer checks product-use consent and
   that every source the call may read is still eligible for the run's purpose. Any write the
   tool tries is refused (``CanonicalWriteRefused``): ORM changes by a flush guard, and any
   statement that is not a plain read (``SELECT``, ``WITH``, ``VALUES``, ``TABLE``, ``SHOW``),
   or that calls ``set_config`` (which could move the RLS tenant), by a statement guard, both
   before any SQL is sent; and whatever reaches the server by PostgreSQL itself, since the
   transaction is read-only (SQLSTATE 25006).

Agents get no engine, connector or notifier: a tool sees only the frozen context, the read-only
session and its arguments. The run's own records (run row, checkpoints, tool calls) are written
by the runner's store in separate transactions, never by an agent or a tool.
"""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, UOWTransaction

from autonoetic.agents.context import RunContext
from autonoetic.agents.errors import (
    CanonicalWriteRefused,
    DelegationNotAllowed,
    SourceNotAllowed,
    ToolNotAllowed,
)
from autonoetic.agents.roles import AgentRole, role_spec
from autonoetic.agents.tools import ToolRegistry, ToolSpec
from autonoetic.db.engine import set_tenant
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer

READ_ONLY_SQLSTATE = "25006"  # read_only_sql_transaction


class ConsentNotActive(SourceNotAllowed):
    """Product-use consent was withdrawn: no source may be read."""

    reason_code = "CONSENT_NOT_ACTIVE"


_READ_STATEMENTS = frozenset({"select", "with", "values", "table", "show"})


def _refuse_statement(
    conn: Connection,
    cursor: object,
    statement: str,
    parameters: object,
    context: object,
    executemany: bool,
) -> None:
    words = statement.lstrip().lstrip("(").split(None, 1)
    head = words[0].lower() if words else ""
    if head not in _READ_STATEMENTS or "set_config" in statement.lower():
        raise CanonicalWriteRefused("an agent tool may only read")


def _refuse_flush(session: Session, flush_context: UOWTransaction, instances: object) -> None:
    if session.new or session.dirty or session.deleted:
        raise CanonicalWriteRefused("an agent tool tried to write through the ORM")


def requested_sources(ctx: RunContext, args: Mapping[str, Any]) -> frozenset[UUID]:
    """The sources a call may read: the ones it names, which must all be allowed, or every
    allowed source when it names none."""
    named = args.get("source_ids")
    if named is None:
        return ctx.allowed_source_ids
    if not isinstance(named, list):
        raise SourceNotAllowed("source_ids must be a list")
    try:
        wanted = frozenset(UUID(str(s)) for s in named)
    except ValueError:
        raise SourceNotAllowed("source_ids must be source IDs") from None
    if not wanted <= ctx.allowed_source_ids:
        raise SourceNotAllowed("a call asked for a source outside the run's allowed sources")
    return wanted


class AgentPolicyEnforcer:
    def __init__(self, tools: ToolRegistry, engine: Engine | None = None) -> None:
        self.tools = tools
        self._engine = engine

    def authorize_tool(
        self, ctx: RunContext, role: AgentRole, name: str, args: Mapping[str, Any]
    ) -> tuple[ToolSpec, frozenset[UUID]]:
        if name not in role_spec(role).tools:
            raise ToolNotAllowed(role.value, name)
        tool = self.tools.get(name)
        if tool is None:
            raise ToolNotAllowed(role.value, name, "TOOL_NOT_REGISTERED")
        return tool, requested_sources(ctx, args)

    def authorize_delegation(self, role: AgentRole, target: str) -> AgentRole:
        try:
            to = AgentRole(target)
        except ValueError:
            raise DelegationNotAllowed(role.value, target) from None
        if to not in role_spec(role).delegates_to:
            raise DelegationNotAllowed(role.value, target)
        return to

    @contextmanager
    def tool_session(self, ctx: RunContext, sources: frozenset[UUID]) -> Iterator[Session | None]:
        """The session a tool runs in: read-only, scoped to the run's user, checked by the
        Policy Enforcer. ``None`` when there is no database (the in-memory store)."""
        if self._engine is None:
            yield None
            return
        with read_only_session(self._engine, ctx.user_id) as session:
            # AuthContext.session_id carries the run ID: an agent has no sign-in session.
            enforcer = PolicyEnforcer(session, AuthContext(ctx.user_id, ctx.run_id, ctx.data_class))
            if not enforcer.product_consent_active():
                raise ConsentNotActive("product-use consent is not active")
            for source in sorted(sources):
                if not enforcer.source_eligible(source, ctx.purpose):
                    raise SourceNotAllowed("a source is no longer eligible for this purpose")
            yield session


@contextmanager
def read_only_session(engine: Engine, user_id: UUID) -> Iterator[Session]:
    """A ``READ ONLY`` tenant transaction for ``user_id`` with the write guards installed: the
    flush guard, the statement guard (plain reads only, no ``set_config``) and PostgreSQL's own
    refusal (SQLSTATE 25006) all raise ``CanonicalWriteRefused``. Agent tools run in one; so
    do the read steps of the brief pipeline (MVP2 8), which uses the agents' run record and
    limits without an agent."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        session.execute(text("SET TRANSACTION READ ONLY"))
        set_tenant(session, user_id)
        connection = session.connection()
        event.listen(session, "before_flush", _refuse_flush)
        event.listen(connection, "before_cursor_execute", _refuse_statement)
        try:
            yield session
        except DBAPIError as error:
            if getattr(error.orig, "sqlstate", None) == READ_ONLY_SQLSTATE:
                raise CanonicalWriteRefused("a read-only step tried to write") from error
            raise
        finally:
            event.remove(connection, "before_cursor_execute", _refuse_statement)
            event.remove(session, "before_flush", _refuse_flush)
