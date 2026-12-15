import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { ConflictCard, ConflictVersion } from "@/lib/api";
import { cardTitle, sourceText, whyText } from "@/lib/conflicts";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";

import { ConflictsView } from "./conflicts-view";

const BUDGET = "a1000000-0000-4000-8000-000000000001";
const SUPERVISOR = "a1000000-0000-4000-8000-000000000002";
const OLD = "a1000000-0000-4000-8000-000000000003";
const SOW = "b1000000-0000-4000-8000-000000000001";
const NOTES = "b1000000-0000-4000-8000-000000000002";
const KAMRAN = "b1000000-0000-4000-8000-000000000003";
const NADIA = "b1000000-0000-4000-8000-000000000004";
const CORRECTION = "f1000000-0000-4000-8000-000000000001";

function version(overrides: Partial<ConflictVersion> = {}): ConflictVersion {
  return {
    id: SOW,
    value_display: "PKR 1.2 M",
    claim_status: "current",
    is_current: true,
    verification: "verified",
    created_by: "extraction",
    source_authority: "authoritative_issuer",
    selection_reason_code: "HIGHER_AUTHORITY",
    selection_reason_detail: null,
    evidence_time: "2026-12-03T09:00:00Z",
    sources: [
      {
        document_id: "d1",
        document_title: "Signed SOW v2",
        copies: 1,
        evidence: [
          { evidence_id: "ev1", document_id: "d1", document_title: "Signed SOW v2", quote: "Budget: PKR 1.2 M", role: "supports", version_no: 1 },
        ],
      },
    ],
    ...overrides,
  };
}

function card(overrides: Partial<ConflictCard> = {}): ConflictCard {
  return {
    id: BUDGET,
    fact_id: "fa000000-0000-4000-8000-000000000001",
    subject: { id: "p1", name: "Project", entity_type: "project", is_self: false },
    predicate: "budget",
    qualifier: null,
    kind: "authority",
    status: "open",
    needs_review: true,
    opened_reason: "HIGHER_AUTHORITY",
    opened_at: "2026-12-09T09:00:00Z",
    resolution: null,
    resolved_reason: null,
    resolved_at: null,
    group_status: "conflicted",
    current_version_id: SOW,
    current_reason_code: "HIGHER_AUTHORITY",
    versions: [
      version(),
      version({
        id: NOTES,
        value_display: "PKR 1.5 M",
        claim_status: "superseded",
        is_current: false,
        source_authority: "direct_participant",
        selection_reason_code: "FIRST_EVIDENCE",
        evidence_time: "2026-12-09T09:00:00Z",
        sources: [
          {
            document_id: "d2",
            document_title: "Review meeting notes",
            copies: 3,
            evidence: [
              { evidence_id: "ev2", document_id: "d2", document_title: "Review meeting notes", quote: "Budget is PKR 1.5 M", role: "supports", version_no: 1 },
            ],
          },
        ],
      }),
    ],
    can_keep: true,
    choosable_version_ids: [NOTES],
    history: [],
    resolutions: [],
    undo_correction_id: null,
    undo_until: null,
    row_version: 4,
    ...overrides,
  };
}

const disputed = card({
  id: SUPERVISOR,
  subject: { id: "p2", name: "FYP", entity_type: "project", is_self: false },
  predicate: "supervised_by",
  kind: "dispute",
  group_status: "disputed",
  current_version_id: null,
  current_reason_code: null,
  opened_reason: "EQUAL_AUTHORITY_STABLE",
  can_keep: false,
  choosable_version_ids: [KAMRAN, NADIA],
  versions: [
    version({ id: KAMRAN, value_display: "Dr. Kamran Aslam", is_current: false, claim_status: "disputed", source_authority: "direct_participant" }),
    version({ id: NADIA, value_display: "Dr. Nadia Rauf", is_current: false, claim_status: "disputed", source_authority: "direct_participant" }),
  ],
});

const resolved = card({
  id: OLD,
  status: "resolved",
  resolution: "user_correction",
  resolved_at: "2026-12-10T09:00:00Z",
  resolutions: [
    { id: "r1", group_id: OLD, choice: "choose", chosen_version_id: NOTES, correction_version_id: "cv1", note: null, created_at: "2026-12-10T09:00:00Z" },
  ],
});

describe("ConflictsView", () => {
  it("shows every value with its source, authority and quote, and why one is current", async () => {
    mockApi({
      "GET /api/v1/conflicts": { status: 200, body: { cards: [card(), disputed, resolved], open_count: 2, resolved_count: 1 } },
    });
    renderWithQuery(<ConflictsView />);
    expect(await screen.findByRole("heading", { level: 1, name: "Conflicts · 2 open" })).toBeInTheDocument();
    const open = screen.getByRole("list", { name: "Open conflicts" });
    const budget = within(open).getByRole("article", { name: cardTitle(card()) });
    expect(within(budget).getByText("Open")).toBeInTheDocument();
    expect(within(budget).getByText(/Signed SOW v2 · an official document/)).toBeInTheDocument();
    expect(within(budget).getByText(/Review meeting notes \(3 copies of one source\) · notes by people involved/)).toBeInTheDocument();
    expect(within(budget).getByText(/Budget is PKR 1.5 M/)).toBeInTheDocument();
    expect(within(budget).getByText(/^Why this one is current: .*\(HIGHER_AUTHORITY\)$/)).toBeInTheDocument();
    expect(within(budget).getByRole("button", { name: "Keep current" })).toBeInTheDocument();
    expect(within(budget).getByRole("button", { name: "Choose PKR 1.5 M" })).toBeInTheDocument();

    const fyp = within(open).getByRole("article", { name: cardTitle(disputed) });
    expect(within(fyp).getByText("Disputed")).toBeInTheDocument();
    expect(within(fyp).getByText(/^Why there is no current value/)).toBeInTheDocument();
    expect(within(fyp).queryByRole("button", { name: "Keep current" })).toBeNull();
    expect(within(fyp).getByRole("button", { name: "Choose Dr. Kamran Aslam" })).toBeInTheDocument();
    expect(within(fyp).getByRole("button", { name: "Choose Dr. Nadia Rauf" })).toBeInTheDocument();

    expect(screen.getByText("Resolved (1)")).toBeInTheDocument();
    await expectAccessible();
  });

  it("turns a choice into a correction with the version it read, then offers undo", async () => {
    let state = card();
    const calls = mockApi({
      "GET /api/v1/conflicts": () => ({ status: 200, body: { cards: [state], open_count: state.status === "open" ? 1 : 0, resolved_count: 0 } }),
      [`POST /api/v1/conflicts/${BUDGET}/resolve`]: () => {
        state = card({
          status: "resolved",
          resolution: "user_correction",
          current_reason_code: "USER_CORRECTION",
          versions: [
            version({ id: "cv2", value_display: "PKR 1.5 M", created_by: "user", source_authority: "user_correction", selection_reason_code: "USER_CORRECTION", sources: [] }),
            version({ is_current: false, claim_status: "superseded" }),
          ],
          resolutions: [
            { id: "r2", group_id: BUDGET, choice: "choose", chosen_version_id: NOTES, correction_version_id: "cv2", note: null, created_at: "2026-12-13T09:00:00Z" },
          ],
          undo_correction_id: CORRECTION,
          undo_until: "2999-01-01T00:00:00Z",
        });
        return { status: 200, body: state };
      },
      [`POST /api/v1/memory/corrections/${CORRECTION}/undo`]: { status: 200, body: {} },
    });
    renderWithQuery(<ConflictsView />);
    const user = userEvent.setup();
    const budget = await screen.findByRole("article", { name: cardTitle(card()) });
    await user.click(within(budget).getByRole("button", { name: "Choose PKR 1.5 M" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Saved as your correction: .* is PKR 1.5 M\. You can undo it for 10 minutes\./);
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({ choice: "choose", version_id: NOTES });
    expect(post.headers.get("if-match")).toBe('"4"');

    await user.click(await screen.findByText("Resolved (1)"));
    const after = screen.getByRole("article", { name: cardTitle(card()) });
    expect(within(after).getByText("You chose another value")).toBeInTheDocument();
    expect(within(after).getByText(/You · your correction/)).toBeInTheDocument();
    await user.click(within(after).getByRole("button", { name: "Undo my correction" }));
    expect(await screen.findByText(/is back to what it was/)).toBeInTheDocument();
    expect(calls.map((c) => `${c.method} ${c.path}`)).toContain(`POST /api/v1/memory/corrections/${CORRECTION}/undo`);
  });

  it("asks for the right value when both are wrong, and shows a refused answer", async () => {
    const calls = mockApi({
      "GET /api/v1/conflicts": { status: 200, body: { cards: [disputed], open_count: 1, resolved_count: 0 } },
      [`POST /api/v1/conflicts/${SUPERVISOR}/resolve`]: {
        status: 409,
        body: { status: 409, code: "conflict", detail: "This card was answered or replaced. Reload to see the latest." },
      },
    });
    renderWithQuery(<ConflictsView />);
    const user = userEvent.setup();
    const fyp = await screen.findByRole("article", { name: cardTitle(disputed) });
    await user.click(within(fyp).getByRole("button", { name: "Both are wrong…" }));
    const save = within(fyp).getByRole("button", { name: "Save the right value" });
    expect(save).toBeDisabled();
    await user.type(within(fyp).getByLabelText("Right value"), "Dr. Saima Iqbal");
    await user.type(within(fyp).getByLabelText(/Note or where it comes from/), "Department notice");
    await expectAccessible(fyp);
    await user.click(save);
    expect(await within(fyp).findByRole("alert")).toHaveTextContent("This card was answered or replaced.");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      choice: "both_wrong",
      value: "Dr. Saima Iqbal",
      note: "Department notice",
    });
  });

  it("says when nothing disagrees", async () => {
    mockApi({ "GET /api/v1/conflicts": { status: 200, body: { cards: [], open_count: 0, resolved_count: 0 } } });
    renderWithQuery(<ConflictsView />);
    expect(await screen.findByText("No open conflicts.")).toBeInTheDocument();
    expect(screen.queryByText(/^Resolved/)).toBeNull();
  });
});

describe("conflict text", () => {
  it("words sources and reasons", () => {
    expect(sourceText(version({ sources: [], created_by: "user" }))).toBe("You");
    expect(whyText(card({ versions: [version({ selection_reason_detail: "signed document over meeting notes" })] }))).toMatch(
      /\(HIGHER_AUTHORITY: signed document over meeting notes\)$/,
    );
  });
});
