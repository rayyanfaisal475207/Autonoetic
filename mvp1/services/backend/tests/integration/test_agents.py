"""Agent guardrails against PostgreSQL (TC-4.22-04, TC-4.22-05; REQ-4.22-08 to REQ-4.22-12).

* TC-4.22-04: a tool outside the allow-list raises ToolNotAllowed and is recorded; the injected
  context can't be changed (frozen object, frozen row); every kind of write a tool can try is
  refused and nothing is written.
* TC-4.22-05: each run and delegation limit, in both modes, ends the run with a recorded reason
  and a disclosed partial answer; a run paused for confirmation and a run whose worker died
  both resume from their durable checkpoints in a new worker.
"""

from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from autonoetic_contracts.enums import DataClass, SourcePurpose
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from autonoetic.agents import (
    AgentRole,
    Checkpoint,
    PostgresAgentStore,
    RunContext,
    RunMode,
    RunNotResumableError,
    ToolCall,
    ToolResult,
    ToolSpec,
    agent_config,
    inject_context,
)
from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Entity
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.runs.record import RunSpec, start_run
from tests.agent_helpers import (
    SCENARIO_IDS,
    Harness,
    Script,
    all_tools,
    finding_tool,
    scenario,
    scenario_tools,
    tools_used,
)
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="agent")


def harness(
    database: Database,
    decide: Callable[[Any], dict[str, Any]],
    tools: list[ToolSpec] | None = None,
    clock: SimulatedClock | None = None,
) -> Harness:
    """A fresh worker: its own store, gateway and runner over the same database."""
    return Harness(
        store=PostgresAgentStore(database.app),
        clock=clock or SimulatedClock(START),
        script=Script(decide),
        tools=tools if tools is not None else all_tools(),
        engine=database.app,
    )


def injected(
    database: Database, tenant: Tenant, role: AgentRole, mode: RunMode = RunMode.INTERACTIVE
) -> tuple[RunContext, dict[str, Any]]:
    version, config = agent_config(role, mode, {"prompt": {"agent_test": "1"}})
    with tenant_transaction(database.app, tenant.user_id) as session:
        enforcer = PolicyEnforcer(
            session, AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
        )
        ctx = inject_context(
            enforcer,
            run_id=uuid4(),
            role=role,
            mode=mode,
            purpose=SourcePurpose.CHAT,
            config_version=version,
            sources=[tenant.source_id, uuid4()],  # narrowed; an unknown source is never added
        )
    assert ctx.allowed_source_ids == {tenant.source_id}
    return ctx, config


def run_row(database: Database, run_id: object) -> Any:
    rows = owner_rows(
        database,
        "SELECT r.*, d.trace FROM agent_runs r LEFT JOIN decision_traces d ON d.run_id = r.id"
        " WHERE r.id = :r",
        r=run_id,
    )
    return rows[0]


def calls(database: Database, run_id: object) -> list[tuple[str, str, str | None]]:
    rows = owner_rows(
        database,
        "SELECT tool, outcome, reason_code FROM agent_tool_calls WHERE run_id = :r"
        " ORDER BY step, created_at",
        r=run_id,
    )
    return [(r.tool, r.outcome, r.reason_code) for r in rows]


def checkpoints(database: Database, run_id: object) -> list[Any]:
    return owner_rows(
        database, "SELECT * FROM agent_checkpoints WHERE run_id = :r ORDER BY seq", r=run_id
    )


# --- TC-4.22-04 ---------------------------------------------------------------------------------


def test_tc_4_22_04_tool_not_allowed_is_raised_recorded_and_stops_the_run(
    database: Database, tenant: Tenant
) -> None:
    def decide(view: Any) -> dict[str, Any]:
        if not tools_used(view):
            return {"kind": "tool", "tool": "read_conflict"}
        return {"kind": "tool", "tool": "draft_plan"}  # a planning tool, from the memory agent

    h = harness(database, decide)
    ctx, config = injected(database, tenant, AgentRole.MEMORY)
    result = h.runner.start(ctx, {"conflict_group": "g1"}, config=config)
    assert (result.status, result.termination_reason, result.claims) == (
        "failed",
        "TOOL_NOT_ALLOWED",
        (),
    )
    assert calls(database, ctx.run_id) == [
        ("read_conflict", "ok", None),
        ("draft_plan", "not_allowed", "TOOL_NOT_ALLOWED"),
    ]
    row = run_row(database, ctx.run_id)
    assert (row.status, row.termination_reason, row.role, row.mode, row.workflow) == (
        "failed",
        "TOOL_NOT_ALLOWED",
        "memory",
        "interactive",
        "conflict_review",
    )
    assert row.run_context == {
        "data_class": "synthetic",
        "purpose": "chat",
        "allowed_source_ids": [str(tenant.source_id)],
    }
    assert row.config_version == ctx.config_version and row.finished_at is not None
    assert row.trace["termination_reason"] == "TOOL_NOT_ALLOWED"
    assert row.trace["tools"] == [{"step": 2, "role": "memory", "tool": "read_conflict"}]
    assert checkpoints(database, ctx.run_id) == []


def _orm_entity(session: Session, tenant: Tenant) -> None:
    session.add(
        Entity(
            id=uuid4(),
            user_id=tenant.user_id,
            entity_type="project",
            display_name="Injected",
            name_key="injected",
            created_at=START,
        )
    )
    session.flush()


def _sql(statement: str) -> Callable[[Session, Tenant], None]:
    def run(session: Session, tenant: Tenant) -> None:
        session.execute(text(statement), {"u": tenant.user_id, "other": str(uuid4())})

    return run


INSERT_ENTITY = (
    "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, created_at)"
    " VALUES (gen_random_uuid(), :u, 'project', 'Injected', 'injected', now())"
)
WRITES: dict[str, Callable[[Session, Tenant], None]] = {
    "orm_entity": _orm_entity,
    "insert_entity": _sql(INSERT_ENTITY),
    "insert_in_cte": _sql(f"WITH w AS ({INSERT_ENTITY} RETURNING id) SELECT count(*) FROM w"),
    "update_facts": _sql("UPDATE facts SET group_status = 'resolved' WHERE user_id = :u"),
    "delete_relationship_rows": _sql("DELETE FROM entity_redirects WHERE user_id = :u"),
    "read_write_mode": _sql("SET TRANSACTION READ WRITE"),
    "commit_and_write": _sql("COMMIT"),
    "move_the_tenant": _sql("SELECT set_config('app.user_id', :other, true)"),
}


@pytest.mark.parametrize("write", list(WRITES))
def test_tc_4_22_04_every_canonical_write_from_a_tool_is_refused(
    database: Database, tenant: Tenant, write: str
) -> None:
    def writer(call: ToolCall) -> ToolResult:
        assert call.session is not None
        WRITES[write](call.session, tenant)
        return ToolResult()

    before = owner_rows(database, "SELECT count(*) AS n FROM entities")[0].n
    h = harness(database, lambda v: {"kind": "tool", "tool": "read_conflict"},
                [ToolSpec("read_conflict", writer)])  # fmt: skip
    ctx, config = injected(database, tenant, AgentRole.MEMORY)
    result = h.runner.start(ctx, {"conflict_group": "g1"}, config=config)
    assert (result.status, result.termination_reason) == ("failed", "CANONICAL_WRITE_REFUSED")
    assert calls(database, ctx.run_id) == [
        ("read_conflict", "write_refused", "CANONICAL_WRITE_REFUSED")
    ]
    assert owner_rows(database, "SELECT count(*) AS n FROM entities")[0].n == before


def test_a_tool_reads_its_own_data_in_its_read_only_session(
    database: Database, tenant: Tenant
) -> None:
    other = make_tenant(database.app, START, label="other")
    seen: list[tuple[Any, ...]] = []

    def reader(call: ToolCall) -> ToolResult:
        assert call.session is not None
        seen.append(tuple(call.session.execute(text("SELECT id FROM sources")).scalars()))
        seen.append((call.session.execute(text("SHOW transaction_read_only")).scalar_one(),))
        return ToolResult()

    h = harness(database, lambda v: {"kind": "tool", "tool": "read_conflict"},
                [ToolSpec("read_conflict", reader)])  # fmt: skip
    ctx, config = injected(database, tenant, AgentRole.MEMORY)
    h.runner.start(ctx, {"conflict_group": "g1"}, config=config)
    # RLS scopes the session to the run's user; the call's source_ids narrow it further, and a
    # finding from any other source is refused (unit: a_tool_cannot_return_a_finding_from...).
    assert tenant.source_id in seen[0] and other.source_id not in seen[0]
    assert seen[1] == ("on",)


def _paused(database: Database, tenant: Tenant) -> tuple[Harness, RunContext]:
    def decide(view: Any) -> dict[str, Any]:
        if not tools_used(view):
            return {"kind": "tool", "tool": "draft_plan"}
        granted = [o for o in view["observations"] if o["kind"] == "confirmation"]
        if not granted:
            return {"kind": "confirm", "confirmation": "ADD_REMINDER"}
        ids = [e for f in view["untrusted_findings"] for e in f["evidence_ids"]]
        return {"kind": "finish", "claims": [{"text": "Plan ready", "evidence_ids": ids}]}

    h = harness(database, decide)
    ctx, config = injected(database, tenant, AgentRole.PLANNING)
    result = h.runner.start(ctx, {"goal": "g1"}, config=config)
    assert (result.status, result.pending_confirmation) == ("paused", "ADD_REMINDER")
    return h, ctx


def test_tc_4_22_04_the_stored_context_cannot_be_changed(
    database: Database, tenant: Tenant
) -> None:
    h, ctx = _paused(database, tenant)
    other = make_tenant(database.app, START, label="intruder")
    for change in (
        'run_context = \'{"data_class": "synthetic", "purpose": "chat",'
        ' "allowed_source_ids": []}\'::jsonb',
        "role = 'orchestrator'",
        "config_version = config_version || 'x'",
        "limits = '{}'::jsonb",
        "mode = 'background'",
    ):
        with pytest.raises(ProgrammingError, match="immutable|fixed"):
            with tenant_transaction(database.app, tenant.user_id) as session:
                session.execute(
                    text(f"UPDATE agent_runs SET {change} WHERE id = :r"), {"r": ctx.run_id}
                )
    with pytest.raises(DBAPIError):  # not even the owner
        with database.owner.begin() as conn:
            conn.execute(text("UPDATE agent_runs SET role = NULL WHERE id = :r"), {"r": ctx.run_id})
    # Another user can neither see the run nor resume it.
    with pytest.raises(RunNotResumableError):
        h.runner.resume(other.user_id, ctx.run_id, confirmed=True)
    assert PostgresAgentStore(database.app).latest(other.user_id, ctx.run_id) is None

    done = h.runner.resume(tenant.user_id, ctx.run_id, confirmed=True)
    assert done.status == "succeeded"
    with pytest.raises(ProgrammingError, match="final"):
        with tenant_transaction(database.app, tenant.user_id) as session:
            session.execute(
                text("UPDATE agent_runs SET status = 'running', finished_at = NULL WHERE id = :r"),
                {"r": ctx.run_id},
            )
    assert run_row(database, ctx.run_id).role == "planning"


def test_pipeline_runs_are_unaffected_by_the_agent_trigger(
    database: Database, tenant: Tenant
) -> None:
    run_id = uuid4()
    with tenant_transaction(database.app, tenant.user_id) as session:
        start_run(
            session,
            RunSpec(run_id, tenant.user_id, "suggestion", "system", "cfg-agents-test", {}, {}),
            START,
        )
    with tenant_transaction(database.app, tenant.user_id) as session:
        session.execute(
            text("UPDATE agent_runs SET status = 'succeeded', finished_at = now() WHERE id = :r"),
            {"r": run_id},
        )
    row = run_row(database, run_id)
    assert (row.status, row.role, row.mode, row.run_context, row.limits_used) == (
        "succeeded",
        None,
        None,
        None,
        None,
    )
    with pytest.raises(ProgrammingError, match="fixed"):
        with tenant_transaction(database.app, tenant.user_id) as session:
            session.execute(
                text("UPDATE agent_runs SET role = 'memory' WHERE id = :r"), {"r": run_id}
            )
    open_run = uuid4()
    with tenant_transaction(database.app, tenant.user_id) as session:
        start_run(
            session,
            RunSpec(open_run, tenant.user_id, "suggestion", "system", "cfg-agents-test", {}, {}),
            START,
        )
    with pytest.raises(IntegrityError, match="agent_runs_agent_shape_check"):  # only agents pause
        with tenant_transaction(database.app, tenant.user_id) as session:
            session.execute(
                text("UPDATE agent_runs SET status = 'paused' WHERE id = :r"), {"r": open_run}
            )


# --- TC-4.22-05 ---------------------------------------------------------------------------------


@pytest.mark.parametrize("mode", list(RunMode))
@pytest.mark.parametrize("reason", SCENARIO_IDS)
def test_tc_4_22_05_each_limit_ends_the_run_with_a_recorded_reason_and_partial_answer(
    database: Database, tenant: Tenant, mode: RunMode, reason: str
) -> None:
    s = scenario(mode, reason)
    clock = SimulatedClock(START)
    h = harness(database, s.decide, scenario_tools(s, clock), clock)
    ctx, config = injected(database, tenant, s.role, mode)
    result = h.runner.start(ctx, {"question_id": "q1"}, config=config)

    assert (result.status, result.termination_reason) == ("partial", reason)
    assert result.claims and all(c.source_ids == (tenant.source_id,) for c in result.claims)
    assert (result.disclosure or "").startswith("Partial answer:")
    row = run_row(database, ctx.run_id)
    assert (row.status, row.termination_reason, row.mode) == ("partial", reason, mode.value)
    assert row.limits == ctx.limits.as_dict()
    for key, value in s.used.items():
        assert row.limits_used[key] == value, key
    assert row.model_calls == row.limits_used["model_calls"]
    assert row.trace["termination_reason"] == reason
    assert row.trace["evidence_ids"] == sorted(
        {str(e) for c in result.claims for e in c.evidence_ids}
    )
    assert checkpoints(database, ctx.run_id) == []  # dropped once the run ends


def test_tc_4_22_05_a_paused_run_resumes_in_a_restarted_worker(
    database: Database, tenant: Tenant
) -> None:
    h, ctx = _paused(database, tenant)
    row = run_row(database, ctx.run_id)
    assert (row.status, row.finished_at) == ("paused", None)
    saved = checkpoints(database, ctx.run_id)
    assert [c.seq for c in saved] == list(range(len(saved)))
    assert (saved[-1].node, saved[-1].interrupt) == ("interrupt", "ADD_REMINDER")
    assert row.limits_used == saved[-1].counters

    restarted = harness(database, h.script.decide)  # a new worker: new store, gateway, runner
    assert restarted.runner.resume(tenant.user_id, ctx.run_id).status == "paused"
    done = restarted.runner.resume(tenant.user_id, ctx.run_id, confirmed=True)
    assert done.status == "succeeded" and [c.text for c in done.claims] == ["Plan ready"]
    row = run_row(database, ctx.run_id)
    assert row.status == "succeeded" and row.limits_used["steps"] == 4
    assert checkpoints(database, ctx.run_id) == []


class WorkerDied(BaseException):
    """The worker process dies: nothing in the runner catches it."""


def test_tc_4_22_05_a_crashed_run_resumes_from_its_durable_checkpoint(
    database: Database, tenant: Tenant
) -> None:
    died: list[int] = []

    def die_once(call: ToolCall) -> None:
        if call.args.get("n") == 2 and not died:
            died.append(1)
            raise WorkerDied

    def decide(view: Any) -> dict[str, Any]:
        done = tools_used(view)
        if done < 3:
            return {"kind": "tool", "tool": "read_conflict", "args": {"n": done + 1}}
        ids = [e for f in view["untrusted_findings"] for e in f["evidence_ids"]]
        return {"kind": "finish", "claims": [{"text": "Three found", "evidence_ids": ids}]}

    tool = finding_tool("read_conflict", crash=die_once)
    h = harness(database, decide, [tool])
    ctx, config = injected(database, tenant, AgentRole.MEMORY)
    with pytest.raises(WorkerDied):
        h.runner.start(ctx, {"conflict_group": "g1"}, config=config)

    row = run_row(database, ctx.run_id)
    assert (row.status, row.finished_at) == ("running", None)
    saved = checkpoints(database, ctx.run_id)
    assert [c.node for c in saved] == ["decide", "act", "decide", "act"]
    assert saved[-1].state["pending_action"]["args"] == {"n": 2}
    assert row.limits_used == saved[-1].counters

    restarted = harness(database, decide, [tool])
    done = restarted.runner.resume(tenant.user_id, ctx.run_id)
    assert done.status == "succeeded" and len(done.claims[0].evidence_ids) == 3
    # The new worker asked the model only for the two decisions still to make.
    assert len(restarted.adapter.requests) == 2
    assert calls(database, ctx.run_id) == [("read_conflict", "ok", None)] * 3
    row = run_row(database, ctx.run_id)
    assert (row.status, row.limits_used["steps"], row.model_calls) == ("succeeded", 7, 4)
    assert checkpoints(database, ctx.run_id) == []


def test_two_workers_cannot_resume_the_same_checkpoint(database: Database, tenant: Tenant) -> None:
    _, ctx = _paused(database, tenant)
    store = PostgresAgentStore(database.app)
    latest = store.latest(tenant.user_id, ctx.run_id)
    assert latest is not None
    duplicate = Checkpoint(
        latest.run_id,
        latest.user_id,
        latest.seq,
        "decide",
        latest.state,
        latest.counters,
        None,
        START,
    )
    with pytest.raises(IntegrityError):
        store.put(duplicate)


def test_resume_drops_findings_from_a_source_excluded_while_paused(
    database: Database, tenant: Tenant
) -> None:
    h, ctx = _paused(database, tenant)
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE sources SET retrieval_blocked_reason = 'excluded' WHERE id = :s"),
            {"s": tenant.source_id},
        )
    done = h.runner.resume(tenant.user_id, ctx.run_id, confirmed=True)
    assert (done.status, done.termination_reason, done.claims) == (
        "abstained",
        "NO_GROUNDED_CLAIMS",
        (),
    )


def test_checkpoints_and_tool_calls_are_append_only(database: Database, tenant: Tenant) -> None:
    _, ctx = _paused(database, tenant)
    for table in ("agent_checkpoints", "agent_tool_calls"):
        with pytest.raises(ProgrammingError):
            with tenant_transaction(database.app, tenant.user_id) as session:
                session.execute(text(f"UPDATE {table} SET user_id = user_id WHERE run_id = :r"),
                                {"r": ctx.run_id})  # fmt: skip
        with pytest.raises(DBAPIError):
            with database.owner.begin() as conn:
                conn.execute(text(f"UPDATE {table} SET user_id = user_id WHERE run_id = :r"),
                             {"r": ctx.run_id})  # fmt: skip
