import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it, vi } from "vitest";

import type { Explanation, WhyNot } from "@/lib/explanation";
import { mockApi, renderWithQuery } from "@/test/render";

import { ExplanationPanel } from "./explanation-panel";

const PLAN = "0c1d1e1f-0000-4000-8000-000000000001";
const EMAIL = "0c1d1e1f-0000-4000-8000-000000000002";
const FACT = "0c1d1e1f-0000-4000-8000-000000000003";
const OLD = "0c1d1e1f-0000-4000-8000-000000000004";
const node = (id: string, name: string, label = "Person") => ({ id: `0c1d1e1f-0000-4000-8000-0000000000${id}`, name, label });

function explanation(overrides: Partial<Explanation> = {}): Explanation {
  return {
    message_id: "m2",
    status: "answered",
    claims: [{ index: 0, text: "Go-live is on 12 December.", labels: ["E1", "E3"], flagged_only: false }],
    evidence: [
      { label: "E1", kind: "chunk", ref: PLAN, cited: true, title: "Project plan", version_no: 2, is_current_version: true,
        source_type: "drive", authority: "authoritative_issuer", freshness_state: "fresh", reasons: ["retrieved_by_graph"],
        retrievers: ["keyword", "graph"], flagged: false, untrusted: false, warning: null },
      { label: "E2", kind: "chunk", ref: EMAIL, cited: false, title: "Email from Sara Ahmed", version_no: 1, is_current_version: true,
        source_type: "gmail", authority: null, freshness_state: "fresh", reasons: ["injection_flagged"], retrievers: ["keyword"],
        flagged: true, untrusted: true, warning: "injection_flagged" },
      { label: "E3", kind: "fact_version", ref: FACT, cited: true, title: "StudySync · deadline: 12 December", source_type: "drive",
        authority: "authoritative_issuer", freshness_state: "fresh", reasons: ["current_value"], retrievers: ["structured"],
        flagged: false, untrusted: false, warning: null },
    ],
    withheld: 1,
    paths: [
      {
        via: "postgres",
        steps: [
          { rel: "WORKS_ON", source: node("11", "You"), target: node("12", "StudySync", "Project"), claim_status: "current",
            citations: [{ kind: "chunk", ref: PLAN, label: "E1" }] },
        ],
      },
    ],
    paths_dropped: 0,
    retrievers: ["structured", "keyword", "semantic", "graph"],
    flags: ["graph_unavailable"],
    disclosures: ["missing_access"],
    blocked: [{ reason: "excluded", unit: "source", count: 1 }],
    why_not: [{ label: "E3", kind: "fact_version", ref: FACT }],
    model_calls: 0,
    ...overrides,
  };
}

const WHY_NOT: WhyNot = {
  kind: "fact_version",
  ref: FACT,
  chosen: { value: "12 December", claim_status: "current", reason_code: "NEWER_EQUAL_AUTHORITY" },
  alternatives: [
    { kind: "fact_version", ref: OLD, relation: "replaced", reason_code: "NEWER_EQUAL_AUTHORITY", value: "10 December",
      claim_status: "superseded", by_you: false,
      sources: [{ kind: "chunk", ref: PLAN, title: "Project plan", version_no: 1, is_current_version: false }] },
  ],
  model_calls: 0,
};

// jsdom has no modal dialogs: opening one only sets the open attribute.
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

describe("ExplanationPanel", () => {
  it("shows the evidence, flagged warnings, cited graph paths, retrievers and the graph flag", async () => {
    mockApi({ "GET /api/v1/answers/m2/explanation": { status: 200, body: explanation() } });
    renderWithQuery(<ExplanationPanel messageId="m2" onClose={() => {}} onOpenEvidence={() => {}} />);
    expect(await screen.findByRole("heading", { name: "Evidence used" })).toBeInTheDocument();
    expect(screen.getByText("Project plan v2 (Drive) · current · an official document")).toBeInTheDocument();
    expect(screen.getByText("Flagged: contains instructions; not used as the only support.")).toBeInTheDocument();
    expect(screen.getByText(/1 item is no longer available/)).toBeInTheDocument();
    const paths = screen.getByRole("heading", { name: "How the pieces connect" }).parentElement!;
    expect(within(paths).getByText("works on")).toBeInTheDocument();
    expect(within(paths).getByRole("button", { name: "Evidence E1: open it" })).toBeInTheDocument();
    expect(screen.getByText("Retrievers: structured · keyword · semantic · graph")).toBeInTheDocument();
    expect(screen.getByText("(graph unavailable: answered from PostgreSQL paths)")).toBeInTheDocument();
    expect(screen.getByText(/Some of your sources could not be used/)).toBeInTheDocument();
    expect(screen.getByText("Not used: 1 source excluded.")).toBeInTheDocument();
  });

  it("opens a recorded Why-not with its reason and sources", async () => {
    const calls = mockApi({
      "GET /api/v1/answers/m2/explanation": { status: 200, body: explanation() },
      [`GET /api/v1/why-not/fact_version/${FACT}`]: { status: 200, body: WHY_NOT },
    });
    const opened = vi.fn();
    renderWithQuery(<ExplanationPanel messageId="m2" onClose={() => {}} onOpenEvidence={opened} />);
    const user = userEvent.setup();
    const toggle = await screen.findByRole("button", { name: /Why not something else\? \(E3\)/ });
    expect(calls.some((c) => c.path.startsWith("/api/v1/why-not"))).toBe(false); // fetched when opened
    await user.click(toggle);
    expect(await screen.findByText(/“10 December” is the earlier version, replaced\. Recorded reason: newer information\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Why not 10 December?" })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Evidence Project plan v1: open it" }));
    expect(opened).toHaveBeenCalledWith({ kind: "chunk", ref: PLAN, label: "Evidence Project plan v1" });
  });

  it("has no Why-not link when nothing was recorded, and no graph line when the graph was up", async () => {
    mockApi({
      "GET /api/v1/answers/m2/explanation": {
        status: 200,
        body: explanation({ why_not: [], flags: [], paths: [], disclosures: [], blocked: [], withheld: 0 }),
      },
    });
    renderWithQuery(<ExplanationPanel messageId="m2" onClose={() => {}} onOpenEvidence={() => {}} />);
    expect(await screen.findByRole("heading", { name: "Evidence used" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Why not/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/graph unavailable/)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "How the pieces connect" })).not.toBeInTheDocument();
  });
});
