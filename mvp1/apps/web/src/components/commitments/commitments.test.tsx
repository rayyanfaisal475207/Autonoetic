import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { CommitmentView } from "@/lib/api";
import { dueText, ownerChoices, ownerText, statusEvidenceText } from "@/lib/commitments";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";

import { CommitmentsView } from "./commitments-view";

const ME = { id: "e1000000-0000-4000-8000-000000000009", name: "I", entity_type: "person", is_self: true };
const SARA = { id: "e1000000-0000-4000-8000-000000000001", name: "Sara Ahmed", entity_type: "person", is_self: false };
const ALI = { id: "e1000000-0000-4000-8000-000000000002", name: "Ali Khan", entity_type: "person", is_self: false };
const QUOTE = "c2000000-0000-4000-8000-000000000001";
const CHARTER = "c2000000-0000-4000-8000-000000000002";
const ROOM = "c2000000-0000-4000-8000-000000000003";

function evidence(quote: string, title: string, role = "supports") {
  return { evidence_id: `ev-${quote.length}`, document_id: "d1", document_title: title, quote, role, version_no: 1 };
}

function commitment(overrides: Partial<CommitmentView> = {}): CommitmentView {
  return {
    id: QUOTE,
    description: "Send the vendor quote",
    state: "awaiting_others",
    owner: SARA,
    owner_confidence: 0.92,
    owner_confirmed: false,
    uncertain: false,
    counterparty: ME,
    due_at: null,
    due_date: "2026-12-17",
    due_precision: "date",
    due_confirmed: false,
    status: "open",
    confirmation: "proposed",
    reminders: false,
    owner_choices: [ME, SARA],
    evidence: [evidence("Sara will send the vendor quote by Thursday", "vendor.eml")],
    row_version: 1,
    ...overrides,
  };
}

const unclear = commitment({
  id: CHARTER,
  description: "Share the revised charter",
  state: "owner_unclear",
  owner: null,
  owner_confidence: 0.4,
  uncertain: true,
  due_date: "2026-12-14",
  owner_choices: [ME, ALI],
  evidence: [evidence("I'll get the charter over before the review", "review notes.txt")],
});

const room = commitment({
  id: ROOM,
  description: "Book the demo room",
  state: "mine",
  owner: ME,
  due_date: null,
  due_precision: "none",
  owner_choices: [ME],
  evidence: [evidence("I will book the demo room", "notes.txt")],
});

describe("CommitmentsView", () => {
  it("shows each commitment with its quote, owner and state, and is accessible", async () => {
    mockApi({ "GET /api/v1/commitments": { status: 200, body: [commitment(), unclear, room] } });
    renderWithQuery(<CommitmentsView />);
    const list = await screen.findByRole("list", { name: "Commitments" });
    const quote = within(list).getByRole("article", { name: "Send the vendor quote" });
    expect(within(quote).getByText("Sara Ahmed · due Thu 17 Dec 2026")).toBeInTheDocument();
    expect(within(quote).getByText(/Sara will send the vendor quote by Thursday/)).toBeInTheDocument();
    expect(within(quote).getByText("Owner: Sara Ahmed (from vendor.eml)")).toBeInTheDocument();
    expect(within(quote).getByText("Awaiting others")).toBeInTheDocument();
    expect(within(quote).getByText(/Autonoetic never contacts Sara Ahmed and sends no reminder/)).toBeInTheDocument();
    expect(within(quote).queryByRole("button", { name: "Confirm owner" })).toBeNull();

    const charter = within(list).getByRole("article", { name: "Share the revised charter" });
    expect(within(charter).getByText("Owner unclear · due Mon 14 Dec 2026")).toBeInTheDocument();
    const question = within(charter).getByRole("group", { name: "Who owns this?" });
    expect(within(question).getAllByRole("radio").map((r) => r.parentElement?.textContent)).toEqual([
      "Me",
      "Ali Khan",
      "Someone else",
    ]);
    // Nothing is assigned until the user picks: the button waits for a choice.
    expect(within(charter).getByRole("button", { name: "Confirm owner" })).toBeDisabled();
    expect(within(charter).queryByRole("button", { name: "Mark done" })).toBeNull();

    const book = within(list).getByRole("article", { name: "Book the demo room" });
    expect(within(book).getByText("You · no date")).toBeInTheDocument();
    expect(within(book).getByRole("button", { name: "Add a due date" })).toBeInTheDocument();
    expect(within(book).getByRole("button", { name: "Mark done" })).toBeInTheDocument();
    await expectAccessible();
  });

  it("confirms an unclear owner only when the user picks one, sending the version it read", async () => {
    const calls = mockApi({
      "GET /api/v1/commitments": { status: 200, body: [unclear] },
      [`POST /api/v1/commitments/${CHARTER}/confirm`]: {
        status: 200,
        body: { ...unclear, state: "awaiting_others", owner: ALI, owner_confirmed: true, uncertain: false },
      },
    });
    renderWithQuery(<CommitmentsView />);
    const user = userEvent.setup();
    const charter = await screen.findByRole("article", { name: "Share the revised charter" });
    await user.click(within(charter).getByRole("radio", { name: "Ali Khan" }));
    await user.click(within(charter).getByRole("button", { name: "Confirm owner" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved: Share the revised charter is awaited from Ali Khan.");
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({ owner_entity_id: ALI.id });
    expect(post.headers.get("if-match")).toBe('"1"');
    expect(post.idempotencyKey).toBeTruthy();
  });

  it("records Me, Not mine, a due date and done through the API", async () => {
    const calls = mockApi({
      "GET /api/v1/commitments": { status: 200, body: [unclear, room] },
      [`POST /api/v1/commitments/${CHARTER}/confirm`]: {
        status: 200,
        body: { ...unclear, state: "mine", owner: ME, owner_confirmed: true, uncertain: false },
      },
      [`POST /api/v1/commitments/${ROOM}/confirm`]: {
        status: 200,
        body: { ...room, due_date: "2026-12-18", due_confirmed: true, owner_confirmed: true },
      },
      [`PATCH /api/v1/commitments/${ROOM}`]: { status: 200, body: { ...room, status: "done" } },
    });
    renderWithQuery(<CommitmentsView />);
    const user = userEvent.setup();
    const charter = await screen.findByRole("article", { name: "Share the revised charter" });
    await user.click(within(charter).getByRole("radio", { name: "Me" }));
    await user.click(within(charter).getByRole("button", { name: "Confirm owner" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved: Share the revised charter is yours.");

    const book = screen.getByRole("article", { name: "Book the demo room" });
    await user.click(within(book).getByRole("button", { name: "Add a due date" }));
    await user.type(within(book).getByLabelText("Due date"), "Friday 18 December 2026");
    await user.click(within(book).getByRole("button", { name: "Save date" }));
    expect(await screen.findByText(/Book the demo room is yours, due Fri 18 Dec 2026/)).toBeInTheDocument();
    await user.click(within(book).getByRole("button", { name: "Mark done" }));
    expect(await screen.findByText("Marked done: Book the demo room.")).toBeInTheDocument();

    expect(calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.path, c.body])).toEqual([
      ["POST", `/api/v1/commitments/${CHARTER}/confirm`, { owner_is_me: true }],
      ["POST", `/api/v1/commitments/${ROOM}/confirm`, { owner_is_me: true, due: "Friday 18 December 2026" }],
      ["PATCH", `/api/v1/commitments/${ROOM}`, { status: "done" }],
    ]);
  });

  it("says Not mine without naming anyone, and shows a refused confirmation", async () => {
    const calls = mockApi({
      "GET /api/v1/commitments": { status: 200, body: [unclear] },
      [`POST /api/v1/commitments/${CHARTER}/not-mine`]: {
        status: 200,
        body: { ...unclear, state: "not_mine", confirmation: "confirmed" },
      },
    });
    const { unmount } = renderWithQuery(<CommitmentsView />);
    const user = userEvent.setup();
    const charter = await screen.findByRole("article", { name: "Share the revised charter" });
    await user.click(within(charter).getByRole("button", { name: "Not mine" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Noted: Share the revised charter isn't yours.");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({});
    unmount();

    mockApi({
      "GET /api/v1/commitments": { status: 200, body: [unclear] },
      [`POST /api/v1/commitments/${CHARTER}/confirm`]: {
        status: 412,
        body: { status: 412, code: "precondition_failed", detail: "This commitment changed. Reload and try again." },
      },
    });
    renderWithQuery(<CommitmentsView />);
    const again = await screen.findByRole("article", { name: "Share the revised charter" });
    await user.click(within(again).getByRole("radio", { name: "Me" }));
    await user.click(within(again).getByRole("button", { name: "Confirm owner" }));
    expect(await within(again).findByRole("alert")).toHaveTextContent("This commitment changed.");
  });

  it("labels the workflow a demonstration, links a goal and deletes (MVP3 M3-18)", async () => {
    const GOAL = "a3000000-0000-4000-8000-000000000001";
    const calls = mockApi({
      "GET /api/v1/commitments": { status: 200, body: [room] },
      "GET /api/v1/goals": {
        status: 200,
        body: [{ goal: { goal_id: GOAL, title: "Run the demo", status: "active" } }],
      },
      [`PUT /api/v1/commitments/${ROOM}/links`]: { status: 200, body: { ...room, goal_id: GOAL, row_version: 2 } },
      [`DELETE /api/v1/commitments/${ROOM}`]: { status: 204 },
    });
    renderWithQuery(<CommitmentsView />);
    const user = userEvent.setup();
    expect(await screen.findByText("Demonstration workflow: commitment tracking.")).toBeInTheDocument();
    const book = await screen.findByRole("article", { name: "Book the demo room" });
    await user.selectOptions(await within(book).findByLabelText("Goal"), "Run the demo");
    expect(await screen.findByRole("status")).toBeInTheDocument();
    await user.click(within(book).getByRole("button", { name: "Delete: Book the demo room" }));
    expect(await screen.findByText("Deleted: Book the demo room.")).toBeInTheDocument();
    const writes = calls.filter((c) => c.method !== "GET");
    expect(writes.map((c) => [c.method, c.path])).toEqual([
      ["PUT", `/api/v1/commitments/${ROOM}/links`],
      ["DELETE", `/api/v1/commitments/${ROOM}`],
    ]);
    expect(writes[0]!.body).toEqual({ goal_id: GOAL, project_entity_id: null, task_id: null });
    expect(writes[1]!.headers.get("if-match")).toBe('"1"');
  });

  it("says what a closed status rests on", async () => {
    mockApi({
      "GET /api/v1/commitments": {
        status: 200,
        body: [{ ...room, status: "done", status_set_by: "evidence", status_evidence: "task_completed" }],
      },
    });
    renderWithQuery(<CommitmentsView />);
    expect(await screen.findByText("Done because its linked task was completed.")).toBeInTheDocument();
    expect(statusEvidenceText({ status: "done", status_evidence: "reply_sent" })).toBe(
      "Done because you replied in that email thread.",
    );
    expect(statusEvidenceText({ status: "cancelled", status_evidence: "user_mark" })).toBe("You cancelled it.");
    expect(statusEvidenceText({ status: "open", status_evidence: null })).toBeNull();
  });

  it("filters by whose and status", async () => {
    const calls = mockApi({ "GET /api/v1/commitments": { status: 200, body: [] } });
    renderWithQuery(<CommitmentsView />);
    expect(await screen.findByText("No commitments here.")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Whose"), "owner_unclear");
    await user.selectOptions(screen.getByLabelText("Status"), "done");
    await screen.findByText("No commitments here.");
    const queries = calls.map((c) => c.path);
    expect(queries.length).toBeGreaterThanOrEqual(3);
  });
});

describe("commitment text", () => {
  it("words owners and dates", () => {
    expect(ownerText(commitment({ owner_confirmed: true }))).toBe("Sara Ahmed (you confirmed)");
    expect(ownerText(unclear)).toBe("Owner unclear");
    expect(ownerText(commitment({ state: "not_mine", owner: null }))).toBe("Not yours; owner unknown");
    expect(dueText({ due_at: "2026-12-17T12:00:00Z", due_date: null }, "UTC")).toBe("due Thu 17 Dec 2026, 12:00");
    expect(dueText({ due_at: null, due_date: null })).toBe("no date");
    expect(ownerChoices(unclear).map((c) => c.label)).toEqual(["Me", "Ali Khan"]);
  });
});
