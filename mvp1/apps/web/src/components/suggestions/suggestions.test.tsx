import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Suggestion } from "@/lib/api";
import { noCardText, statusText } from "@/lib/suggestions";
import { mockApi, renderWithQuery } from "@/test/render";

import { SuggestionCard } from "./suggestion-card";
import { SuggestionsView } from "./suggestions-view";

const ID = "5a000000-0000-4000-8000-000000000001";
const REF = "0c1d1e1f-0000-4000-8000-000000000002";

function suggestion(overrides: Partial<Suggestion> = {}): Suggestion {
  return {
    id: ID,
    rule: "meeting_prep_due",
    title: "Prepare for “FYP proposal review” (tomorrow 14:00)",
    body: "“FYP proposal.txt” looks related to this event.",
    why_now: "Why now: it starts in 22 h.",
    action_label: "Open the document",
    action_href: "/documents?item=d1",
    status: "shown",
    status_reason: null,
    score: 0.81,
    components: {},
    requested: false,
    due_at: "2026-01-06T09:00:00Z",
    delivered_at: "2026-01-05T11:00:00Z",
    snoozed_until: null,
    citations: [
      { label: "FYP proposal review", evidence_kind: "calendar_event", evidence_ref: REF },
      { label: "FYP proposal.txt", evidence_kind: "chunk", evidence_ref: "c2" },
    ],
    action_affordance: null,
    delivery_band: null,
    as_question: false,
    why: {
      score: 0.81,
      components: [
        { name: "relevance", label: "Relevance", weight: 0.2, value: 1, contribution: 0.2, evidence: [] },
        { name: "evidence", label: "Evidence", weight: 0.25, value: 0.6, contribution: 0.15, evidence: [] },
      ],
      need_confidence: null,
      timing_confidence: null,
      duplicate_risk: null,
      action_safety_confidence: null,
      delivery_band: null,
    },
    why_not: null,
    ...overrides,
  };
}

const applied = (feedback: string) => ({
  status: 200,
  body: { id: "fb", target_type: "suggestion", target_id: ID, feedback_type: feedback, handler_status: "applied", result: {}, replayed: false },
});

describe("SuggestionCard", () => {
  it("shows why now, a numbered chip per citation and records 'Not now'", async () => {
    const calls = mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: suggestion(), reason: "shown" } },
      "POST /api/v1/feedback": applied("snooze"),
    });
    renderWithQuery(<SuggestionCard />);
    const card = await screen.findByRole("region", { name: /Prepare for “FYP proposal review”/ });
    expect(within(card).getByText("Why now: it starts in 22 h.")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Citation 1: FYP proposal review" })).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Citation 2: FYP proposal.txt" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Open the document" })).toHaveAttribute("href", "/documents?item=d1");
    expect(within(card).getByText("Mostly: Relevance, Evidence.")).toBeInTheDocument();

    await userEvent.setup().click(within(card).getByRole("button", { name: "Not now" }));
    expect(await within(card).findByRole("status")).toHaveTextContent("not now");
    const sent = calls.find((c) => c.path === "/api/v1/feedback")!;
    expect(sent.body).toEqual({ target_type: "suggestion", target_id: ID, feedback_type: "snooze" });
    expect(sent.idempotencyKey).toBeTruthy();
  });

  it("asks why before 'Don't suggest this', and records trust separately", async () => {
    const calls = mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: suggestion(), reason: "shown" } },
      "POST /api/v1/feedback": (call) => applied((call.body as { feedback_type: string }).feedback_type),
    });
    renderWithQuery(<SuggestionCard />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Yes" }));
    expect(await screen.findByText("Thanks, noted: convincing.")).toBeInTheDocument();

    const dismiss = screen.getByRole("button", { name: "Don't suggest this" });
    expect(dismiss).toHaveAttribute("aria-expanded", "false");
    await user.click(dismiss);
    const why = screen.getByRole("group", { name: "Why not?" });
    await user.click(within(why).getByRole("button", { name: "Too many suggestions" }));
    expect(await screen.findByText("Okay, this won't be suggested again.")).toBeInTheDocument();
    const bodies = calls.filter((c) => c.method === "POST").map((c) => c.body);
    expect(bodies).toEqual([
      { target_type: "suggestion", target_id: ID, feedback_type: "convincing" },
      { target_type: "suggestion", target_id: ID, feedback_type: "dismiss", reason: "too_many" },
    ]);
  });

  it("undoes a convincing rating within ten minutes and says what is left", async () => {
    const calls = mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: suggestion(), reason: "shown" } },
      "POST /api/v1/feedback": {
        status: 200,
        body: { ...applied("not_convincing").body, id: "fb-1", undo_until: "2999-01-01T00:00:00Z" },
      },
      "POST /api/v1/feedback/fb-1/undo": {
        status: 200,
        body: {
          id: "u-1", target_type: "suggestion", target_id: ID, feedback_type: "undo", handler_status: "applied",
          result: { undone_id: "fb-1", restored: null, explanation_type: "suggestion", trust_changed: true, trust: 0.5 },
          replayed: false,
        },
      },
    });
    renderWithQuery(<SuggestionCard />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "No" }));
    expect(await screen.findByText("Thanks, noted: not convincing.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo your rating of this suggestion" }));
    expect(await screen.findByText("Undone. You haven't rated this suggestion.")).toHaveAttribute("role", "status");
    expect(screen.getByRole("button", { name: "No" })).toBeInTheDocument();
    expect(calls.map((c) => `${c.method} ${c.path}`)).toContain("POST /api/v1/feedback/fb-1/undo");
  });

  it("offers no undo after ten minutes and shows the API's refusal", async () => {
    mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: suggestion(), reason: "shown" } },
      "POST /api/v1/feedback": (call) => ({
        status: 200,
        body: {
          ...applied("convincing").body,
          id: (call.body as { feedback_type: string }).feedback_type === "convincing" ? "late" : "fb",
          undo_until: (call.body as { feedback_type: string }).feedback_type === "convincing" ? "2000-01-01T00:00:00Z" : null,
        },
      }),
    });
    renderWithQuery(<SuggestionCard />);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Yes" }));
    expect(await screen.findByText("Thanks, noted: convincing.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Undo/ })).not.toBeInTheDocument();
  });

  it("says why an undo was refused", async () => {
    mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: suggestion(), reason: "shown" } },
      "POST /api/v1/feedback": {
        status: 200,
        body: { ...applied("convincing").body, id: "fb-2", undo_until: "2999-01-01T00:00:00Z" },
      },
      "POST /api/v1/feedback/fb-2/undo": {
        status: 409,
        body: {
          type: "urn:autonoetic:problem:conflict", title: "Conflict", status: 409, code: "conflict", retryable: false,
          detail: "this rating can no longer be undone: undo is available for 10 minutes",
        },
      },
    });
    renderWithQuery(<SuggestionCard />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Yes" }));
    await user.click(await screen.findByRole("button", { name: "Undo your rating of this suggestion" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("this rating can no longer be undone");
    expect(screen.getByText("Thanks, noted: convincing.")).toBeInTheDocument();
  });

  it("is silent on Home when there is no card, and says why on the Suggestions page", async () => {
    mockApi({ "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: null, reason: "conflict" } } });
    const { container } = renderWithQuery(<SuggestionCard />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    renderWithQuery(<SuggestionCard explainEmpty />);
    expect(await screen.findByText(/Your sources disagree about what's due/)).toHaveAttribute("role", "status");
  });
});

describe("SuggestionsView", () => {
  it("suggests now, lowers the mode and lists history with withdrawn cards redacted", async () => {
    const calls = mockApi({
      "GET /api/v1/suggestions/current": { status: 200, body: { suggestion: null, reason: "nothing_due" } },
      "POST /api/v1/suggestions/suggest-now": { status: 200, body: { suggestion: suggestion({ requested: true }), reason: "shown" } },
      "POST /api/v1/suggestions/fewer": { status: 200, body: { notification_mode: "minimal" } },
      "GET /api/v1/profile": { status: 200, body: { notification_mode: "balanced" } },
      "GET /api/v1/suggestions": {
        status: 200,
        body: [
          suggestion({ id: "s2", status: "withdrawn", status_reason: "evidence_deleted", title: "Withdrawn suggestion",
            body: "A source it cited was deleted.", citations: [] }),
        ],
      },
    });
    renderWithQuery(<SuggestionsView />);
    expect(await screen.findByText("Nothing needs your attention right now.")).toBeInTheDocument();
    const history = screen.getByRole("region", { name: "History" });
    expect(await within(history).findByText("Withdrawn suggestion")).toBeInTheDocument();
    expect(within(history).getByText(/A source it cited was deleted/)).toBeInTheDocument();
    expect(await screen.findByText(/Mode: Balanced/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Suggest now" }));
    expect(await screen.findByRole("region", { name: /Prepare for/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Fewer suggestions" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/v1/suggestions/fewer")).toBe(true));
    expect(calls.filter((c) => c.method === "POST").every((c) => c.idempotencyKey)).toBe(true);
  });
});

describe("suggestion words", () => {
  it("names every reason and status without relying on colour", () => {
    expect(noCardText("budget")).toBe("You've already had this session's suggestion.");
    expect(noCardText("off")).toMatch(/Settings/);
    expect(noCardText("timing")).toMatch(/later/);
    expect(statusText({ status: "withdrawn", status_reason: "evidence_deleted" })).toEqual({ text: "Withdrawn", tone: "warning" });
  });
});
