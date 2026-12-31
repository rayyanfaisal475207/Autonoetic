/**
 * Synthetic MVP 3 data (ADR 004: the user Ayesha, a thesis goal and an HCI project) shared by the
 * unit tests and the Playwright specs. Shapes are the generated API types; nothing here is real.
 * No path aliases, so Playwright can import it from e2e/.
 */
import type { components } from "@autonoetic/api-client";

type S = components["schemas"];

export const GOAL_ID = "9a000000-0000-4000-8000-000000000001";
export const GOAL2_ID = "9a000000-0000-4000-8000-000000000002";
export const DRAFT_ID = "9a000000-0000-4000-8000-000000000003";
export const M1 = "9b000000-0000-4000-8000-000000000001";
export const M2 = "9b000000-0000-4000-8000-000000000002";
export const M3 = "9b000000-0000-4000-8000-000000000003";
export const DOC_ID = "01a20f95-16ab-76b2-9180-bb2be96a17e1";
export const EV1 = "9c000000-0000-4000-8000-000000000001";
export const PROPOSAL_ID = "9d000000-0000-4000-8000-000000000001";
export const CHECKPOINT_ID = "9e000000-0000-4000-8000-000000000001";
export const PLAN_ID = "9f000000-0000-4000-8000-000000000001";
export const S1 = "9f100000-0000-4000-8000-000000000001";
export const S2 = "9f100000-0000-4000-8000-000000000002";
export const OBS1 = "a1000000-0000-4000-8000-000000000001";
export const OBS2 = "a1000000-0000-4000-8000-000000000002";
export const SUPP1 = "a2000000-0000-4000-8000-000000000001";
export const SUGG1 = "5a000000-0000-4000-8000-000000000001";
export const NOTE1 = "6b000000-0000-4000-8000-000000000001";
export const NOTE2 = "6b000000-0000-4000-8000-000000000002";
export const CHUNK = "0c1d1e1f-0000-4000-8000-000000000001";

const AT = "2027-03-01T08:00:00Z";

export function goal(overrides: Partial<S["Goal"]> = {}): S["Goal"] {
  return {
    goal_id: GOAL_ID,
    title: "Finish thesis chapter 3",
    completion_condition: "Chapter 3 is submitted to my supervisor",
    completion_condition_confirmed: true,
    status: "active",
    origin: "user",
    priority: "normal",
    goal_type: "one_off",
    target_date: "2099-03-15",
    created_at: AT,
    updated_at: AT,
    row_version: 3,
    evidence_ids: [EV1],
    ...overrides,
  };
}

export function milestone(overrides: Partial<S["GoalMilestone"]> = {}, overdue = false): S["MilestoneOut"] {
  return {
    overdue,
    milestone: {
      milestone_id: M1,
      goal_id: GOAL_ID,
      title: "Revise section 3.2",
      order_index: 0,
      status: "planned",
      due: "2099-03-04",
      estimate_hours: 3,
      completion_condition: "Supervisor comments answered",
      depends_on: [],
      row_version: 1,
      ...overrides,
    },
  };
}

export const EVIDENCE: S["EvidenceOut"] = {
  evidence_id: EV1,
  document_id: DOC_ID,
  document_title: "Thesis plan.pdf",
  quote: "Chapter 3 must reach the supervisor by 15 March.",
  role: "supports",
  version_no: 2,
};

export function detail(overrides: Partial<S["GoalDetailOut"]> = {}): S["GoalDetailOut"] {
  return {
    goal: goal(),
    milestones: [
      milestone({ milestone_id: M1, status: "done", status_actor: "user", order_index: 0, title: "Outline agreed" }),
      milestone({ milestone_id: M2, order_index: 1 }),
      milestone({ milestone_id: M3, order_index: 2, status: "proposed", title: "Results section", estimate_hours: 4, depends_on: [M2] }),
    ],
    milestones_done: 1,
    milestones_total: 3,
    milestones_overdue: 0,
    overdue: false,
    evidence: [EVIDENCE],
    history: [
      { id: "h2", event: "target_changed", actor: "user", at: "2027-02-20T09:10:00Z", before: { target_date: "2099-03-12" }, after: { target_date: "2099-03-15" }, milestone_id: null },
      { id: "h1", event: "condition_confirmed", actor: "user", at: "2027-02-10T21:40:00Z", before: null, after: { completion_condition: "Chapter 3 is submitted" }, milestone_id: null },
    ],
    ...overrides,
  };
}

export function summary(g: S["Goal"], overrides: Partial<S["GoalSummaryOut"]> = {}): S["GoalSummaryOut"] {
  return { goal: g, milestones_done: 1, milestones_total: 3, milestones_overdue: 0, overdue: false, ...overrides };
}

export const PROPOSAL: S["GoalProposalOut"] = {
  proposal_id: PROPOSAL_ID,
  title: "Present the poster",
  description: null,
  target_date: "2099-03-28",
  confidence: 0.8,
  created_at: AT,
  evidence: { ...EVIDENCE, evidence_id: "9c000000-0000-4000-8000-000000000009", document_title: "Poster guidelines.pdf", quote: "Posters are presented on 28 March." },
};

export const CHECKPOINT: S["CheckpointOut"] = {
  goal_title: "Finish thesis chapter 3",
  milestone_title: "Revise section 3.2",
  checkpoint: {
    checkpoint_id: CHECKPOINT_ID,
    goal_id: GOAL_ID,
    milestone_id: M2,
    trigger: "session_end",
    planned_for: "2027-03-01T16:30:00Z",
    status: "pending",
    session_id: S1,
  },
};

function session(overrides: Partial<S["PlanSession"]> = {}): S["PlanSession"] {
  return {
    session_id: S1,
    goal_id: GOAL_ID,
    milestone_id: M2,
    start: "2099-03-01T15:00:00Z",
    end: "2099-03-01T16:30:00Z",
    reason_codes: ["DEADLINE_FIRST", "FREE_SLOT"],
    evidence_ids: [EV1],
    observation_ids: [OBS1],
    status: "proposed",
    decision: null,
    ...overrides,
  };
}

export function plan(overrides: Partial<S["PlanProposal"]> = {}): S["PlanOut"] {
  return {
    expires_at: "2099-03-01T00:00:00Z",
    details: [
      { session_id: S1, goal_title: "Finish thesis chapter 3", milestone_title: "Revise section 3.2", calendar_draft_at: null,
        explanation: ["thesis is due first", "you are free then"] },
      { session_id: S2, goal_title: "Finish thesis chapter 3", milestone_title: "Results section", calendar_draft_at: null,
        explanation: ["needed before the due date"] },
    ],
    plan: {
      proposal_id: PLAN_ID,
      config_version: "planning-v1",
      generated_at: "2027-02-28T13:00:00Z",
      goals_considered: [GOAL_ID],
      horizon: ["2099-03-01T00:00:00Z", "2099-03-07T23:59:00Z"],
      trigger: "user_request",
      status: "proposed",
      sessions: [session(), session({ session_id: S2, milestone_id: M3, start: "2099-03-02T15:00:00Z", end: "2099-03-02T16:30:00Z", observation_ids: [] })],
      infeasible: [{ goal_id: GOAL_ID, milestone_id: M3, shortfall_hours: 2, options: ["extend", "reduce_scope", "defer_other"], evidence_ids: [EV1] }],
      conflicts: [{ kind: "goal_competition", goal_ids: [GOAL_ID, GOAL2_ID], evidence_ids: [EV1], shortfall_hours: 2, suggested_resolution: "defer_other" }],
      runner_up: { summary: "Afternoon sessions only", losing_factors: { preferred_time: 0.4 }, sessions: [] },
      assumptions: [{ text: "The estimate for Results section is your own.", evidence_ids: [] }],
      ...overrides,
    },
  };
}

export function observation(overrides: Partial<S["Observation"]> = {}, row: Partial<S["ObservationOut"]> = {}): S["ObservationOut"] {
  return {
    suppressed: false,
    suppression_id: null,
    usable_for_scheduling: true,
    subject_title: null,
    ...row,
    observation: {
      observation_id: OBS1,
      observation_type: "preferred_work_window",
      display_text: "Recent work activity is concentrated on weekdays between 20:00 and 23:00.",
      status: "active",
      confidence: 0.61,
      confidence_components: { support: 0.94, consistency: 0.75, recency: 0.87 },
      config_version: "behaviour-v1",
      distinct_periods: 3,
      support_count: 14,
      first_observed_at: "2027-02-02T00:00:00Z",
      last_reinforced_at: "2027-02-26T00:00:00Z",
      window_start: "2027-02-02T00:00:00Z",
      window_end: "2027-03-01T00:00:00Z",
      statement_template_id: "work_window_v1",
      ...overrides,
    },
  };
}

export const ONBOARDING: S["OnboardingOut"] = {
  status: "not_started",
  questions_version: "onboarding-v1",
  answered: [],
  skipped: [],
  updated_at: null,
  goal_ids: [],
  questions: [
    { id: "goal", type: "text", text: "What is one goal you want to reach in the next few months?", follows: null, options: [] },
    { id: "goal_date", type: "date", text: "When do you want to reach it?", follows: "goal", options: [] },
    { id: "goal_done_when", type: "text", text: "How will you know it is done?", follows: "goal", options: [] },
    { id: "second_goal", type: "text", text: "Is there another goal you are working towards?", follows: null, options: [] },
    {
      id: "work_times", type: "multi_choice", text: "When do you like to do focused work?", follows: null,
      options: [{ value: "morning", label: "Morning" }, { value: "afternoon", label: "Afternoon" }, { value: "evening", label: "Evening" }],
    },
    { id: "quiet_hours", type: "time_range", text: "When should Autonoetic never disturb you?", follows: null, options: [] },
    {
      id: "notification_mode", type: "choice", text: "How much should Autonoetic suggest on its own?", follows: null,
      options: [
        { value: "off", label: "Nothing" }, { value: "minimal", label: "Only what is urgent" },
        { value: "balanced", label: "A balanced amount" }, { value: "high", label: "As much as is useful" },
      ],
    },
  ],
};

export function suggestion(overrides: Partial<S["SuggestionOut"]> = {}): S["SuggestionOut"] {
  return {
    id: SUGG1,
    rule: "deadline_at_risk",
    title: "Thesis chapter 3: 5 h spare left",
    body: "9 h of work and 14 h free before 15 March.",
    why_now: "Why now: your supervisor moved the date 3 days earlier.",
    citations: [{ evidence_kind: "chunk", evidence_ref: CHUNK, label: "Thesis plan.pdf, page 2" }],
    status: "shown",
    status_reason: null,
    delivery_band: "high",
    delivered_at: AT,
    due_at: "2099-03-15T00:00:00Z",
    score: 0.82,
    components: { urgency: 0.9 },
    action_affordance: "accept_plan",
    action_href: "/plans",
    action_label: "Plan it",
    as_question: false,
    requested: false,
    snoozed_until: null,
    why: {
      score: 0.82,
      delivery_band: "high",
      need_confidence: 0.9,
      timing_confidence: 0.8,
      action_safety_confidence: 1,
      duplicate_risk: 0,
      components: [
        { name: "urgency", label: "Urgency", value: 0.9, weight: 0.3, contribution: 0.27, evidence: [] },
        { name: "evidence", label: "Evidence", value: 0.8, weight: 0.2, contribution: 0.16,
          evidence: [{ evidence_kind: "chunk", evidence_ref: CHUNK, label: "Thesis plan.pdf", info_type: "stated", markers: [] }] },
      ],
    },
    why_not: { title: "Ask for a check-in", candidate_type: "checkin", action_affordance: "none", score: 0.6, losing_factors: [{ factor: "urgency", difference: 0.3 }] },
    ...overrides,
  };
}

export function feedItem(overrides: Partial<S["NotificationOut"]> = {}): S["NotificationOut"] {
  return {
    id: NOTE1,
    kind: "suggestion",
    suggestion_id: SUGG1,
    need_type: "deadline_at_risk",
    topic_key: `deadline_at_risk:${GOAL_ID}`,
    title: "Thesis chapter 3: 5 h spare left",
    body: "9 h of work and 14 h free before 15 March.",
    status: "unread",
    created_at: new Date().toISOString(),
    read_at: null,
    items: [{ id: DOC_ID, title: "Thesis plan.pdf" }],
    interrupt: true,
    scheduled_for: null,
    ...overrides,
  };
}

export const CHECKIN_ITEM: S["NotificationOut"] = feedItem({
  id: NOTE2,
  kind: "goal_checkin",
  suggestion_id: null,
  need_type: "goal_checkin",
  topic_key: `goal:${GOAL2_ID}`,
  title: "Check in: HCI prototype",
  body: "No linked activity for 10 days, and 2 milestones are open.",
  interrupt: false,
  items: [],
});

export function scheduled(overrides: Partial<S["ScheduledOut"]> = {}): S["ScheduledOut"] {
  return {
    notification_id: "6c000000-0000-4000-8000-000000000001",
    suggestion_id: SUGG1,
    need_type: "deadline_at_risk",
    topic_key: "deadline_at_risk:x",
    channel: "in_app",
    status: "pending",
    interrupt: true,
    scheduled_for: "2099-03-02T09:00:00Z",
    created_at: AT,
    sent_at: null,
    cancelled_at: null,
    cancel_reason: null,
    failed_gate: null,
    ...overrides,
  };
}
