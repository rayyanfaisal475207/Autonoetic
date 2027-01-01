import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { mockApi, renderWithQuery } from "@/test/render";

import { FactDetail } from "./fact-detail";
import { Remembered } from "./remembered";

const SOURCE = { source_id: "s1", name: "Uploads", source_type: "upload" };
const ITEMS = [
  { kind: "fact", id: "v1", text: "CS-401 midterm time: Saturday 14 March", at: "2026-03-01T09:00:00Z", info_type: "asserted_fact", fact_id: "f1", document_id: null, sources: [SOURCE] },
  { kind: "observation", id: "o1", text: "You usually study in the evening", at: "2026-02-20T09:00:00Z", info_type: "observation", fact_id: null, document_id: null, sources: [] },
  { kind: "document_summary", id: "d1", text: "'outline.txt': 3 facts and 1 commitment remembered from it", at: "2026-02-01T09:00:00Z", info_type: null, fact_id: null, document_id: "d1", sources: [SOURCE] },
];

describe("Remembered (REQ-4.11-01)", () => {
  it("lists every kind of memory and filters by kind, source and period on the server", async () => {
    const calls = mockApi({
      "GET /api/v1/sources": { status: 200, body: [{ id: "s1", source_type: "upload", display_name: "Uploads", eligible: { chat: true } }] },
      "GET /api/v1/memory/items": (call) => ({
        status: 200,
        body: call.query.getAll("kind").length ? ITEMS.filter((i) => call.query.getAll("kind").includes(i.kind)) : ITEMS,
      }),
    });
    renderWithQuery(<Remembered />);
    const list = await screen.findByRole("list", { name: "Remembered items" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByRole("link", { name: "CS-401 midterm time: Saturday 14 March" })).toHaveAttribute("href", "/memory/f1");
    expect(screen.getByText("From you or your activity")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Kind"), "document_summary");
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Remembered items" })).getAllByRole("listitem")).toHaveLength(1));
    await user.selectOptions(await screen.findByLabelText("Source"), "s1");
    await user.selectOptions(screen.getByLabelText("Period"), "week");
    await waitFor(() => {
      const last = calls.filter((c) => c.path === "/api/v1/memory/items").at(-1)!;
      expect(last.query.get("source_id")).toBe("s1");
      expect(last.query.get("since")).toMatch(/T00:00:00.000Z$/);
      expect(last.query.getAll("kind")).toEqual(["document_summary"]);
    });
  });

  it("says when nothing matches", async () => {
    mockApi({ "GET /api/v1/sources": { status: 200, body: [] }, "GET /api/v1/memory/items": { status: 200, body: [] } });
    renderWithQuery(<Remembered />);
    expect(await screen.findByText("Nothing remembered matches these filters.")).toBeInTheDocument();
  });
});

describe("A correction's valid time (REQ-4.11-03)", () => {
  it("sends when the corrected value holds", async () => {
    const fact = {
      id: "f1", subject: { id: "e1", name: "CS-401", entity_type: "project", is_self: false }, predicate: "event_location", qualifier: "midterm",
      group_status: "resolved", pinned: false, pinned_at: null, row_version: 2,
      versions: [{ id: "v1", value_display: "Hall B", value: null, info_type: "asserted_fact", claim_status: "current", claim_stability: "stable",
        verification: "unverified", retention_tier: "durable", confidence: 0.9, source_authority: "authoritative_issuer", selection_reason_code: "FIRST_EVIDENCE",
        selection_reason_detail: null, created_by: "system", evidence_time: "2026-01-06T05:00:00Z", valid_until: null, stale_after: null, evidence: [] }],
    };
    const calls = mockApi({
      "GET /api/v1/memory/facts/f1": { status: 200, body: fact },
      "POST /api/v1/feedback": { status: 200, body: { id: "fb", target_type: "fact", target_id: "f1", feedback_type: "correct", handler_status: "applied", result: {}, replayed: false } },
    });
    renderWithQuery(<FactDetail factId="f1" />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Correct value"), "Hall C");
    await user.type(screen.getByLabelText("From"), "2026-03-01");
    await user.type(screen.getByLabelText("Until"), "2026-06-30");
    await user.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
    const body = calls.find((c) => c.method === "POST")!.body as Record<string, string>;
    expect(body.value).toBe("Hall C");
    expect(new Date(body.valid_from!).getTime()).toBe(new Date("2026-03-01T00:00:00").getTime());
    expect(new Date(body.valid_until!).getTime()).toBe(new Date("2026-06-30T23:59:59").getTime());
  });
});
