import { describe, expect, it } from "vitest";

import { describeError, FeedbackNotSavedError, sendFeedback } from "@/lib/api";
import { mockApi } from "@/test/render";

const FB = "0194d6a8-0000-7000-8000-000000000001";
const FACT = "0194d6a8-0000-7000-8000-0000000000f1";
const base = { id: FB, target_type: "fact", target_id: FACT, feedback_type: "confirm", result: {}, replayed: false };
const NO_WAIT = [0, 0, 0];

describe("saving feedback (REQ-4.17-07)", () => {
  it("waits while the event is pending and returns it once applied", async () => {
    const statuses = ["pending", "applied"];
    const calls = mockApi({
      "POST /api/v1/feedback": { status: 202, body: { ...base, handler_status: "pending" } },
      [`GET /api/v1/feedback/${FB}`]: () => ({ status: 200, body: { ...base, handler_status: statuses.shift() } }),
    });
    const out = await sendFeedback({ target_type: "fact", target_id: FACT, feedback_type: "confirm" }, NO_WAIT);
    expect(out.handler_status).toBe("applied");
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      "POST /api/v1/feedback",
      `GET /api/v1/feedback/${FB}`,
      `GET /api/v1/feedback/${FB}`,
    ]);
  });

  it("shows an error when it is dead-lettered, and trying again retries the same event", async () => {
    let status = "pending";
    const calls = mockApi({
      "POST /api/v1/feedback": { status: 202, body: { ...base, handler_status: "pending" } },
      [`GET /api/v1/feedback/${FB}`]: () => ({ status: 200, body: { ...base, handler_status: status } }),
      [`POST /api/v1/feedback/${FB}/retry`]: { status: 200, body: { ...base, handler_status: "applied" } },
    });
    const body = { target_type: "fact" as const, target_id: FACT, feedback_type: "save" as const };
    status = "dead";
    const failed = await sendFeedback(body, NO_WAIT).catch((e: unknown) => e);
    expect(failed).toBeInstanceOf(FeedbackNotSavedError);
    expect(describeError(failed)).toBe("Your feedback couldn't be saved. Try again.");
    const retried = await sendFeedback(body, NO_WAIT);
    expect(retried.handler_status).toBe("applied");
    // The retry reused the dead event: no second POST /feedback.
    expect(calls.filter((c) => c.path === "/api/v1/feedback")).toHaveLength(1);
    expect(calls.some((c) => c.path === `/api/v1/feedback/${FB}/retry`)).toBe(true);
  });

  it("a refusal is an ordinary API error", async () => {
    mockApi({
      "POST /api/v1/feedback": {
        status: 404,
        body: { status: 404, code: "not_found", title: "Not Found", detail: "no such fact" },
      },
    });
    const failed = await sendFeedback({ target_type: "fact", target_id: FACT, feedback_type: "delete" }, NO_WAIT).catch(
      (e: unknown) => e,
    );
    expect(describeError(failed)).toBe("No such fact."); // a server fragment reads as a sentence
  });
});
