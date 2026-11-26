import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChatMessage } from "@/lib/api";
import { mockApi, renderWithQuery } from "@/test/render";

import { ChatView } from "./chat-view";

const SESSION = { id: "s1", title: "When is the midterm?", created_at: "2026-11-27T08:00:00Z" };
const REF = "0c1d1e1f-0000-4000-8000-000000000001";

function answer(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: "m2",
    role: "assistant",
    content: "The midterm is on Saturday 14 March 2026.",
    condition: "C",
    status: "answered",
    grounding: "pass",
    reason_code: null,
    created_at: "2026-11-27T08:00:01Z",
    claims: ["The midterm is on Saturday 14 March 2026."],
    citations: [{ claim_index: 0, evidence_kind: "chunk", evidence_ref: REF, source_item_id: "doc1" }],
    trace: null,
    ...overrides,
  };
}

const question = { id: "m1", role: "user", content: "When is the midterm?", condition: null, status: null, grounding: null,
  reason_code: null, created_at: "2026-11-27T08:00:00Z", claims: [], citations: [], trace: null } as ChatMessage;

function stubStream(frames: object[]) {
  const body = frames.map((f) => `event: ${(f as { event: string }).event}\ndata: ${JSON.stringify(f)}\n\n`).join("");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } })));
}

afterEach(() => vi.unstubAllGlobals());

describe("ChatView", () => {
  it("streams an answer, then shows it with a citation chip and feedback", async () => {
    let messages: ChatMessage[] = [];
    const calls = mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": () => ({ status: 200, body: messages }),
      "POST /api/v1/feedback": { status: 200, body: { id: "f1", target_type: "message", target_id: "m2", feedback_type: "relevant", handler_status: "pending", result: {}, replayed: false } },
    });
    stubStream([
      { event: "run.started", run_id: "r1", workflow: "cross_source_qa" },
      { event: "run.status", stage: "retrieving" },
      { event: "answer.delta", text: "The midterm is on Saturday 14 March 2026. " },
      { event: "answer.citation", claim_index: 0, evidence_id: REF },
      { event: "answer.completed", message_id: "m2", grounding: "pass" },
    ]);
    renderWithQuery(<ChatView />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), "When is the midterm?");
    messages = [question, answer()];
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByRole("button", { name: "Citation 1: open the evidence" })).toBeInTheDocument();
    expect(screen.getByText("The midterm is on Saturday 14 March 2026.")).toBeInTheDocument();
    const sent = vi.mocked(fetch).mock.calls[0]!;
    expect(sent[0]).toBe("/api/v1/chat/sessions/s1/messages");
    expect(new Headers((sent[1] as RequestInit).headers).get("Idempotency-Key")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/v1/feedback")).toBe(true));
    const feedback = calls.find((c) => c.path === "/api/v1/feedback")!;
    expect(feedback.body).toEqual({ target_type: "message", target_id: "m2", feedback_type: "relevant" });
    expect(feedback.idempotencyKey).toBeTruthy();
  });

  it("shows an abstention as an answer style with the action that would help, and no chips", async () => {
    mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": {
        status: 200,
        body: [question, answer({ status: "abstained", reason_code: "no_relevant_evidence", content: "", claims: [], citations: [] })],
      },
    });
    renderWithQuery(<ChatView />);
    expect(await screen.findByText("I couldn't find this in your documents or calendar.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Upload a document" })).toHaveAttribute("href", "/documents");
    expect(screen.queryByRole("button", { name: /Citation/ })).not.toBeInTheDocument();
  });

  it("says when statements were dropped and when an answer was redacted", async () => {
    mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": {
        status: 200,
        body: [
          question,
          answer({ grounding: "partial" }),
          answer({ id: "m3", status: "redacted", content: "This answer was removed because a document it cited was deleted.", claims: [], citations: [] }),
        ],
      },
    });
    renderWithQuery(<ChatView />);
    expect(await screen.findByText(/Some statements were left out/)).toBeInTheDocument();
    expect(screen.getByText(/This answer was removed/)).toBeInTheDocument();
  });

  it("reports a failed stream accessibly", async () => {
    mockApi({ "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] }, "GET /api/v1/chat/sessions/s1/messages": { status: 200, body: [] } });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ status: 503, code: "service_unavailable", detail: "Answers are unavailable." }), { status: 503 })));
    renderWithQuery(<ChatView />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), "Anything?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Answers are unavailable.");
  });
});
