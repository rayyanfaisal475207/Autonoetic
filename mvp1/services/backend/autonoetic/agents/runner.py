"""The bounded agent loop (REQ-4.22-08 to REQ-4.22-12).

A run alternates two nodes, each one step:

* ``decide``: one model call returns an :class:`AgentAction`; it is checkpointed as the pending
  action before anything acts on it;
* ``act``: the pending action runs. A tool call is its own step, through the policy gate; a
  delegation pushes a role (counted against the memory or planning delegation limit, with fresh
  retrieval rounds), ``return`` pops it, ``confirm`` pauses the run for the user, ``finish``
  ends it with the claims whose evidence the run actually found.

A checkpoint is saved after every node, so a worker that dies mid-run resumes from the last
completed node: a decision already made is not asked for again, and a tool call that was cut
off runs again (safe: tools are read-only). Two workers can't both resume one run: the second
checkpoint with the same ``seq`` is refused by ``UNIQUE (run_id, seq)``.

How a run ends:

| End | Status | Answer |
|---|---|---|
| ``finish`` | ``succeeded`` (``abstained`` if no claim is grounded) | grounded claims |
| a limit (``*_LIMIT``) | ``partial`` (``abstained`` if nothing found) | what was found, disclosed |
| a model failure or an invalid action | ``partial`` / ``abstained`` | the same |
| a tool failure (``TOOL_FAILED``) | ``partial`` / ``abstained`` | the same |
| a guardrail violation | ``failed`` | none: the run is stopped and the refusal recorded |
| ``confirm`` | ``paused`` | none yet; :meth:`AgentRunner.resume` continues it |
"""

import copy
import time
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from autonoetic.agents.context import RunContext
from autonoetic.agents.errors import (
    GuardrailError,
    LimitReachedError,
    RunNotResumableError,
    SourceNotAllowed,
)
from autonoetic.agents.limits import Counters, RunBudget
from autonoetic.agents.planner import AgentAction, Planner
from autonoetic.agents.policy import AgentPolicyEnforcer
from autonoetic.agents.roles import RETRIEVAL_TOOLS, AgentRole, role_spec
from autonoetic.agents.store import AgentStore, Checkpoint, RunEnd, ToolCallRecord
from autonoetic.agents.tools import TOOL_NAME, Finding, ToolCall
from autonoetic.clock import Clock
from autonoetic.llm_gateway.errors import GatewayError
from autonoetic.runs.config import config_version
from autonoetic.runs.record import RunSpec

# reason code: (what the disclosure calls the limit, the unit)
LIMIT_LABELS = {
    "STEP_LIMIT": ("step limit", "steps"),
    "MODEL_CALL_LIMIT": ("model call limit", "model calls"),
    "WALL_CLOCK_LIMIT": ("time limit", "seconds"),
    "MEMORY_DELEGATION_LIMIT": ("memory delegation limit", "memory delegations"),
    "RETRIEVAL_ROUND_LIMIT": ("retrieval limit", "retrieval rounds in one delegation"),
    "PLANNING_DELEGATION_LIMIT": ("planning delegation limit", "planning delegations"),
}


class InvalidActionError(Exception):
    reason_code = "INVALID_ACTION"


class ToolFailedError(Exception):
    reason_code = "TOOL_FAILED"


@dataclass
class Frame:
    role: AgentRole
    retrieval_rounds: int = 0


@dataclass
class AgentState:
    """Everything a run needs to continue, saved in every checkpoint."""

    task: dict[str, Any]
    frames: list[Frame]
    findings: list[Finding] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    pending_confirmation: str | None = None

    @classmethod
    def initial(cls, role: AgentRole, task: Mapping[str, Any]) -> "AgentState":
        return cls(task=copy.deepcopy(dict(task)), frames=[Frame(role)])

    @property
    def role(self) -> AgentRole:
        return self.frames[-1].role

    @property
    def evidence_ids(self) -> set[UUID]:
        return {e for f in self.findings for e in f.evidence_ids}

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": copy.deepcopy(self.task),
            "frames": [
                {"role": f.role.value, "retrieval_rounds": f.retrieval_rounds} for f in self.frames
            ],
            "findings": [f.as_dict() for f in self.findings],
            "observations": copy.deepcopy(self.observations),
            "steps": copy.deepcopy(self.steps),
            "pending_action": copy.deepcopy(self.pending_action),
            "pending_confirmation": self.pending_confirmation,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentState":
        return cls(
            task=copy.deepcopy(data["task"]),
            frames=[
                Frame(AgentRole(f["role"]), int(f["retrieval_rounds"])) for f in data["frames"]
            ],
            findings=[Finding.from_dict(f) for f in data["findings"]],
            observations=copy.deepcopy(data["observations"]),
            steps=copy.deepcopy(data["steps"]),
            pending_action=copy.deepcopy(data.get("pending_action")),
            pending_confirmation=data.get("pending_confirmation"),
        )


@dataclass(frozen=True, slots=True)
class RunResult:
    run_id: UUID
    status: str  # succeeded | partial | abstained | failed | paused
    termination_reason: str | None
    claims: tuple[Finding, ...]
    disclosure: str | None
    limits_used: dict[str, Any]
    pending_confirmation: str | None = None


@dataclass
class _Run:
    ctx: RunContext
    state: AgentState
    budget: RunBudget
    seq: int

    @property
    def counters(self) -> Counters:
        return self.budget.counters


class AgentRunner:
    def __init__(
        self,
        *,
        store: AgentStore,
        policy: AgentPolicyEnforcer,
        planner: Planner,
        clock: Clock,
    ) -> None:
        self._store = store
        self._policy = policy
        self._planner = planner
        self._clock = clock

    # --- public ---------------------------------------------------------------------------------

    def start(
        self,
        ctx: RunContext,
        task: Mapping[str, Any],
        *,
        config: Mapping[str, Any],
        trigger: str = "user",
    ) -> RunResult:
        """Start a run. ``config`` is the content :func:`agent_config` returned with
        ``ctx.config_version``; it is registered once, so the version can be reproduced."""
        if config_version(ctx.workflow, dict(config))[0] != ctx.config_version:
            raise ValueError("config does not match the run context's configuration version")
        if role_spec(ctx.role).workflow != ctx.workflow:
            raise ValueError("the role is not the one its workflow names")
        self._store.start(
            RunSpec(
                run_id=ctx.run_id,
                user_id=ctx.user_id,
                workflow=ctx.workflow,
                trigger=trigger,
                config_version=ctx.config_version,
                config=dict(config),
                limits=ctx.limits.as_dict(),
                role=ctx.role.value,
                mode=ctx.mode.value,
                run_context=ctx.as_record(),
            ),
            self._clock.now(),
        )
        run = _Run(ctx, AgentState.initial(ctx.role, task), self._budget(ctx, Counters()), 0)
        self._save(run, "decide")
        return self._loop(run)

    def resume(self, user_id: UUID, run_id: UUID, *, confirmed: bool | None = None) -> RunResult:
        """Continue a run from its latest checkpoint: after a crash or restart, or after the
        user answered a confirmation (``confirmed``). The context is the one stored when the
        run started; its allowed sources can only narrow (to what is eligible now), and
        findings from a source no longer allowed are dropped."""
        stored = self._store.load(user_id, run_id)
        if stored is None or stored.role is None or stored.mode is None:
            raise RunNotResumableError("RUN_NOT_FOUND")
        if stored.run_context is None:
            raise RunNotResumableError("RUN_NOT_FOUND")
        if stored.status not in ("running", "paused"):
            raise RunNotResumableError("RUN_FINISHED")
        checkpoint = self._store.latest(user_id, run_id)
        if checkpoint is None:
            raise RunNotResumableError("NO_CHECKPOINT")
        ctx = RunContext.from_record(
            run_id=stored.run_id,
            user_id=stored.user_id,
            role=stored.role,
            mode=stored.mode,
            workflow=stored.workflow,
            config_version=stored.config_version,
            record=stored.run_context,
        )
        state = AgentState.from_dict(checkpoint.state)
        run = _Run(ctx, state, self._budget(ctx, Counters.from_dict(checkpoint.counters)), 0)
        run.seq = checkpoint.seq

        eligible = self._store.eligible_sources(user_id, ctx.data_class, ctx.purpose)
        if eligible is None:
            reason = "CONSENT_NOT_ACTIVE"
            return self._end(run, "failed", reason, (), _stopped(reason))
        allowed = ctx.allowed_source_ids & eligible
        run.ctx = replace(ctx, allowed_source_ids=allowed)
        state.findings = [f for f in state.findings if set(f.source_ids) <= allowed]

        if checkpoint.interrupt is not None:
            if confirmed is None:
                return self._paused(run, checkpoint.interrupt)
            state.observations.append(
                {
                    "step": run.counters.steps,
                    "role": state.role.value,
                    "kind": "confirmation",
                    "code": checkpoint.interrupt,
                    "granted": confirmed,
                }
            )
            state.pending_confirmation = None
            self._store.set_status(user_id, run_id, "running")
            run.seq += 1
            self._save(run, "decide")
        return self._loop(run)

    def view(self, ctx: RunContext, state: AgentState, counters: Counters) -> dict[str, Any]:
        """What the planner is shown for its next decision."""
        spec = role_spec(state.role)
        return {
            "task": state.task,
            "role": state.role.value,
            "depth": len(state.frames),
            "allowed_tools": sorted(spec.tools & self._policy.tools.names),
            "may_delegate_to": sorted(r.value for r in spec.delegates_to),
            "observations": state.observations[-20:],
            "untrusted_findings": [
                {"evidence_ids": [str(e) for e in f.evidence_ids], "text": f.text}
                for f in state.findings
            ],
            "used": counters.as_dict(),
            "limits": ctx.limits.as_dict(),
        }

    # --- the loop -------------------------------------------------------------------------------

    def _budget(self, ctx: RunContext, counters: Counters) -> RunBudget:
        return RunBudget(ctx.limits, counters, self._clock)

    def _loop(self, run: _Run) -> RunResult:
        try:
            while True:
                if run.state.pending_action is None:
                    self._decide(run)
                    run.seq += 1
                    self._save(run, "act")
                action = AgentAction.model_validate(run.state.pending_action)
                result = self._act(run, action)
                if result is not None:
                    return result
                run.state.pending_action = None
                run.seq += 1
                self._save(run, "decide")
        except LimitReachedError as limit:
            return self._end_partial(run, limit.reason_code, _limit_note(run.ctx, limit))
        except GuardrailError as refused:
            reason = refused.reason_code
            return self._end(run, "failed", reason, (), _stopped(reason))
        except (InvalidActionError, ToolFailedError) as error:
            return self._end_partial(run, error.reason_code, "the run could not continue")
        except (GatewayError, ValidationError):
            return self._end_partial(run, "MODEL_FAILED", "the model could not be used")

    def _decide(self, run: _Run) -> None:
        started = time.perf_counter()
        run.budget.take_decision()
        decision = self._planner.decide(run.ctx, self.view(run.ctx, run.state, run.counters))
        run.counters.tokens_in += decision.tokens_in
        run.counters.tokens_out += decision.tokens_out
        run.state.pending_action = decision.action.model_dump(mode="json")
        run.state.steps.append({"name": "decide", "ms": _ms(started)})
        run.budget.check_clock()

    def _act(self, run: _Run, action: AgentAction) -> RunResult | None:
        state = run.state
        if action.kind == "finish":
            return self._finish(run, action)
        if action.kind == "confirm":
            if action.confirmation is None:
                raise InvalidActionError("confirm without a confirmation code")
            state.pending_action = None
            state.pending_confirmation = action.confirmation
            run.seq += 1
            self._save(run, "interrupt", interrupt=action.confirmation)
            self._store.set_status(run.ctx.user_id, run.ctx.run_id, "paused")
            return self._paused(run, action.confirmation)
        if action.kind == "delegate":
            self._delegate(run, action.role or "")
        elif action.kind == "return":
            if len(state.frames) == 1:
                raise InvalidActionError("return with nothing to return to")
            left = state.frames.pop()
            state.observations.append(
                {"step": run.counters.steps, "role": left.role.value, "kind": "return"}
            )
        else:
            self._tool(run, action)
        return None

    def _delegate(self, run: _Run, target: str) -> None:
        state = run.state
        role = state.role
        step = run.counters.steps
        try:
            to = self._policy.authorize_delegation(role, target)
        except GuardrailError as violation:
            self._record(run, step, role, f"delegate_{target}", violation)
            raise
        run.budget.take_delegation(to)
        self._record(run, step, role, f"delegate_{to.value}", None)
        state.frames.append(Frame(to))
        state.observations.append(
            {"step": step, "role": role.value, "kind": "delegate", "to": to.value}
        )

    def _tool(self, run: _Run, action: AgentAction) -> None:
        ctx, state, budget = run.ctx, run.state, run.budget
        started = time.perf_counter()
        budget.take_step()
        step = run.counters.steps
        role = state.role
        name = action.tool or ""
        try:
            tool, sources = self._policy.authorize_tool(ctx, role, name, action.args)
            if name in RETRIEVAL_TOOLS:
                frame = state.frames[-1]
                budget.take_retrieval_round(frame.retrieval_rounds)
                frame.retrieval_rounds += 1
            with self._policy.tool_session(ctx, sources) as session:
                result = tool.fn(
                    ToolCall(
                        ctx=ctx,
                        session=session,
                        args=MappingProxyType(copy.deepcopy(action.args)),
                        source_ids=sources,
                        charge_model_call=budget.take_model_call,
                    )
                )
                if any(not set(f.source_ids) <= sources for f in result.findings):
                    raise SourceNotAllowed("a finding came from a source the call could not read")
        except LimitReachedError:
            raise
        except GuardrailError as violation:
            self._record(run, step, role, name, violation)
            raise
        except Exception as error:
            self._record(run, step, role, name, ToolFailedError())
            raise ToolFailedError(name) from error
        self._record(run, step, role, name, None)
        state.findings.extend(result.findings)
        state.observations.append(
            {
                "step": step,
                "role": role.value,
                "kind": "tool",
                "tool": name,
                "findings": len(result.findings),
            }
        )
        state.steps.append({"name": "tool", "tool": name, "ms": _ms(started)})
        budget.check_clock()

    # --- ends -----------------------------------------------------------------------------------

    def _finish(self, run: _Run, action: AgentAction) -> RunResult:
        seen = run.state.evidence_ids
        kept: list[Finding] = []
        for claim in action.claims:
            cited = set(claim.evidence_ids)
            if not cited or not cited <= seen:
                continue  # no fact without evidence the run found (REQ-4.22-11)
            sources = sorted(
                {s for f in run.state.findings if cited & set(f.evidence_ids) for s in f.source_ids}
            )
            kept.append(Finding(claim.text, tuple(claim.evidence_ids), tuple(sources)))
        dropped = len(action.claims) - len(kept)
        if not kept:
            reason = "NO_GROUNDED_CLAIMS" if action.claims else "NO_ANSWER"
            note = (
                "No answer: none of the claims was backed by evidence this run found."
                if action.claims
                else "No answer: the agent found nothing to answer with."
            )
            return self._end(run, "abstained", reason, (), note, dropped=dropped)
        left_out = (
            f"{dropped} claim(s) without evidence from this run were left out." if dropped else None
        )
        return self._end(run, "succeeded", None, tuple(kept), left_out, dropped=dropped)

    def _end_partial(self, run: _Run, reason: str, why: str) -> RunResult:
        claims = tuple(dict.fromkeys(run.state.findings))
        if claims:
            note = f"Partial answer: {why}. It covers only what was found before the run stopped."
            return self._end(run, "partial", reason, claims, note)
        return self._end(run, "abstained", reason, (), f"No answer: {why} before any evidence.")

    def _end(
        self,
        run: _Run,
        status: str,
        reason: str | None,
        claims: tuple[Finding, ...],
        disclosure: str | None,
        *,
        dropped: int = 0,
    ) -> RunResult:
        run.budget.sync_clock()
        counters = run.counters.as_dict()
        observations = run.state.observations
        trace = {
            "role": run.ctx.role.value,
            "mode": run.ctx.mode.value,
            "termination_reason": reason,
            "tools": [
                {"step": o["step"], "role": o["role"], "tool": o["tool"]}
                for o in observations
                if o["kind"] == "tool"
            ],
            "delegations": [
                {"step": o["step"], "to": o["to"]} for o in observations if o["kind"] == "delegate"
            ],
            "evidence_ids": sorted({str(e) for c in claims for e in c.evidence_ids}),
            "dropped_claims": dropped,
        }
        self._store.finish(
            run.ctx.user_id,
            run.ctx.run_id,
            RunEnd(
                status=status,
                termination_reason=reason,
                steps=run.state.steps,
                counters=counters,
                trace=trace,
                latency_ms=round(run.counters.active_s * 1000, 3),
                at=self._clock.now(),
            ),
        )
        return RunResult(run.ctx.run_id, status, reason, claims, disclosure, counters)

    def _paused(self, run: _Run, code: str) -> RunResult:
        return RunResult(
            run.ctx.run_id,
            "paused",
            None,
            (),
            None,
            run.counters.as_dict(),
            pending_confirmation=code,
        )

    # --- records --------------------------------------------------------------------------------

    def _save(self, run: _Run, node: str, *, interrupt: str | None = None) -> None:
        run.budget.sync_clock()
        self._store.put(
            Checkpoint(
                run_id=run.ctx.run_id,
                user_id=run.ctx.user_id,
                seq=run.seq,
                node=node,
                state=run.state.to_dict(),
                counters=run.counters.as_dict(),
                interrupt=interrupt,
                created_at=self._clock.now(),
            )
        )

    def _record(
        self,
        run: _Run,
        step: int,
        role: AgentRole,
        tool: str,
        refusal: GuardrailError | ToolFailedError | None,
    ) -> None:
        if refusal is None:
            outcome, reason = "ok", None
        elif isinstance(refusal, ToolFailedError):
            outcome, reason = "failed", refusal.reason_code
        else:
            outcome, reason = refusal.outcome, refusal.reason_code
        self._store.record_call(
            ToolCallRecord(
                run_id=run.ctx.run_id,
                user_id=run.ctx.user_id,
                step=step,
                role=role.value,
                tool=tool if TOOL_NAME.match(tool) else "invalid_tool",
                outcome=outcome,
                reason_code=reason,
                at=self._clock.now(),
            )
        )


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


def _limit_note(ctx: RunContext, limit: LimitReachedError) -> str:
    label, unit = LIMIT_LABELS.get(limit.reason_code, ("limit", ""))
    return f"the run reached its {label} ({limit.cap:g} {unit}, {ctx.mode.value})"


def _stopped(reason: str) -> str:
    return f"Stopped: the run was refused ({reason}) and gives no answer."
