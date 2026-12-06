import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Fact } from "@/lib/api";
import { mockApi, renderWithQuery, router } from "@/test/render";

import { FactDetail } from "./fact-detail";
import { MemoryView } from "./memory-view";

const FACT_ID = "f0000000-0000-4000-8000-000000000001";

function fact(overrides: Partial<Fact> = {}): Fact {
  return {
    id: FACT_ID,
    subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false },
    predicate: "event_time",
    qualifier: "midterm",
    group_status: "resolved",
    pinned: false,
    pinned_at: null,
    row_version: 3,
    versions: [
      {
        id: "v1", value_display: "Saturday 7 March 2026, 09:00", value: null, info_type: "asserted_fact", claim_status: "superseded",
        claim_stability: "time_sensitive", verification: "unverified", retention_tier: "durable", confidence: 0.9,
        source_authority: "authoritative_issuer", selection_reason_code: "FIRST_EVIDENCE", selection_reason_detail: null,
        created_by: "system", evidence_time: "2026-01-06T05:00:00Z", valid_until: null, stale_after: null,
        evidence: [{ evidence_id: "ev1", document_id: "d1", document_title: "CS-401 syllabus", version_no: 1, quote: "Midterm: 7 March", role: "supports" }],
      },
      {
        id: "v2", value_display: "Saturday 14 March 2026, 09:00", value: null, info_type: "asserted_fact", claim_status: "current",
        claim_stability: "time_sensitive", verification: "unverified", retention_tier: "durable", confidence: 0.9,
        source_authority: "authoritative_issuer", selection_reason_code: "SAME_SOURCE_NEWER_VERSION", selection_reason_detail: null,
        created_by: "system", evidence_time: "2026-02-01T05:00:00Z", valid_until: "2099-03-14T04:00:00Z", stale_after: null,
        evidence: [{ evidence_id: "ev2", document_id: "d1", document_title: "CS-401 syllabus", version_no: 2, quote: "Midterm: 14 March", role: "supports" }],
      },
    ],
    ...overrides,
  };
}

describe("MemoryView", () => {
  it("lists facts with their basis in words, insights and the confirmation queue", async () => {
    const calls = mockApi({
      "GET /api/v1/memory/facts": { status: 200, body: [fact(), fact({ id: "f2", predicate: "supervised_by", qualifier: "external examiner", group_status: "disputed",
        versions: fact().versions.map((v) => ({ ...v, claim_status: "disputed", value_display: v.id === "v1" ? "Prof. Naveed Ahmed" : "Dr. Saba Karim" })) })] },
      "GET /api/v1/memory/confirmations": { status: 200, body: [{ proposal_id: "p1", kind: "commitment", summary: "Share the lab notes", confidence: 0.8, created_at: "2026-01-06T05:00:00Z", evidence: null }] },
      "GET /api/v1/memory/commitments": { status: 200, body: [] },
      "POST /api/v1/memory/confirmations/p1/confirm": { status: 200, body: { proposal_id: "p1", status: "accepted", fact_version_id: null, commitment_id: "c1", reason: null } },
    });
    renderWithQuery(<MemoryView />);
    expect(await screen.findByRole("link", { name: "CS-401 midterm · time" })).toHaveAttribute("href", `/memory/${FACT_ID}`);
    expect(screen.getByText("Saturday 14 March 2026, 09:00")).toBeInTheDocument();
    expect(screen.getAllByText("Stated in an official document").length).toBeGreaterThan(0);
    expect(screen.getByText("Prof. Naveed Ahmed or Dr. Saba Karim")).toBeInTheDocument();
    const insights = screen.getByRole("region", { name: "Insights" });
    expect(within(insights).getByText("Need your attention").previousSibling).toHaveTextContent("2");

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Search facts"), "examiner");
    expect(screen.queryByRole("link", { name: "CS-401 midterm · time" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Confirm: Share the lab notes" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/v1/memory/confirmations/p1/confirm")).toBe(true));
  });

  it("has an empty state", async () => {
    mockApi({
      "GET /api/v1/memory/facts": { status: 200, body: [] },
      "GET /api/v1/memory/confirmations": { status: 200, body: [] },
      "GET /api/v1/memory/commitments": { status: 200, body: [] },
    });
    renderWithQuery(<MemoryView />);
    expect(await screen.findByText(/Facts appear here after your documents are read/)).toBeInTheDocument();
  });
});

describe("FactDetail", () => {
  it("shows history and corrects through typed feedback with the version it read", async () => {
    const calls = mockApi({
      [`GET /api/v1/memory/facts/${FACT_ID}`]: { status: 200, body: fact() },
      "POST /api/v1/feedback": { status: 200, body: { id: "fb", target_type: "fact", target_id: FACT_ID, feedback_type: "correct", handler_status: "applied", result: {}, replayed: false } },
    });
    renderWithQuery(<FactDetail factId={FACT_ID} />);
    const history = await screen.findByRole("list");
    expect(within(history).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText(/from a newer version of the document/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Correct value"), "Saturday 28 March 2026, 10:00");
    await user.type(screen.getByLabelText("Note (optional)"), "moved by email");
    await user.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({
      target_type: "fact", target_id: FACT_ID, feedback_type: "correct",
      value: "Saturday 28 March 2026, 10:00", note: "moved by email", expected_row_version: 3,
    });
  });

  it("explains a stale write and deletes after confirmation", async () => {
    const calls = mockApi({
      [`GET /api/v1/memory/facts/${FACT_ID}`]: { status: 200, body: fact() },
      "POST /api/v1/feedback": (call) =>
        (call.body as { feedback_type: string }).feedback_type === "correct"
          ? { status: 412, body: { status: 412, code: "precondition_failed", detail: "the fact changed; reload it" } }
          : { status: 200, body: { id: "fb", target_type: "fact", target_id: FACT_ID, feedback_type: "delete", handler_status: "applied", result: {}, replayed: false } },
    });
    renderWithQuery(<FactDetail factId={FACT_ID} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Correct value"), "x");
    await user.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This fact changed while you were editing");

    await user.click(screen.getByRole("button", { name: "Delete this fact" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("won't learn it again");
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/memory"));
    expect(calls.filter((c) => c.method === "POST").at(-1)!.body).toEqual({ target_type: "fact", target_id: FACT_ID, feedback_type: "delete" });
  });

  it("says plainly when a fact no longer exists", async () => {
    mockApi({});
    renderWithQuery(<FactDetail factId={FACT_ID} />);
    expect(await screen.findByRole("heading", { name: "Fact not found" })).toBeInTheDocument();
  });
});
