import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { BriefOut } from "@/lib/briefs";
import { citationNumbers, missingText, outdatedText } from "@/lib/briefs";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, router } from "@/test/render";

import { BriefView } from "./brief-view";
import { BriefsList } from "./briefs-list";
import { PrepareMe } from "./prepare-me";

const BRIEF = "b0000000-0000-4000-8000-000000000001";
const NEWER = "b0000000-0000-4000-8000-000000000002";
const EVENT = "a0000000-0000-4000-8000-000000000001";
const PROJECT = "e0000000-0000-4000-8000-000000000001";
const SARA = "e0000000-0000-4000-8000-000000000002";
const ALI = "e0000000-0000-4000-8000-000000000003";
const CAL = "c0000000-0000-4000-8000-000000000001"; // the calendar event
const PLAN = "c0000000-0000-4000-8000-000000000002"; // a chunk of the project plan
const V1 = "c0000000-0000-4000-8000-000000000003"; // the earlier go-live value
const V2 = "c0000000-0000-4000-8000-000000000004"; // the current go-live value
const MAIL = "c0000000-0000-4000-8000-000000000005"; // the vendor email

function brief(overrides: Partial<BriefOut["brief"]> = {}, out: Partial<BriefOut> = {}): BriefOut {
  return {
    title: "StudySync review",
    event_start_at: "2026-01-06T09:00:00Z",
    deliver_at: null,
    outdated_reason: null,
    replaced_by: null,
    window_start: "2025-12-01T00:00:00Z",
    citations: [
      { evidence_id: CAL, kind: "calendar_event", label: "Source", history: false },
      { evidence_id: PLAN, kind: "chunk", label: "project plan.txt", history: false },
      { evidence_id: V1, kind: "fact_version", label: "project plan.txt", history: true },
      { evidence_id: V2, kind: "fact_version", label: "project plan.txt", history: false },
      { evidence_id: MAIL, kind: "chunk", label: "vendor.eml", history: false },
    ],
    feedback: { section_ratings: {}, citations: {}, convincing: null, missing_reports: 0 },
    ...out,
    brief: {
      schema_version: "1.0",
      brief_id: BRIEF,
      calendar_event_id: EVENT,
      project_entity_id: PROJECT,
      status: "generated",
      generation_mode: "model",
      generated_at: "2026-01-05T08:00:00Z",
      outdated_at: null,
      agent_run_id: null,
      config_version: "brief-1",
      slot_status: {},
      confidence: { entity: 0.9, evidence: 0.9, freshness: 0.9 },
      meeting_purpose: { text: "Quarterly review of the StudySync pilot", evidence_ids: [CAL], confidence: null },
      participants: [
        { entity_id: SARA, display_name: "Sara Ahmed", role_context: "project coordinator", evidence_ids: [PLAN], identity_confidence: 0.95, last_interaction: null },
        { entity_id: ALI, display_name: "Ali Khan", role_context: null, evidence_ids: [CAL], identity_confidence: 0.9, last_interaction: null },
      ],
      project_state: { project_entity_id: PROJECT, summary: "Pilot in testing", status: null, evidence_ids: [PLAN], milestones: [] },
      changes_since_last: [
        { change_kind: "fact_version", description: "Go-live moved 10 Dec → 12 Dec", before_version_id: V1, after_version_id: V2, changed_at: "2025-12-03T00:00:00Z", evidence_ids: [V1, V2] },
      ],
      commitments: [
        { action: "Send the vendor quote", owner_entity_id: SARA, counterparty_entity_id: null, due: "2026-01-08", due_precision: "day", status: "open", uncertain: false, commitment_id: null, evidence_ids: [MAIL] },
        { action: "Share the revised charter", owner_entity_id: null, counterparty_entity_id: null, due: null, due_precision: "none", status: "uncertain", uncertain: true, commitment_id: null, evidence_ids: [PLAN] },
      ],
      deadlines: [{ subject: "Go-live", due: "2025-12-12", precision: "day", evidence_ids: [V2] }],
      documents_to_review: [{ document_version_id: "d0000000-0000-4000-8000-000000000001", why: "project plan.txt: the milestone changed", evidence_ids: [PLAN] }],
      talking_points: [{ text: "Confirm the new go-live date", evidence_ids: [V2], confidence: null }],
      questions: [{ text: "Which budget is current: PKR 1.2 M or 1.5 M?", reason: "conflict", evidence_ids: [PLAN, MAIL] }],
      narrative: null,
      missing_access: [
        { source_type: "google_drive", reason: "not_connected", detail: null, effect: "Drive files not considered" },
        { source_type: "gmail", reason: "not_selected", detail: 'Gmail label "Vendors"', effect: "emails with this label not considered" },
      ],
      ...overrides,
    } as BriefOut["brief"],
  };
}

beforeEach(() => {
  router.push.mockClear();
});

describe("brief helpers", () => {
  it("numbers citations in first-cited order and words the gaps and banners", () => {
    const numbers = citationNumbers(brief().brief);
    expect([...numbers.entries()].map(([id, n]) => [id, n])).toEqual([[CAL, 1], [PLAN, 2], [V1, 3], [V2, 4], [MAIL, 5]]);
    expect(missingText({ source_type: "gmail", reason: "not_selected", detail: 'Gmail label "Vendors"', effect: "vendor emails not considered" }))
      .toBe('Gmail label "Vendors" — not selected: vendor emails not considered');
    expect(missingText({ source_type: "google_drive", reason: "not_connected", detail: null, effect: "Drive files not considered" }))
      .toBe("Google Drive — not connected: Drive files not considered");
    expect(outdatedText("new_version")).toMatch(/newer version of a document/);
    expect(outdatedText("corrected")).toMatch(/You corrected something/);
  });
});

describe("BriefView", () => {
  it("shows every item with its citation chips and no person summary, and is accessible", async () => {
    mockApi({ [`GET /api/v1/briefs/${BRIEF}`]: { status: 200, body: brief() } });
    renderWithQuery(<BriefView briefId={BRIEF} timeZone="Asia/Karachi" />);
    expect(await screen.findByRole("heading", { level: 1, name: "Brief · StudySync review · Tue 6 Jan 2026, 14:00" })).toBeInTheDocument();
    expect(screen.getByText("Generated")).toBeInTheDocument();

    const purpose = screen.getByRole("region", { name: "Purpose" });
    expect(within(purpose).getByRole("button", { name: "Citation 1: Calendar event" })).toBeInTheDocument();
    const people = screen.getByRole("region", { name: "Participants" });
    expect(within(people).getByText(/— project coordinator/)).toBeInTheDocument();
    // Ali has no cited role: only his name and the chip, nothing written about him.
    const ali = within(people).getByText("Ali Khan").closest("li")!;
    expect(ali.textContent).toBe("Ali Khan⟦1⟧");
    const changes = screen.getByRole("region", { name: "Changes since Mon 1 Dec 2025" });
    expect(within(changes).getByRole("button", { name: "Citation 3: project plan.txt (earlier value)" })).toBeInTheDocument();
    const commitments = screen.getByRole("region", { name: "Commitments" });
    expect(within(commitments).getByText("Sara Ahmed: Send the vendor quote, due Thu 8 Jan 2026")).toBeInTheDocument();
    expect(within(commitments).getByText("Owner unclear")).toBeInTheDocument();
    // Every item carries at least one chip.
    for (const name of ["Purpose", "Participants", "Project state", "Commitments", "Deadlines", "Documents to review", "Talking points", "Questions"]) {
      for (const li of within(screen.getByRole("region", { name })).queryAllByRole("listitem")) {
        expect(within(li).getAllByRole("button", { name: /^Citation \d/ }).length).toBeGreaterThan(0);
      }
    }
    const notUsed = screen.getByRole("region", { name: "Not used in this brief" });
    expect(within(notUsed).getByText('Gmail label "Vendors" — not selected: emails with this label not considered')).toBeInTheDocument();
    expect(within(notUsed).getByText("Google Drive — not connected: Drive files not considered")).toBeInTheDocument();
    expect(within(notUsed).getByRole("link", { name: "Manage connections" })).toHaveAttribute("href", "/connections");
    await expectAccessible();
  });

  it("opens the evidence inspector from a chip", async () => {
    const calls = mockApi({
      [`GET /api/v1/briefs/${BRIEF}`]: { status: 200, body: brief() },
      [`GET /api/v1/evidence/chunk/${PLAN}`]: { status: 404, body: { status: 404, code: "not_found" } },
    });
    renderWithQuery(<BriefView briefId={BRIEF} />);
    const state = await screen.findByRole("region", { name: "Project state" });
    await userEvent.click(within(state).getByRole("button", { name: "Citation 2: project plan.txt" }));
    // The inspector fetches the cited span itself, never from the brief (deleted text is never shown again).
    await waitFor(() => expect(calls.map((c) => c.path)).toContain(`/api/v1/evidence/chunk/${PLAN}`));
  });

  it("says an outdated brief is outdated and regenerates it", async () => {
    const calls = mockApi({
      [`GET /api/v1/briefs/${BRIEF}`]: { status: 200, body: brief({ status: "outdated" }, { outdated_reason: "new_version" }) },
      "POST /api/v1/briefs": { status: 201, body: brief({ brief_id: NEWER }) },
    });
    renderWithQuery(<BriefView briefId={BRIEF} />);
    expect(await screen.findByText("A newer version of a document it cites arrived. This brief is outdated.")).toBeInTheDocument();
    expect(screen.getByText("Outdated")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Regenerate the brief for StudySync review" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/briefs/${NEWER}`));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({ event_id: EVENT, project_id: null });
    expect(post.idempotencyKey).toBeTruthy();
  });

  it("links a replaced brief to the newer one", async () => {
    mockApi({
      [`GET /api/v1/briefs/${BRIEF}`]: { status: 200, body: brief({ status: "outdated" }, { outdated_reason: "regenerated", replaced_by: NEWER }) },
    });
    renderWithQuery(<BriefView briefId={BRIEF} />);
    expect(await screen.findByRole("link", { name: "Open the newer brief" })).toHaveAttribute("href", `/briefs/${NEWER}`);
  });

  it("shows a minimal brief's gaps, the uncited missing-evidence question, and the template notice", async () => {
    mockApi({
      [`GET /api/v1/briefs/${BRIEF}`]: {
        status: 200,
        body: brief({
          generation_mode: "minimal", meeting_purpose: null, participants: [], project_state: null, changes_since_last: [],
          commitments: [], deadlines: [], documents_to_review: [], talking_points: [], missing_access: [],
          questions: [{ text: "Which project is this meeting about?", reason: "missing_evidence", evidence_ids: [] }],
        }, { citations: [] }),
      },
    });
    renderWithQuery(<BriefView briefId={BRIEF} />);
    expect(await screen.findByText(/Not enough to prepare a full brief/)).toBeInTheDocument();
    const questions = screen.getByRole("region", { name: "Questions" });
    expect(within(questions).getByText("Which project is this meeting about?")).toBeInTheDocument();
    expect(within(questions).getByText(/nothing in your sources answers this yet/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Purpose" })).getByText("Nothing found in your sources.")).toBeInTheDocument();
    expect(screen.getByText("Every source you allowed for meeting preparation was considered.")).toBeInTheDocument();
    await expectAccessible();
  });

  it("records section ratings, citation relevance, convincing and what was missing", async () => {
    const calls = mockApi({
      [`GET /api/v1/briefs/${BRIEF}`]: { status: 200, body: brief() },
      [`POST /api/v1/briefs/${BRIEF}/feedback`]: { status: 201, body: { id: "f1", kind: "x", created_at: "2026-01-05T08:00:00Z" } },
    });
    renderWithQuery(<BriefView briefId={BRIEF} />);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Purpose" }), "4");
    expect(await screen.findByText("Saved: Purpose rated 4 of 5.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Citation 5 not relevant" }));
    expect(await screen.findByText("Saved: citation 5 wasn't relevant.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Citation 5 not relevant" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    await userEvent.click(await screen.findByRole("button", { name: "Something missing?" }));
    await userEvent.type(screen.getByLabelText("What was missing?"), "The budget sheet");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Saved: we'll note what was missing.")).toBeInTheDocument();
    const sent = calls.filter((c) => c.method === "POST").map((c) => c.body);
    expect(sent).toEqual([
      { kind: "section_usefulness", section: "meeting_purpose", rating: 4 },
      { kind: "citation_relevance", evidence_id: MAIL, relevant: false },
      { kind: "convincing", convincing: true },
      { kind: "missing", note: "The budget sheet" },
    ]);
  });

  it("says when the brief does not exist", async () => {
    mockApi({});
    renderWithQuery(<BriefView briefId={BRIEF} />);
    expect(await screen.findByRole("heading", { name: "Brief not found" })).toBeInTheDocument();
  });
});

describe("PrepareMe", () => {
  it("prepares a project brief and opens it", async () => {
    const calls = mockApi({ "POST /api/v1/briefs": { status: 201, body: brief({ brief_id: NEWER }) } });
    renderWithQuery(<PrepareMe projectId={PROJECT} label="Prepare me for StudySync" />);
    await userEvent.click(screen.getByRole("button", { name: "Prepare me for StudySync" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/briefs/${NEWER}`));
    expect(calls[0]!.body).toEqual({ event_id: null, project_id: PROJECT });
  });

  it("explains a refusal when no source may be used", async () => {
    mockApi({ "POST /api/v1/briefs": { status: 409, body: { status: 409, code: "conflict", detail: "no_allowed_sources: ..." } } });
    renderWithQuery(<PrepareMe eventId={EVENT} label="Prepare me for the review" />);
    await userEvent.click(screen.getByRole("button", { name: "Prepare me for the review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No source may be used for meeting preparation");
    expect(router.push).not.toHaveBeenCalled();
  });
});

describe("BriefsList", () => {
  it("lists briefs with their status", async () => {
    mockApi({
      "GET /api/v1/me": { status: 200, body: { id: "u1", email: "a@example.edu", display_name: "A", timezone: "UTC", data_class: "synthetic" } },
      "GET /api/v1/briefs": {
        status: 200,
        body: [{
          id: BRIEF, title: "StudySync review", calendar_event_id: EVENT, project_entity_id: PROJECT,
          event_start_at: "2026-01-06T09:00:00Z", status: "outdated", generation_mode: "template", trigger: "background",
          generated_at: "2026-01-05T08:00:00Z", deliver_at: "2026-01-06T07:00:00Z", outdated_reason: "new_version", replaced_by: null,
        }],
      },
    });
    renderWithQuery(<BriefsList />);
    const list = await screen.findByRole("list", { name: "Briefs" });
    expect(within(list).getByRole("link", { name: "StudySync review" })).toHaveAttribute("href", `/briefs/${BRIEF}`);
    expect(within(list).getByText("Outdated")).toBeInTheDocument();
    expect(within(list).getByText(/From your records \(written without AI\)/)).toBeInTheDocument();
    await expectAccessible();
  });
});
