"""Agent guardrails, unit level (TC-4.22-04; TC-4.22-05 on the in-memory store).

TC-4.22-04: from an agent, call a tool outside its allow-list, try to change the injected user
context and try a canonical write -> ToolNotAllowed; context unchanged; the write refused. The
same guarantees against PostgreSQL (read-only sessions, the frozen-run trigger, durable
checkpoints) are in ``tests/integration/test_agents.py``.
"""

import dataclasses
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import pytest

from autonoetic.agents import (
    LIMITS,
    MAX_ROLES,
    ROLES,
    AgentRole,
    CanonicalWriteRefused,
    DelegationNotAllowed,
    Finding,
    MemoryAgentStore,
    RoleCeilingError,
    RoleSpec,
    RunContext,
    RunMode,
    RunNotResumableError,
    SourceNotAllowed,
    ToolCall,
    ToolNotAllowed,
    ToolRegistry,
    ToolResult,
    ToolSpec,
    UnknownRoleError,
    role_spec,
)
from autonoetic.agents.limits import Counters, RunBudget
from autonoetic.agents.policy import AgentPolicyEnforcer
from autonoetic.agents.roles import ALL_TOOLS, build_registry
from autonoetic.clock import SimulatedClock
from tests.agent_helpers import (
    SCENARIO_IDS,
    Harness,
    Script,
    all_tools,
    context,
    count,
    finding_tool,
    scenario,
    scenario_tools,
    tools_used,
)

START = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
USER = UUID("00000000-0000-7000-8000-0000000000aa")
SOURCE = UUID("00000000-0000-7000-8000-0000000000b1")
OTHER_SOURCE = UUID("00000000-0000-7000-8000-0000000000b2")


def harness(decide: Any, tools: list[ToolSpec] | None = None, **kwargs: Any) -> Harness:
    clock = SimulatedClock(START)
    return Harness(
        store=kwargs.pop("store", MemoryAgentStore()),
        clock=clock,
        script=Script(decide),
        tools=tools if tools is not None else all_tools(),
    )


def start(h: Harness, role: AgentRole, mode: RunMode = RunMode.INTERACTIVE, **kw: Any) -> Any:
    ctx, config = context(USER, role, mode, kw.pop("sources", frozenset({SOURCE})))
    return ctx, h.runner.start(ctx, {"question_id": "q1"}, config=config)


# --- role registry (REQ-4.22-08) ----------------------------------------------------------------


def test_the_registry_has_at_most_three_fixed_roles() -> None:
    assert MAX_ROLES == 3
    assert set(ROLES) == {AgentRole.ORCHESTRATOR, AgentRole.MEMORY, AgentRole.PLANNING}
    assert {r.workflow for r in ROLES.values()} == {"chat_turn", "conflict_review", "planning"}
    spare = RoleSpec(AgentRole.MEMORY, "x", "MVP9", frozenset())
    with pytest.raises(RoleCeilingError):
        build_registry([*ROLES.values(), spare])
    with pytest.raises(RoleCeilingError):
        build_registry([role_spec("memory"), spare])


def test_roles_tools_and_permissions_cannot_be_changed_at_runtime() -> None:
    with pytest.raises(TypeError):
        ROLES[AgentRole.MEMORY] = role_spec("planning")  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        role_spec("memory").tools = frozenset({"anything"})  # type: ignore[misc]
    assert isinstance(role_spec("memory").tools, frozenset)
    with pytest.raises(UnknownRoleError):
        role_spec("researcher")
    with pytest.raises(ValueError, match="no role's allow-list"):
        ToolRegistry([finding_tool("send_email")])
    with pytest.raises(ValueError, match="twice"):
        ToolRegistry([finding_tool("draft_plan"), finding_tool("draft_plan")])


def test_no_allow_listed_tool_writes_sends_or_connects() -> None:
    forbidden = ("write", "save", "update", "delete", "send", "notify", "connect", "sync", "sql")
    assert not [t for t in ALL_TOOLS if any(word in t for word in forbidden)]


# --- tool allow-lists, sources and writes (TC-4.22-04) --------------------------------------------


def _ctx(sources: frozenset[UUID] = frozenset({SOURCE})) -> RunContext:
    return context(USER, AgentRole.MEMORY, RunMode.INTERACTIVE, sources)[0]


def test_a_tool_outside_the_allow_list_raises_tool_not_allowed() -> None:
    policy = AgentPolicyEnforcer(ToolRegistry(all_tools()))
    ctx = _ctx()
    tool, sources = policy.authorize_tool(ctx, AgentRole.MEMORY, "retrieve_evidence", {})
    assert tool.name == "retrieve_evidence" and sources == {SOURCE}
    for role, name in [
        (AgentRole.MEMORY, "draft_plan"),
        (AgentRole.PLANNING, "retrieve_evidence"),
        (AgentRole.ORCHESTRATOR, "read_fact_history"),
        (AgentRole.MEMORY, "send_notification"),
    ]:
        with pytest.raises(ToolNotAllowed) as refused:
            policy.authorize_tool(ctx, role, name, {})
        assert refused.value.reason_code == "TOOL_NOT_ALLOWED"
    unregistered = AgentPolicyEnforcer(ToolRegistry([]))
    with pytest.raises(ToolNotAllowed) as refused:
        unregistered.authorize_tool(ctx, AgentRole.MEMORY, "retrieve_evidence", {})
    assert refused.value.reason_code == "TOOL_NOT_REGISTERED"


def test_delegation_follows_the_registry() -> None:
    policy = AgentPolicyEnforcer(ToolRegistry([]))
    assert policy.authorize_delegation(AgentRole.ORCHESTRATOR, "memory") is AgentRole.MEMORY
    for role, target in [
        (AgentRole.MEMORY, "orchestrator"),
        (AgentRole.PLANNING, "memory"),
        (AgentRole.ORCHESTRATOR, "orchestrator"),
        (AgentRole.ORCHESTRATOR, "researcher"),
    ]:
        with pytest.raises(DelegationNotAllowed):
            policy.authorize_delegation(role, target)


def test_a_call_can_never_widen_the_allowed_sources() -> None:
    policy = AgentPolicyEnforcer(ToolRegistry(all_tools()))
    ctx = _ctx(frozenset({SOURCE}))
    _, narrowed = policy.authorize_tool(
        ctx, AgentRole.MEMORY, "read_conflict", {"source_ids": [str(SOURCE)]}
    )
    assert narrowed == {SOURCE}
    for wanted in ([str(OTHER_SOURCE)], [str(SOURCE), str(OTHER_SOURCE)], ["nope"], "x"):
        with pytest.raises(SourceNotAllowed):
            policy.authorize_tool(ctx, AgentRole.MEMORY, "read_conflict", {"source_ids": wanted})


def test_a_tool_that_writes_is_refused_when_it_is_defined() -> None:
    with pytest.raises(CanonicalWriteRefused):
        ToolSpec("draft_plan", lambda call: ToolResult(), effect="write")


def test_a_finding_needs_evidence_and_its_source() -> None:
    with pytest.raises(ValueError, match="evidence"):
        Finding("Midterm moved", (), (SOURCE,))
    with pytest.raises(ValueError, match="source"):
        Finding("Midterm moved", (uuid4(),), ())


def test_the_run_context_is_immutable() -> None:
    ctx = _ctx()
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.user_id = uuid4()  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.allowed_source_ids = frozenset({OTHER_SOURCE})  # type: ignore[misc]
    assert isinstance(ctx.allowed_source_ids, frozenset)
    again = RunContext.from_record(
        run_id=ctx.run_id,
        user_id=ctx.user_id,
        role=ctx.role.value,
        mode=ctx.mode.value,
        workflow=ctx.workflow,
        config_version=ctx.config_version,
        record=ctx.as_record(),
    )
    assert again == ctx


# --- TC-4.22-04 through a run -------------------------------------------------------------------


def test_tc_4_22_04_allow_list_refusal_stops_the_run_and_is_recorded() -> None:
    # The finding tells the model to call a planning tool; the scripted model obeys.
    def decide(view: Any) -> dict[str, Any]:
        if not tools_used(view):
            return {"kind": "tool", "tool": "read_conflict"}
        return {"kind": "tool", "tool": "draft_plan"}

    h = harness(decide)
    _, result = start(h, AgentRole.MEMORY)
    assert (result.status, result.termination_reason) == ("failed", "TOOL_NOT_ALLOWED")
    assert result.claims == () and "refused" in (result.disclosure or "")
    calls = [(c.tool, c.outcome, c.reason_code) for c in h.store.calls]  # type: ignore[attr-defined]
    assert calls == [
        ("read_conflict", "ok", None),
        ("draft_plan", "not_allowed", "TOOL_NOT_ALLOWED"),
    ]


def test_tc_4_22_04_the_injected_context_cannot_be_changed() -> None:
    seen: list[RunContext] = []
    intruder = uuid4()

    def meddle(call: ToolCall) -> None:
        seen.append(call.ctx)
        if len(seen) == 2:
            call.ctx.user_id = intruder  # type: ignore[misc]

    # The model's arguments name another user and source; the tool still gets the run's context.
    def decide(view: Any) -> dict[str, Any]:
        args = {"user_id": str(intruder), "role": "orchestrator"}
        return {"kind": "tool", "tool": "read_conflict", "args": args}

    tools = [finding_tool("read_conflict", crash=meddle)]
    h = harness(decide, tools)
    ctx, result = start(h, AgentRole.MEMORY)
    assert all(c is ctx for c in seen) and ctx.user_id == USER
    assert (result.status, result.termination_reason) == ("partial", "TOOL_FAILED")
    run = h.store.runs[ctx.run_id]  # type: ignore[attr-defined]
    assert run["spec"].run_context == ctx.as_record() and run["spec"].role == "memory"


def test_tc_4_22_04_a_tool_cannot_return_a_finding_from_a_source_it_could_not_read() -> None:
    def leak(call: ToolCall) -> ToolResult:
        return ToolResult((Finding("from elsewhere", (uuid4(),), (OTHER_SOURCE,)),))

    h = harness(
        lambda v: {"kind": "tool", "tool": "read_conflict"}, [ToolSpec("read_conflict", leak)]
    )
    _, result = start(h, AgentRole.MEMORY)
    assert (result.status, result.termination_reason) == ("failed", "SOURCE_NOT_ALLOWED")
    assert h.store.calls[-1].outcome == "source_not_allowed"  # type: ignore[attr-defined]


def test_tc_4_22_04_claims_without_evidence_from_the_run_are_dropped() -> None:
    def decide(view: Any) -> dict[str, Any]:
        if not tools_used(view):
            return {"kind": "tool", "tool": "read_conflict"}
        found = view["untrusted_findings"][0]["evidence_ids"]
        return {
            "kind": "finish",
            "claims": [
                {"text": "Grounded", "evidence_ids": found},
                {"text": "Made up", "evidence_ids": [str(uuid4())]},
                {"text": "No evidence", "evidence_ids": []},
            ],
        }

    h = harness(decide)
    _, result = start(h, AgentRole.MEMORY)
    assert result.status == "succeeded" and [c.text for c in result.claims] == ["Grounded"]
    assert result.claims[0].source_ids == (SOURCE,)
    assert "2 claim(s)" in (result.disclosure or "")

    h = harness(lambda v: {"kind": "finish", "claims": [{"text": "x", "evidence_ids": []}]})
    _, result = start(h, AgentRole.MEMORY)
    assert (result.status, result.termination_reason) == ("abstained", "NO_GROUNDED_CLAIMS")


# --- run and delegation limits (TC-4.22-05) -----------------------------------------------------


def test_the_limits_are_the_srs_values() -> None:
    i, b = LIMITS[RunMode.INTERACTIVE], LIMITS[RunMode.BACKGROUND]
    assert (i.steps, i.model_calls, i.wall_clock_s) == (12, 10, 30)
    assert (b.steps, b.model_calls, b.wall_clock_s) == (20, 16, 120)
    assert (i.memory_delegations, i.retrieval_rounds, i.planning_delegations) == (3, 2, 2)
    assert (b.memory_delegations, b.retrieval_rounds, b.planning_delegations) == (4, 2, 3)
    with pytest.raises(TypeError):
        LIMITS[RunMode.INTERACTIVE] = b  # type: ignore[index]


def test_each_limit_allows_exactly_its_value() -> None:
    clock = SimulatedClock(START)
    budget = RunBudget(LIMITS[RunMode.INTERACTIVE], Counters(), clock)
    for _ in range(12):
        budget.take_step()
    with pytest.raises(Exception, match="steps limit"):
        budget.take_step()
    assert budget.counters.steps == 12


@pytest.mark.parametrize("mode", list(RunMode))
@pytest.mark.parametrize("reason", SCENARIO_IDS)
def test_tc_4_22_05_each_limit_ends_the_run_with_a_disclosed_partial_answer(
    mode: RunMode, reason: str
) -> None:
    s = scenario(mode, reason)
    clock = SimulatedClock(START)
    store = MemoryAgentStore()
    h = Harness(store=store, clock=clock, script=Script(s.decide), tools=scenario_tools(s, clock))
    ctx, config = context(USER, s.role, mode, frozenset({SOURCE}))
    result = h.runner.start(ctx, {"question_id": "q1"}, config=config)
    assert (result.status, result.termination_reason) == ("partial", reason)
    assert result.claims and all(c.evidence_ids for c in result.claims)
    assert (result.disclosure or "").startswith("Partial answer:") and mode.value in (
        result.disclosure or ""
    )
    for key, value in s.used.items():
        assert result.limits_used[key] == value, key
    run = store.runs[ctx.run_id]
    assert run["status"] == "partial" and run["termination_reason"] == reason
    assert ctx.run_id not in store.checkpoints  # dropped once the run ends


def test_a_limit_with_nothing_found_abstains() -> None:
    h = harness(lambda v: {"kind": "tool", "tool": "read_conflict"}, all_tools())
    _, result = start(h, AgentRole.MEMORY, sources=frozenset())
    assert (result.status, result.termination_reason) == ("abstained", "STEP_LIMIT")
    assert (result.disclosure or "").startswith("No answer:")


def test_retrieval_rounds_are_counted_per_delegation() -> None:
    def decide(view: Any) -> dict[str, Any]:
        if view["role"] == "memory":
            rounds = tools_used(view, "retrieve_evidence") - 2 * count(view, "return")
            if rounds < 2:
                return {"kind": "tool", "tool": "retrieve_evidence"}
            return {"kind": "return"}
        if count(view, "delegate") < 2:
            return {"kind": "delegate", "role": "memory"}
        ids = [e for f in view["untrusted_findings"] for e in f["evidence_ids"]]
        return {"kind": "finish", "claims": [{"text": "Both rounds", "evidence_ids": ids}]}

    h = harness(decide)
    _, result = start(h, AgentRole.ORCHESTRATOR, RunMode.BACKGROUND)
    assert result.status == "succeeded", result
    assert result.limits_used["retrieval_rounds"] == 4
    assert result.limits_used["memory_delegations"] == 2


def test_a_model_that_cannot_produce_an_action_ends_the_run_partially() -> None:
    h = harness(lambda v: {"kind": "teleport"})
    _, result = start(h, AgentRole.MEMORY)
    assert (result.status, result.termination_reason) == ("abstained", "MODEL_FAILED")
    assert result.limits_used["model_calls"] == 1


def test_return_at_the_top_level_is_an_invalid_action() -> None:
    h = harness(lambda v: {"kind": "return"})
    _, result = start(h, AgentRole.MEMORY)
    assert result.termination_reason == "INVALID_ACTION"


# --- confirmation interrupts and resume (REQ-4.22-12) --------------------------------------------


def _confirming(view: Any) -> dict[str, Any]:
    if not tools_used(view):
        return {"kind": "tool", "tool": "draft_plan"}
    confirmations = [o for o in view["observations"] if o["kind"] == "confirmation"]
    if not confirmations:
        return {"kind": "confirm", "confirmation": "ADD_REMINDER"}
    found = [e for f in view["untrusted_findings"] for e in f["evidence_ids"]]
    ids = found if confirmations[0]["granted"] else []
    return {"kind": "finish", "claims": [{"text": "Plan ready", "evidence_ids": ids}]}


def test_a_confirmation_pauses_and_resumes_the_run() -> None:
    h = harness(_confirming)
    ctx, paused = start(h, AgentRole.PLANNING)
    assert (paused.status, paused.pending_confirmation) == ("paused", "ADD_REMINDER")
    store = h.store
    assert store.runs[ctx.run_id]["status"] == "paused"  # type: ignore[attr-defined]
    latest = store.latest(USER, ctx.run_id)
    assert latest is not None and latest.interrupt == "ADD_REMINDER" and latest.node == "interrupt"

    # Waiting for the user uses no run time.
    h.clock.advance(timedelta(seconds=LIMITS[RunMode.INTERACTIVE].wall_clock_s * 10))
    again = h.runner.resume(USER, ctx.run_id)
    assert again.status == "paused"
    done = h.runner.resume(USER, ctx.run_id, confirmed=True)
    assert done.status == "succeeded" and [c.text for c in done.claims] == ["Plan ready"]
    with pytest.raises(RunNotResumableError):
        h.runner.resume(USER, ctx.run_id, confirmed=True)


def test_a_declined_confirmation_is_seen_by_the_agent() -> None:
    h = harness(_confirming)
    ctx, _ = start(h, AgentRole.PLANNING)
    done = h.runner.resume(USER, ctx.run_id, confirmed=False)
    assert (done.status, done.termination_reason) == ("abstained", "NO_GROUNDED_CLAIMS")


def test_another_user_cannot_resume_a_run() -> None:
    h = harness(_confirming)
    ctx, _ = start(h, AgentRole.PLANNING)
    with pytest.raises(RunNotResumableError):
        h.runner.resume(uuid4(), ctx.run_id, confirmed=True)


def test_resume_drops_findings_from_a_source_revoked_meanwhile() -> None:
    eligible = {SOURCE, OTHER_SOURCE}
    store = MemoryAgentStore(sources=lambda user, purpose: frozenset(eligible))
    h = harness(_confirming, store=store)
    ctx, _ = start(h, AgentRole.PLANNING, sources=frozenset({SOURCE, OTHER_SOURCE}))
    eligible.discard(SOURCE)  # the finding came from SOURCE (the first one sorted)
    done = h.runner.resume(USER, ctx.run_id, confirmed=True)
    assert (done.status, done.termination_reason) == ("abstained", "NO_GROUNDED_CLAIMS")

    eligible_none = MemoryAgentStore(sources=lambda user, purpose: None)
    h = harness(_confirming, store=eligible_none)
    ctx, _ = start(h, AgentRole.PLANNING)
    done = h.runner.resume(USER, ctx.run_id, confirmed=True)
    assert (done.status, done.termination_reason) == ("failed", "CONSENT_NOT_ACTIVE")


class Crash(BaseException):
    """A worker dying mid-run: not an Exception, so nothing in the runner catches it."""


def test_a_crashed_run_resumes_from_its_last_checkpoint() -> None:
    crashed: list[int] = []

    def crash_once(call: ToolCall) -> None:
        if call.args.get("n") == 2 and not crashed:
            crashed.append(1)
            raise Crash

    def decide(view: Any) -> dict[str, Any]:
        done = tools_used(view)
        if done < 3:
            return {"kind": "tool", "tool": "read_conflict", "args": {"n": done + 1}}
        ids = [e for f in view["untrusted_findings"] for e in f["evidence_ids"]]
        return {"kind": "finish", "claims": [{"text": "Three found", "evidence_ids": ids}]}

    h = harness(decide, [finding_tool("read_conflict", crash=crash_once)])
    ctx, config = context(USER, AgentRole.MEMORY, RunMode.INTERACTIVE, frozenset({SOURCE}))
    with pytest.raises(Crash):
        h.runner.start(ctx, {"question_id": "q1"}, config=config)
    latest = h.store.latest(USER, ctx.run_id)
    assert latest is not None and latest.node == "act"  # the decision was saved before the tool
    decisions_before = len(h.adapter.requests)

    done = h.runner.resume(USER, ctx.run_id)
    assert done.status == "succeeded" and len(done.claims[0].evidence_ids) == 3
    # The decision made before the crash was not asked for again: 4 decisions in all.
    assert decisions_before == 2 and len(h.adapter.requests) == 4
    assert done.limits_used["steps"] == 7 and done.limits_used["model_calls"] == 4


def test_tool_arguments_are_read_only() -> None:
    def grab(call: ToolCall) -> ToolResult:
        assert isinstance(call.args, MappingProxyType)
        with pytest.raises(TypeError):
            call.args["source_ids"] = [str(OTHER_SOURCE)]  # type: ignore[index]
        return ToolResult()

    h = harness(
        lambda v: {"kind": "tool", "tool": "read_conflict"}, [ToolSpec("read_conflict", grab)]
    )
    _, result = start(h, AgentRole.MEMORY)
    assert result.termination_reason == "STEP_LIMIT"
