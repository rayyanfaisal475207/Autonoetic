"""The Planning Agent: the ``planning`` role wired into a LangGraph workflow (MVP3 M3-08).

ADR 005 adds an agent only where a workflow needs stateful branching, approvals or
resumption. Planning needs all three: it branches on what it finds (no active goal, goals
without milestones, a plan with or without sessions), it waits for the user's decision on every
session (REQ-4.13-11; BR-02: only the user accepts a plan), and that wait outlives requests and
worker restarts (REQ-4.22-12). The steps themselves are known, so they are fixed nodes (SDS 6.5:
"known steps are a pipeline"); the one model call proposes milestones (REQ-4.13-03).

Graph (``thread_id`` = the ``agent_runs`` row, checkpoints in ``agent_checkpoints`` through
:class:`~autonoetic.agents.graph_saver.AgentCheckpointSaver`)::

    START → propose ─┬─ no plan, a limit, a refusal ─────────────→ END
                     └→ milestones ─┬─ nothing to decide, a limit → END
                                    └→ await_decision ⟲ (one interrupt per decision) → END

* ``propose``: the role's tools through the agent policy gate (allow-list, sources within the
  immutable context, read-only tenant sessions): ``read_commitments``, ``read_calendar_window``
  and ``draft_plan`` (M3-06's engine). The engine's hard-constraint checker must find nothing on
  the best plan (else nothing is stored: ``HARD_CONSTRAINT_VIOLATION``) and on the runner-up
  (else it is dropped). The plan is stored ``proposed`` by the workflow, never by a tool.
* ``milestones``: decomposition proposals for active goals with no live milestone
  (:mod:`autonoetic.plans.decompose`), validated and stored ``proposed`` by M3-05.
* ``await_decision``: ``interrupt`` with code ``PLAN_DECISION``. The user's decision is recorded
  by :func:`autonoetic.plans.store.decide` (the API) and the run is resumed to read it. When no
  session is left undecided, or the plan expired or was superseded, the run ends.

Every node counts against the run limits of its mode (REQ-4.22-10: steps, model calls, wall
clock); a limit ends the run ``partial`` with its reason, keeping whatever was already stored.
A guardrail refusal ends it ``failed``. Nothing in the graph can complete a goal or milestone,
schedule a session, write to a provider or send a notification (REQ-4.13-16, REQ-4.22-09).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Any, Literal, NotRequired, TypedDict
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.enums import DataClass, SourcePurpose
from autonoetic_contracts.goals import GoalStatus, MilestoneStatus
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.planning import PlanProposal, PlanStatus, PlanTrigger
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import Engine

from autonoetic.agents.context import RunContext, agent_config, inject_context
from autonoetic.agents.errors import (
    GuardrailError,
    LimitReachedError,
    RunNotResumableError,
    SourceNotAllowed,
)
from autonoetic.agents.graph_saver import AgentCheckpointSaver
from autonoetic.agents.limits import LIMITS, Counters, RunBudget, RunMode
from autonoetic.agents.policy import AgentPolicyEnforcer
from autonoetic.agents.roles import AgentRole, role_spec
from autonoetic.agents.runner import ToolFailedError
from autonoetic.agents.store import PostgresAgentStore, RunEnd, ToolCallRecord
from autonoetic.agents.tools import TOOL_NAME, ToolCall, ToolRegistry, ToolResult
from autonoetic.clock import Clock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import GoalRow, PlanProposalRow, User
from autonoetic.goals import milestones as goal_milestones
from autonoetic.llm_gateway.errors import GatewayError
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.config import default_config as planning_config
from autonoetic.plans import store
from autonoetic.plans.config import PlanAgentConfig
from autonoetic.plans.config import default_config as agent_config_file
from autonoetic.plans.decompose import PROMPT_ID, PROMPT_VERSION, GoalBrief, MilestoneModel
from autonoetic.plans.tools import (
    DRAFT_PLAN,
    READ_CALENDAR,
    READ_COMMITMENTS,
    build_request,
    planning_tools,
)
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.runs.record import RunSpec

ROLE = AgentRole.PLANNING
WORKFLOW = role_spec(ROLE).workflow
DECISION = "PLAN_DECISION"
PLAN_NAMESPACE = uuid.UUID("5d0b8e3a-91f4-5c2e-a7d6-3b1e9f0c4a28")

Outcome = Literal["proposed", "no_plan", "partial", "failed"]


class PlanState(TypedDict):
    """The graph's state: IDs, codes and counters only (no source text)."""

    user_id: str
    run_id: str
    trigger: str
    mode: str
    generated_at: str
    subject_ids: list[str]
    counters: dict[str, Any]
    tools: list[dict[str, Any]]
    outcome: NotRequired[str]
    reason: NotRequired[str | None]
    plan_id: NotRequired[str | None]
    sessions: NotRequired[int]
    milestone_ids: NotRequired[list[str]]
    milestones_rejected: NotRequired[int]
    decisions: NotRequired[int]
    closed: NotRequired[bool]


@dataclass(frozen=True)
class PlanRun:
    """What one call to the agent left: the run, its status and the plan, if any."""

    run_id: UUID
    status: str  # paused | succeeded | partial | abstained | failed
    termination_reason: str | None
    plan_id: UUID | None
    milestone_ids: tuple[UUID, ...] = ()


def plan_id_for(run_id: UUID) -> UUID:
    """The plan a run proposes: one per run, so a re-run node stores it once."""
    return uuid.uuid5(PLAN_NAMESPACE, str(run_id))


def run_mode_for(trigger: PlanTrigger) -> RunMode:
    """ "Plan my week" is interactive; every other trigger runs in the background."""
    return RunMode.INTERACTIVE if trigger is PlanTrigger.USER_REQUEST else RunMode.BACKGROUND


class PlanningAgent:
    """Starts, resumes and ends Planning Agent runs. Holds nothing between calls: a new
    instance (a restarted worker) continues any run from its checkpoints."""

    def __init__(
        self,
        engine: Engine,
        clock: Clock,
        *,
        model: MilestoneModel | None = None,
        config: PlanAgentConfig | None = None,
        engine_config: PlanningConfig | None = None,
        registry: ToolRegistry | None = None,
    ) -> None:
        self._engine = engine
        self._clock = clock
        self._model = model
        self._config = config or agent_config_file()
        self._engine_config = engine_config or planning_config()
        self._store = PostgresAgentStore(engine)
        self.policy = AgentPolicyEnforcer(registry or ToolRegistry(planning_tools()), engine)

    # --- configuration --------------------------------------------------------------------------

    def config_for(self, mode: RunMode) -> tuple[str, dict[str, Any]]:
        return agent_config(
            ROLE,
            mode,
            {
                "planning_agent": self._config.content,
                "planning_engine": self._engine_config.version,
                "prompt": {PROMPT_ID: PROMPT_VERSION},
                "decomposition": self._model is not None,
            },
        )

    def _graph(self, user_id: UUID) -> Any:
        graph = StateGraph(PlanState)
        graph.add_node("propose", self._propose)
        graph.add_node("milestones", self._milestones)
        graph.add_node("await_decision", self._await_decision)
        graph.add_edge(START, "propose")
        graph.add_conditional_edges(
            "propose",
            lambda s: "milestones" if s.get("outcome") == "proposed" else END,
            ["milestones", END],
        )
        graph.add_conditional_edges(
            "milestones",
            lambda s: (
                # A limit reached while proposing milestones ends the run: the plan stays
                # proposed for the user, who decides it through the API as usual.
                "await_decision"
                if s.get("outcome") == "proposed"
                and s.get("sessions", 0) > 0
                and not s.get("reason")
                else END
            ),
            ["await_decision", END],
        )
        graph.add_conditional_edges(
            "await_decision",
            lambda s: END if s.get("closed") else "await_decision",
            ["await_decision", END],
        )
        return graph.compile(checkpointer=AgentCheckpointSaver(self._engine, user_id, self._clock))

    @staticmethod
    def _thread(run_id: UUID) -> dict[str, Any]:
        return {"configurable": {"thread_id": str(run_id)}, "recursion_limit": 10_000}

    # --- public ---------------------------------------------------------------------------------

    def start(
        self,
        user_id: UUID,
        *,
        trigger: PlanTrigger,
        mode: RunMode | None = None,
        subject_ids: Sequence[UUID] = (),
    ) -> PlanRun:
        """Start a planning run for the user and run it to its first interrupt or its end."""
        mode = mode or run_mode_for(trigger)
        now = self._clock.now()
        run_id = uuid7(now)
        version, content = self.config_for(mode)
        with tenant_transaction(self._engine, user_id) as session:
            user = session.get(User, user_id)
            if user is None:
                raise RunNotResumableError("RUN_NOT_FOUND")
            auth = AuthContext(user_id, run_id, DataClass(user.data_class))
            ctx = inject_context(
                PolicyEnforcer(session, auth),
                run_id=run_id,
                role=ROLE,
                mode=mode,
                purpose=SourcePurpose.PLANNING,
                config_version=version,
            )
        self._store.start(
            RunSpec(
                run_id=run_id,
                user_id=user_id,
                workflow=WORKFLOW,
                trigger="user" if trigger is PlanTrigger.USER_REQUEST else "system",
                config_version=version,
                config=content,
                limits=ctx.limits.as_dict(),
                role=ROLE.value,
                mode=mode.value,
                run_context=ctx.as_record(),
            ),
            now,
        )
        state: PlanState = {
            "user_id": str(user_id),
            "run_id": str(run_id),
            "trigger": trigger.value,
            "mode": mode.value,
            "generated_at": now.isoformat(),
            "subject_ids": [str(s) for s in subject_ids],
            "counters": Counters().as_dict(),
            "tools": [],
        }
        return self._run(user_id, run_id, state)

    def resume(self, user_id: UUID, run_id: UUID, *, decided: UUID | None = None) -> PlanRun:
        """Continue a paused run: after the user decided a session (``decided``), after a
        plan expired or was superseded, or after a worker restart. A new instance of this class
        resumes exactly as the one that started the run would have."""
        stored = self._store.load(user_id, run_id)
        if stored is None or stored.workflow != WORKFLOW:
            raise RunNotResumableError("RUN_NOT_FOUND")
        if stored.status not in ("running", "paused"):
            raise RunNotResumableError("RUN_FINISHED")
        graph = self._graph(user_id)
        snapshot = graph.get_state(self._thread(run_id))
        if not snapshot.next:
            raise RunNotResumableError("NO_CHECKPOINT")
        self._store.set_status(user_id, run_id, "running")
        resume = {"kind": "decided" if decided else "check", "session_id": str(decided or "")}
        command: Command[Any] | None = Command(resume=resume) if snapshot.interrupts else None
        return self._run(user_id, run_id, command, graph=graph)

    def close(self, user_id: UUID, run_id: UUID) -> PlanRun | None:
        """Resume a paused run so it ends if its plan closed (expired or superseded)."""
        try:
            return self.resume(user_id, run_id)
        except RunNotResumableError:
            return None

    # --- running --------------------------------------------------------------------------------

    def _run(
        self, user_id: UUID, run_id: UUID, inputs: Any, *, graph: Any | None = None
    ) -> PlanRun:
        graph = graph or self._graph(user_id)
        # Every checkpoint is stored before the next node runs, so a worker that dies resumes
        # from the last finished node.
        result = graph.invoke(inputs, self._thread(run_id), durability="sync")
        state: Mapping[str, Any] = result
        plan_id = UUID(state["plan_id"]) if state.get("plan_id") else None
        milestones = tuple(UUID(m) for m in state.get("milestone_ids", []))
        if state.get("__interrupt__"):
            self._store.set_status(user_id, run_id, "paused")
            return PlanRun(run_id, "paused", None, plan_id, milestones)
        status, reason = self._final(user_id, state)
        self._finish(user_id, run_id, state, status, reason)
        return PlanRun(run_id, status, reason, plan_id, milestones)

    def _final(self, user_id: UUID, state: Mapping[str, Any]) -> tuple[str, str | None]:
        outcome = state.get("outcome")
        reason = state.get("reason")
        if outcome == "failed":
            return "failed", reason or "FAILED"
        if outcome == "no_plan":
            return "abstained", reason or "NO_ACTIVE_GOAL"
        if outcome == "partial":
            return ("partial" if state.get("plan_id") else "abstained"), reason
        plan_status = None
        if state.get("plan_id"):
            with tenant_transaction(self._engine, user_id) as session:
                row = session.get(PlanProposalRow, UUID(state["plan_id"]))
                plan_status = row.status if row is not None else None
        if plan_status == PlanStatus.EXPIRED.value:
            return "partial", "CONFIRMATION_EXPIRED"
        if plan_status == PlanStatus.SUPERSEDED.value:
            return "partial", "PLAN_SUPERSEDED"
        if plan_status is None:
            return "partial", "PLAN_REMOVED"
        # A limit reached while proposing milestones leaves the plan standing: partial.
        return ("partial", reason) if reason else ("succeeded", None)

    def _finish(
        self,
        user_id: UUID,
        run_id: UUID,
        state: Mapping[str, Any],
        status: str,
        reason: str | None,
    ) -> None:
        counters = dict(state.get("counters") or Counters().as_dict())
        trace = {
            "role": ROLE.value,
            "mode": state.get("mode"),
            "trigger": state.get("trigger"),
            "termination_reason": reason,
            "tools": list(state.get("tools", [])),
            "plan_id": state.get("plan_id"),
            "sessions": int(state.get("sessions", 0)),
            "milestone_ids": list(state.get("milestone_ids", [])),
            "milestones_rejected": int(state.get("milestones_rejected", 0)),
            "decisions": int(state.get("decisions", 0)),
        }
        self._store.finish(
            user_id,
            run_id,
            RunEnd(
                status=status,
                termination_reason=reason,
                steps=[{"name": t["tool"], "step": t["step"]} for t in state.get("tools", [])],
                counters=counters,
                trace=trace,
                latency_ms=round(float(counters.get("active_s", 0.0)) * 1000, 3),
                at=self._clock.now(),
            ),
        )

    # --- helpers for the nodes ------------------------------------------------------------------

    def _context(self, state: PlanState) -> RunContext:
        """The context stored when the run started, its sources narrowed to what is eligible
        now (they never widen)."""
        user_id, run_id = UUID(state["user_id"]), UUID(state["run_id"])
        stored = self._store.load(user_id, run_id)
        if stored is None or stored.run_context is None or stored.role is None:
            raise RunNotResumableError("RUN_NOT_FOUND")
        ctx = RunContext.from_record(
            run_id=run_id,
            user_id=user_id,
            role=stored.role,
            mode=stored.mode or state["mode"],
            workflow=stored.workflow,
            config_version=stored.config_version,
            record=stored.run_context,
        )
        eligible = self._store.eligible_sources(user_id, ctx.data_class, ctx.purpose)
        if eligible is None:
            raise SourceNotAllowed("product-use consent is not active")
        return replace(ctx, allowed_source_ids=ctx.allowed_source_ids & eligible)

    def _budget(self, state: PlanState) -> RunBudget:
        mode = RunMode(state["mode"])
        return RunBudget(LIMITS[mode], Counters.from_dict(state["counters"]), self._clock)

    def call_tool(
        self,
        ctx: RunContext,
        budget: RunBudget,
        name: str,
        args: Mapping[str, Any],
        log: list[dict[str, Any]],
    ) -> ToolResult:
        """One tool call through the policy gate, as one step (REQ-4.22-09, -10)."""
        budget.take_step()
        step = budget.counters.steps
        try:
            tool, sources = self.policy.authorize_tool(ctx, ROLE, name, args)
            with self.policy.tool_session(ctx, sources) as session:
                result = tool.fn(
                    ToolCall(
                        ctx=ctx,
                        session=session,
                        args=MappingProxyType(dict(args)),
                        source_ids=sources,
                        charge_model_call=budget.take_model_call,
                    )
                )
        except LimitReachedError:
            raise
        except GuardrailError as refused:
            self._record(ctx, step, name, refused.outcome, refused.reason_code)
            raise
        except Exception as error:
            self._record(ctx, step, name, "failed", ToolFailedError.reason_code)
            raise ToolFailedError(name) from error
        self._record(ctx, step, name, "ok", None)
        log.append({"step": step, "role": ROLE.value, "tool": name})
        budget.check_clock()
        return result

    def _record(
        self, ctx: RunContext, step: int, tool: str, outcome: str, reason: str | None
    ) -> None:
        self._store.record_call(
            ToolCallRecord(
                run_id=ctx.run_id,
                user_id=ctx.user_id,
                step=step,
                role=ROLE.value,
                tool=tool if TOOL_NAME.match(tool) else "invalid_tool",
                outcome=outcome,
                reason_code=reason,
                at=self._clock.now(),
            )
        )

    @staticmethod
    def _ended(budget: RunBudget, log: list[dict[str, Any]], **update: Any) -> dict[str, Any]:
        budget.sync_clock()
        return {"counters": budget.counters.as_dict(), "tools": log, **update}

    # --- nodes ----------------------------------------------------------------------------------

    def _propose(self, state: PlanState) -> dict[str, Any]:
        budget = self._budget(state)
        log = list(state.get("tools", []))
        now = datetime.fromisoformat(state["generated_at"])
        run_id = UUID(state["run_id"])
        user_id = UUID(state["user_id"])
        try:
            ctx = self._context(state)
            goals = self.call_tool(ctx, budget, READ_COMMITMENTS, {}, log).data["goals"]
            lookahead = now + self._engine_config.max_lookahead
            calendar = self.call_tool(
                ctx, budget, READ_CALENDAR, {"start": now, "end": lookahead}, log
            ).data
            request = build_request(
                now=now,
                horizon_end=now + self._config.horizon,
                goals=goals,
                calendar=dict(calendar),
            )
            drafted = self.call_tool(
                ctx,
                budget,
                DRAFT_PLAN,
                {
                    "request": request,
                    "config": self._engine_config,
                    "proposal_id": plan_id_for(run_id),
                    "trigger": state["trigger"],
                },
                log,
            ).data
        except LimitReachedError as limit:
            return self._ended(budget, log, outcome="partial", reason=limit.reason_code)
        except GuardrailError as refused:
            return self._ended(budget, log, outcome="failed", reason=refused.reason_code)
        except ToolFailedError:
            return self._ended(budget, log, outcome="partial", reason="TOOL_FAILED")
        proposal: PlanProposal | None = drafted["proposal"]
        if proposal is None:
            return self._ended(budget, log, outcome="no_plan", reason="NO_ACTIVE_GOAL")
        if drafted["violations"]:
            # Never stored: REQ-4.13-08 says "never", and the checker found a break.
            return self._ended(budget, log, outcome="failed", reason="HARD_CONSTRAINT_VIOLATION")
        if drafted["runner_up_violations"] and proposal.runner_up is not None:
            proposal = PlanProposal.model_validate(
                {**proposal.model_dump(mode="json"), "runner_up": None}
            )
        window_end = now + self._config.free_within
        basis = [(b.start, b.end) for b in calendar["busy"] if b.start < window_end]
        mode = RunMode(state["mode"])
        with tenant_transaction(self._engine, user_id) as session:
            row, superseded = store.store_proposal(
                session,
                user_id=user_id,
                proposal=proposal,
                mode=mode.value,
                expires_at=now + self._config.lifetime[mode],
                busy_basis=basis,
                now=self._clock.now(),
            )
            old_runs = [p.agent_run_id for p in superseded]
        for old in old_runs:
            self._close_superseded(user_id, old)
        return self._ended(
            budget,
            log,
            outcome="proposed",
            reason=None,
            plan_id=str(row.id),
            sessions=len(proposal.sessions),
        )

    def _close_superseded(self, user_id: UUID, run_id: UUID) -> None:
        """End the run of a plan a newer one superseded (its plan is closed)."""
        stored = self._store.load(user_id, run_id)
        if stored is None or stored.status not in ("running", "paused"):
            return
        self._store.finish(
            user_id,
            run_id,
            RunEnd(
                status="partial",
                termination_reason="PLAN_SUPERSEDED",
                steps=[],
                counters={},
                trace={"role": ROLE.value, "termination_reason": "PLAN_SUPERSEDED"},
                latency_ms=0.0,
                at=self._clock.now(),
            ),
        )

    def _milestones(self, state: PlanState) -> dict[str, Any]:
        if self._model is None or self._config.max_goals_per_run == 0:
            return {"milestone_ids": [], "milestones_rejected": 0}
        budget = self._budget(state)
        log = list(state.get("tools", []))
        now = datetime.fromisoformat(state["generated_at"])
        made: list[str] = list(state.get("milestone_ids", []))
        rejected = int(state.get("milestones_rejected", 0))
        try:
            ctx = self._context(state)
            goals = self.call_tool(ctx, budget, READ_COMMITMENTS, {}, log).data["goals"]
        except LimitReachedError as limit:
            return self._ended(budget, log, reason=limit.reason_code, milestone_ids=made)
        except (GuardrailError, ToolFailedError):
            return self._ended(budget, log, milestone_ids=made)
        wanted = [UUID(s) for s in state.get("subject_ids", [])]
        bare = [
            g
            for g in goals
            if g.status is GoalStatus.ACTIVE
            and all(m.status is MilestoneStatus.OBSOLETE for m in g.milestones)
        ]
        bare.sort(key=lambda g: (g.goal_id not in wanted, str(g.goal_id)))
        user_id = UUID(state["user_id"])
        reason: str | None = None
        for goal in bare[: self._config.max_goals_per_run]:
            brief = self._brief(user_id, goal.goal_id, now)
            if brief is None:
                continue
            try:
                budget.take_step()
                budget.take_model_call()
                result = self._model.decompose(ctx, brief, self._config.max_milestones)
                for _ in range(result.model_calls - 1):
                    budget.take_model_call()
                budget.check_clock()
            except LimitReachedError as limit:
                reason = limit.reason_code
                break
            except (GatewayError, ValueError):
                continue  # this goal gets no proposal this time; the next run asks again
            if not result.drafts:
                continue
            with tenant_transaction(self._engine, user_id) as session:
                added = goal_milestones.propose(
                    session, goal_id=goal.goal_id, drafts=result.drafts, now=self._clock.now()
                )
                made += [str(m.id) for m in added.created]
                rejected += len(added.rejected) + result.dropped
        update = self._ended(budget, log, milestone_ids=made, milestones_rejected=rejected)
        if reason is not None:
            update["reason"] = reason  # the plan stands; the run ends partial at the end
        return update

    def _brief(self, user_id: UUID, goal_id: UUID, now: datetime) -> GoalBrief | None:
        with tenant_transaction(self._engine, user_id) as session:
            goal = session.get(GoalRow, goal_id)
            user = session.get(User, user_id)
            if goal is None or goal.status != GoalStatus.ACTIVE.value or user is None:
                return None
            return GoalBrief(
                goal_id=goal.id,
                title=goal.title,
                description=goal.description,
                target_date=goal.target_date,
                today=now.astimezone(ZoneInfo(user.timezone)).date(),
            )

    def _await_decision(self, state: PlanState) -> dict[str, Any]:
        answer = interrupt({"code": DECISION, "plan_id": state.get("plan_id")})
        decisions = int(state.get("decisions", 0))
        if isinstance(answer, dict) and answer.get("kind") == "decided":
            decisions += 1
        user_id = UUID(state["user_id"])
        plan_id = UUID(str(state.get("plan_id")))
        with tenant_transaction(self._engine, user_id) as session:
            row = session.get(PlanProposalRow, plan_id)
            if row is not None and store.expired(row, self._clock.now()):
                store.expire(session, store.locked_plan(session, plan_id), self._clock.now())
            closed = row is None or row.status != store.OPEN_PLAN
        return {"decisions": decisions, "closed": closed}
