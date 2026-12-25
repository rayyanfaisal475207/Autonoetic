import { describe, expect, it } from "vitest";

import type { components } from "./index";

type Schemas = components["schemas"];

// The MVP 3 contracts (contracts 1.7.0, M3-00) reach the client as OpenAPI components before
// any route serves them. These objects are checked by `tsc` (npm run typecheck): a contract
// change that the regenerated client no longer fits fails the type check.

const ev = "0190f5c9-0000-7000-8000-000000000010";

const proposal: Schemas["PlanProposal"] = {
  schema_version: "1.0",
  proposal_id: "0190f5c9-0000-7000-8000-000000000040",
  status: "proposed",
  trigger: "user_request",
  horizon: ["2026-12-20T18:00:00Z", "2026-12-27T18:00:00Z"],
  goals_considered: ["0190f5c9-0000-7000-8000-000000000001"],
  sessions: [
    {
      session_id: "0190f5c9-0000-7000-8000-000000000041",
      goal_id: "0190f5c9-0000-7000-8000-000000000001",
      start: "2026-12-21T20:00:00Z",
      end: "2026-12-21T21:30:00Z",
      reason_codes: ["DEADLINE_RISK", "PREFERRED_WINDOW"],
      evidence_ids: [ev],
      status: "proposed",
    },
  ],
  infeasible: [
    {
      milestone_id: "0190f5c9-0000-7000-8000-000000000004",
      goal_id: "0190f5c9-0000-7000-8000-000000000001",
      shortfall_hours: 2.5,
      options: ["extend", "reduce_scope", "defer_other"],
    },
  ],
  runner_up: { summary: "Defer chapter 3", losing_factors: { impact: 0.4 } },
  generated_at: "2026-12-20T18:00:00Z",
  config_version: "cfg-1",
};

const timing: Schemas["TimingDecision"] = {
  schema_version: "1.0",
  decision_id: "0190f5c9-0000-7000-8000-000000000030",
  candidate_id: "0190f5c9-0000-7000-8000-000000000020",
  kind: "schedule_at",
  scheduled_for: "2026-12-21T19:30:00Z",
  timing_confidence: 0.25,
  components: { window_fit: 1, receptiveness_prior: 0.5, conflict_penalty: 0.5 },
  reason_codes: ["PREFERRED_WINDOW"],
  decided_at: "2026-12-20T18:00:00Z",
  config_version: "cfg-1",
};

const needTypes: Schemas["NeedType"][] = [
  "meeting_prep_due",
  "deadline_at_risk",
  "goal_stalled",
  "missing_milestone",
  "schedule_conflict",
  "commitment_due",
  "deadline_changed",
  "catchup_due",
  "contradiction_detected",
];

const task: Schemas["Task"] = {
  task_id: "0190f5c9-0000-7000-8000-000000000030",
  title: "Send draft",
  due: "2026-12-24",
  due_precision: "date",
  created_at: "2026-12-20T18:00:00Z",
  updated_at: "2026-12-20T18:00:00Z",
};

describe("MVP 3 contract types", () => {
  it("are in the generated client", () => {
    expect(proposal.sessions?.[0]?.evidence_ids).toEqual([ev]);
    expect(timing.kind).toBe("schedule_at");
    expect(needTypes).toHaveLength(9);
    expect(task.due_precision).toBe("date");
  });
});
