import { screen, waitFor, within } from "@testing-library/react";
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
  it("streams an answer, then shows it with a citation chip and feedback that can be undone", async () => {
    let messages: ChatMessage[] = [];
    const calls = mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": () => ({ status: 200, body: messages }),
      "POST /api/v1/feedback": { status: 200, body: { id: "f1", target_type: "message", target_id: "m2", feedback_type: "relevant", handler_status: "pending", result: {}, replayed: false, undo_until: "2999-01-01T00:00:00Z" } },
      "POST /api/v1/feedback/f1/undo": { status: 200, body: { id: "u1", target_type: "message", target_id: "m2", feedback_type: "undo", handler_status: "applied", result: { undone_id: "f1", restored: "not_relevant" }, replayed: false } },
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

    // Undo within ten minutes: the earlier rating counts again, and the question is back.
    expect(await screen.findByText("Thanks for the feedback.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo your rating of this answer" }));
    expect(await screen.findByText("Undone. Your earlier rating of this answer counts again: not useful.")).toHaveAttribute(
      "role",
      "status",
    );
    expect(screen.getByRole("button", { name: "Yes" })).toBeInTheDocument();
    const undo = calls.find((c) => c.path === "/api/v1/feedback/f1/undo")!;
    expect(undo.method).toBe("POST");
    expect(undo.idempotencyKey).toBeTruthy();
  });

  it("labels each statement's kind of information and its uncertainty, conflict and stale markers", async () => {
    const ref = (n: number) => `0c1d1e1f-0000-4000-8000-00000000000${n}`;
    mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": {
        status: 200,
        body: [
          question,
          answer({
            claims: ["The review meeting is on Monday.", "The midterm is in Hall B.", "You will need about 6 hours to prepare."],
            citations: [
              { claim_index: 0, evidence_kind: "calendar_event", evidence_ref: ref(1), source_item_id: null, info_type: "observation", markers: [] },
              { claim_index: 1, evidence_kind: "fact_version", evidence_ref: ref(2), source_item_id: null, info_type: "asserted_fact", markers: ["stale", "conflict"] },
              { claim_index: 2, evidence_kind: "fact_version", evidence_ref: ref(3), source_item_id: null, info_type: "inference", markers: ["uncertain"] },
            ],
          }),
        ],
      },
    });
    renderWithQuery(<ChatView />);
    const conversation = await screen.findByRole("region", { name: "Conversation" });
    expect(await within(conversation).findByText("Observation")).toHaveAttribute("title", "Recorded directly, for example in your calendar");
    expect(within(conversation).getByText("Stated fact")).toBeInTheDocument();
    expect(within(conversation).getByText("Inference")).toBeInTheDocument();
    expect(within(conversation).getByText("May be out of date")).toBeInTheDocument();
    expect(within(conversation).getByText("Sources disagree")).toBeInTheDocument();
    expect(within(conversation).getByText("Uncertain")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Citation 2 (stated fact, may be out of date, sources disagree): open the evidence" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Citation 3 (inference, uncertain): open the evidence" })).toBeInTheDocument();
  });

  it("opens every source of an answer from Sources (n) and steps between them", async () => {
    const ref = (n: number) => `0c1d1e1f-0000-4000-8000-00000000000${n}`;
    const span = (title: string) => ({ document_id: title, title, version_no: 1, page: 1, added_at: "2026-11-20T08:00:00Z",
      is_current_version: true, text: `${title} says so.`, highlight_start: 0, highlight_end: title.length });
    const calls = mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": {
        status: 200,
        body: [
          question,
          answer({
            claims: ["The midterm is on Saturday.", "It is in Hall B."],
            citations: [
              { claim_index: 0, evidence_kind: "chunk", evidence_ref: ref(1), source_item_id: "d1" },
              { claim_index: 1, evidence_kind: "chunk", evidence_ref: ref(2), source_item_id: "d2" },
            ],
          }),
        ],
      },
      [`GET /api/v1/evidence/chunk/${ref(1)}`]: { status: 200, body: { kind: "chunk", ref: ref(1), spans: [span("Syllabus")] } },
      [`GET /api/v1/evidence/chunk/${ref(2)}`]: { status: 200, body: { kind: "chunk", ref: ref(2), spans: [span("Room list")] } },
    });
    // jsdom has no modal dialogs: opening one only sets the open attribute.
    HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
      this.setAttribute("open", "");
    };
    const user = userEvent.setup();
    renderWithQuery(<ChatView />);
    await user.click(await screen.findByRole("button", { name: "Sources (2)" }));
    const drawer = await screen.findByRole("dialog", { name: "Evidence · Citation 1" });
    expect(await within(drawer).findByText("Syllabus", { selector: "mark" })).toBeInTheDocument();
    expect(within(drawer).getByText("1 of 2 sources")).toBeInTheDocument();
    expect(within(drawer).getByRole("button", { name: "Previous source" })).toBeDisabled();
    await user.click(within(drawer).getByRole("button", { name: "Next source" }));
    expect(await within(drawer).findByText("Room list", { selector: "mark" })).toBeInTheDocument();
    expect(within(drawer).getByRole("heading", { name: "Evidence · Citation 2" })).toBeInTheDocument();
    // each source is fetched when shown, one request each
    expect(calls.filter((c) => c.path.startsWith("/api/v1/evidence/")).map((c) => c.path)).toEqual([
      `/api/v1/evidence/chunk/${ref(1)}`,
      `/api/v1/evidence/chunk/${ref(2)}`,
    ]);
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
  it("renames the conversation", async () => {
    let title = SESSION.title;
    const calls = mockApi({
      "GET /api/v1/chat/sessions": () => ({ status: 200, body: [{ ...SESSION, title }] }),
      "GET /api/v1/chat/sessions/s1/messages": { status: 200, body: [question, answer()] },
      "PATCH /api/v1/chat/sessions/s1": (call) => {
        title = (call.body as { title: string }).title;
        return { status: 200, body: { ...SESSION, title } };
      },
    });
    renderWithQuery(<ChatView />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Rename" }));
    const field = screen.getByLabelText("Conversation name");
    await user.clear(field);
    await user.type(field, "CS-401 exams");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("heading", { name: "CS-401 exams" })).toBeInTheDocument();
    const patch = calls.find((c) => c.method === "PATCH")!;
    expect(patch.body).toEqual({ title: "CS-401 exams" });
    expect(patch.idempotencyKey).toBeTruthy();
  });

  it("deletes the conversation only after confirming", async () => {
    let sessions = [SESSION];
    const calls = mockApi({
      "GET /api/v1/chat/sessions": () => ({ status: 200, body: sessions }),
      "GET /api/v1/chat/sessions/s1/messages": { status: 200, body: [question, answer()] },
      "DELETE /api/v1/chat/sessions/s1": () => {
        sessions = [];
        return { status: 204 };
      },
    });
    renderWithQuery(<ChatView />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("can't be undone");
    await user.click(within(dialog).getByRole("button", { name: "Keep" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Delete" }));
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText(/No questions yet/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(1);
  });

  it("regenerates the latest answer and labels the new one, keeping the earlier answer", async () => {
    let messages: ChatMessage[] = [question, answer()];
    mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": () => ({ status: 200, body: messages }),
    });
    stubStream([
      { event: "run.started", run_id: "r2", workflow: "cross_source_qa" },
      { event: "answer.delta", text: "The midterm is on Saturday 14 March 2026. " },
      { event: "answer.completed", message_id: "m3", grounding: "pass" },
    ]);
    renderWithQuery(<ChatView />);
    const user = userEvent.setup();
    const regenerate = await screen.findByRole("button", { name: "Regenerate" });
    messages = [question, answer(), answer({ id: "m3", regenerated_from: "m2" })];
    await user.click(regenerate);

    expect(await screen.findByText("Regenerated answer")).toBeInTheDocument();
    expect(vi.mocked(fetch).mock.calls[0]![0]).toBe("/api/v1/chat/messages/m2/regenerate");
    expect(screen.getAllByText("The midterm is on Saturday 14 March 2026.")).toHaveLength(2);
    expect(screen.getAllByText("When is the midterm?", { selector: "p" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Regenerate" })).toHaveLength(1);
  });

  it("shows disclosures under the answer and opens Why this answer", async () => {
    HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
      this.setAttribute("open", "");
    };
    mockApi({
      "GET /api/v1/chat/sessions": { status: 200, body: [SESSION] },
      "GET /api/v1/chat/sessions/s1/messages": {
        status: 200,
        body: [question, answer({ disclosures: ["missing_access", "stale"], flags: ["graph_unavailable"] })],
      },
      "GET /api/v1/answers/m2/explanation": {
        status: 200,
        body: {
          message_id: "m2", status: "answered", claims: [], evidence: [], withheld: 0, paths: [], paths_dropped: 0,
          retrievers: ["structured", "graph"], flags: ["graph_unavailable"], disclosures: [], blocked: [], why_not: [], model_calls: 0,
        },
      },
    });
    renderWithQuery(<ChatView />);
    const about = await screen.findByRole("list", { name: "About this answer" });
    expect(within(about).getByText(/Some of your sources could not be used/)).toBeInTheDocument();
    expect(within(about).getByText(/may be out of date/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Why this answer?" }));
    expect(await screen.findByRole("heading", { name: "Why this answer" })).toBeInTheDocument();
    expect(await screen.findByText("Retrievers: structured · graph")).toBeInTheDocument();
    expect(screen.getByText("(graph unavailable: answered from PostgreSQL paths)")).toBeInTheDocument();
  });
});
