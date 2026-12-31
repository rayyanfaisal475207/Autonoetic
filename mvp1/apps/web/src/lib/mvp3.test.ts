import { describe, expect, it } from "vitest";

import { dueTone, isPast } from "@/lib/due";
import { goalsRestingOn, goalTab, historyText, hoursNeeded, statusActions } from "@/lib/goals";
import { bandBadge, cancelText, checkInGoal, parseCreated } from "@/lib/notifications";
import { correctionFor, inUse, observationState, preferenceText } from "@/lib/observations";
import { isOpen, runText, sessionsByDay } from "@/lib/plans";
import { detail, DOC_ID, EVIDENCE, goal, GOAL2_ID, milestone, observation, plan } from "@/test/mvp3-fixtures";

describe("goals", () => {
  it("lists drafts and changed goals as waiting, and closes the rest", () => {
    expect(goalTab("active")).toBe("active");
    expect(goalTab("draft")).toBe("waiting");
    expect(goalTab("changed")).toBe("waiting");
    expect(goalTab("abandoned")).toBe("closed");
    expect(goalTab("paused")).toBe("closed");
  });

  it("offers only the status changes a user may make", () => {
    expect(statusActions("active").map((a) => a.to)).toEqual(["paused", "completed", "changed", "abandoned"]);
    expect(statusActions("paused").map((a) => a.to)).toEqual(["active", "completed", "abandoned"]);
    expect(statusActions("draft")).toEqual([]);
    expect(statusActions("completed")).toEqual([]);
  });

  it("colours a due date by how near it is, and says overdue", () => {
    const now = new Date("2027-03-01T12:00:00Z").getTime();
    expect(dueTone("2027-03-02", false, now)).toBe("warning");
    expect(dueTone("2027-03-20", false, now)).toBe("neutral");
    expect(dueTone("2027-02-20", true, now)).toBe("bad");
    expect(dueTone(null, false, now)).toBe("neutral");
    // A closed item is never urgent; a date alone falls due at the end of that day.
    expect(dueTone("2027-02-20", true, now, false)).toBe("neutral");
    expect(isPast("2027-02-20", now)).toBe(true);
    expect(isPast(null, now)).toBe(false);
  });

  it("turns history into words with the old and new value of one field", () => {
    const t = historyText({ event: "target_changed", before: { target_date: "2099-03-12" }, after: { target_date: "2099-03-15" } });
    expect(t.title).toBe("Due date changed");
    expect(t.before).toContain("12");
    expect(t.after).toContain("15");
    expect(historyText({ event: "status_changed", before: { status: "active" }, after: { status: "paused" } })).toMatchObject({
      before: "Active",
      after: "Paused",
    });
    expect(historyText({ event: "checkin_answered", before: null, after: { option: "recommit", a: 1 } }).before).toBeNull();
  });

  it("adds the estimates of open milestones only", () => {
    expect(hoursNeeded(detail().milestones)).toBe(3); // done and proposed milestones don't count
    expect(hoursNeeded([milestone({ status: "in_progress", estimate_hours: 2 }), milestone({ estimate_hours: null })])).toBe(2);
  });

  it("finds goals that rest only on the document being deleted", () => {
    const found = detail({ goal: goal({ origin: "extraction_confirmed" }) });
    const own = detail({ goal: goal({ goal_id: GOAL2_ID, origin: "user" }) });
    const twoSources = detail({
      goal: goal({ goal_id: "x", origin: "extraction_confirmed" }),
      evidence: [EVIDENCE, { ...EVIDENCE, evidence_id: "e2", document_id: "other" }],
    });
    expect(goalsRestingOn(DOC_ID, [found, own, twoSources]).map((g) => g.goal.goal_id)).toEqual([found.goal.goal_id]);
    expect(goalsRestingOn("another-document", [found])).toEqual([]);
  });
});

describe("plans", () => {
  it("groups sessions by day in time order", () => {
    const days = sessionsByDay(plan().plan.sessions!);
    expect(days).toHaveLength(2);
    expect(days[0]!.sessions[0]!.session_id).toBe(plan().plan.sessions![0]!.session_id);
  });

  it("is open while proposed and before it expires", () => {
    const now = new Date("2098-01-01").getTime();
    expect(isOpen(plan(), now)).toBe(true);
    expect(isOpen(plan(), new Date("2100-01-01").getTime())).toBe(false);
    expect(isOpen(plan({ status: "accepted" }), now)).toBe(false);
  });

  it("says why a run made no plan", () => {
    expect(runText({ status: "abstained", termination_reason: "NO_ACTIVE_GOAL", plan: null })).toMatch(/confirm a goal/);
    expect(runText({ status: "failed", termination_reason: null, plan: null })).toMatch(/Try again/);
    expect(runText({ status: "paused", termination_reason: null, plan: plan() })).toBeNull();
  });
});

describe("observations", () => {
  it("names states with words and keeps stopped ones out of use", () => {
    expect(observationState(observation())).toEqual({ text: "Active", state: "current" });
    expect(observationState(observation({}, { suppressed: true }))).toEqual({ text: "Stopped", state: "excluded" });
    expect(inUse(observation({}, { suppressed: true }))).toBe(false);
    expect(observationState(observation({ status: "weakening" }))).toEqual({ text: "Getting weaker", state: "possible" });
  });

  it("asks for the right correction per type, and none where it cannot be corrected", () => {
    expect(correctionFor("preferred_work_window")?.kind).toBe("part_of_day");
    expect(correctionFor("task_completion_pattern")?.kind).toBe("lead_days");
    expect(correctionFor("project_inactivity")).toBeNull();
    expect(preferenceText({ value: { part_of_day: "morning" } })).toBe("You prefer mornings");
    expect(preferenceText({ value: { sessions_per_week: 3 } })).toBe("You prefer 3 sessions a week");
  });
});

describe("notifications", () => {
  it("reads a notification.created event", () => {
    expect(parseCreated('{"event":"notification.created","notification_id":"n1","kind":"suggestion","need_type":"x","interrupt":true}')).toEqual({
      id: "n1",
      interrupt: true,
    });
    expect(parseCreated('{"unread":2}')).toBeNull();
    expect(parseCreated("not json")).toBeNull();
  });

  it("names bands, cancellations and check-in goals", () => {
    expect(bandBadge("high")).toEqual({ text: "High priority", tone: "warning" });
    expect(bandBadge("silent")).toBeNull();
    expect(cancelText({ cancel_reason: "STATE_CHANGED", failed_gate: null })).toMatch(/changed/);
    expect(cancelText({ cancel_reason: "GATE_BUDGET", failed_gate: "budget" })).toMatch(/check/);
    expect(checkInGoal({ kind: "goal_checkin", topic_key: `goal:${GOAL2_ID}` })).toBe(GOAL2_ID);
    expect(checkInGoal({ kind: "suggestion", topic_key: `goal:${GOAL2_ID}` })).toBeNull();
  });
});
