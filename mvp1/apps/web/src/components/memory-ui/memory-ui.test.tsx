import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AbstainCard } from "@/components/memory-ui/abstain-card";
import { ChangeDiff } from "@/components/memory-ui/change-diff";
import { CitationChip, previewText } from "@/components/memory-ui/citation-chip";
import { EvidenceQuote } from "@/components/memory-ui/evidence-quote";
import { PipelineSteps } from "@/components/memory-ui/pipeline-steps";
import { SourceBadge, sourceKind } from "@/components/memory-ui/source";
import { StateBadge } from "@/components/memory-ui/state-badge";
import { SyncStatus } from "@/components/memory-ui/sync-status";
import { TimeRail } from "@/components/memory-ui/time-rail";
import { TrustMeter, trustLevel } from "@/components/memory-ui/trust-meter";
import { Avatar, initials, nameHue } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { expectAccessible } from "@/test/axe";

describe("StateBadge", () => {
  it("always says the state in words, with the fixed vocabulary", () => {
    render(
      <p>
        <StateBadge state="current" />
        <StateBadge state="earlier">Earlier · until 14 Mar</StateBadge>
        <StateBadge state="possible">Owner unclear</StateBadge>
        <StateBadge state="conflict" />
        <StateBadge state="excluded">Not used: not selected</StateBadge>
        <StateBadge state="former" />
      </p>,
    );
    for (const text of ["Current", "Earlier · until 14 Mar", "Owner unclear", "Sources disagree", "Not used: not selected", "Former"]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
  });
});

describe("CitationChip", () => {
  it("is a button named by its caller that opens the evidence with Enter", async () => {
    const open = vi.fn();
    render(<CitationChip label="1" aria-label="Citation 1: open the evidence" sourceType="upload" onClick={open} />);
    const chip = screen.getByRole("button", { name: "Citation 1: open the evidence" });
    chip.focus();
    await userEvent.keyboard("{Enter}");
    expect(open).toHaveBeenCalledOnce();
    await expectAccessible();
  });

  it("previews the source on focus, cut to 140 characters", async () => {
    const long = "The midterm exam is on Saturday 14 March 2026, 09:00 in Hall B. ".repeat(4);
    render(
      <CitationChip
        label="1"
        aria-label="Citation 1: open the evidence"
        preview={{ title: "CS-401 syllabus", date: "6 Jan", text: long }}
      />,
    );
    await userEvent.tab();
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("CS-401 syllabus");
    expect(previewText(long).length).toBeLessThanOrEqual(141);
    expect(previewText("short text")).toBe("short text");
  });
});

describe("EvidenceQuote", () => {
  it("highlights exactly the cited span", () => {
    const text = "CS-401\n\nThe midterm exam is on Saturday 14 March 2026.";
    const start = text.indexOf("The midterm");
    render(<EvidenceQuote sourceType="upload" title="CS-401 syllabus" meta="version 2 · page 3" text={text} highlightStart={start} highlightEnd={text.length} />);
    expect(document.querySelector("mark")).toHaveTextContent("The midterm exam is on Saturday 14 March 2026.");
    expect(screen.getByText("CS-401 syllabus")).toBeInTheDocument();
  });

  it("shows the text without a mark when there is no span", () => {
    render(<EvidenceQuote title="Note" text="Plain text" />);
    expect(document.querySelector("mark")).toBeNull();
    expect(screen.getByText("Plain text")).toBeInTheDocument();
  });
});

describe("TimeRail", () => {
  it("lists every version in order with its state", async () => {
    render(
      <TimeRail
        label="History of the midterm date"
        items={[
          { id: "v2", value: "28 March", state: "current", when: "Corrected 12 Jan" },
          { id: "v1", value: "14 March", state: "earlier", stateText: "Earlier · until 12 Jan" },
        ]}
      />,
    );
    const items = within(screen.getByRole("list", { name: "History of the midterm date" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("28 March");
    expect(items[0]).toHaveTextContent("Current");
    expect(items[1]).toHaveTextContent("Earlier · until 12 Jan");
    await expectAccessible();
  });
});

describe("ChangeDiff", () => {
  it("reads as earlier, then now, without striking the earlier value through", () => {
    const { container } = render(<ChangeDiff earlier="10 Dec" current="12 Dec" />);
    expect(container).toHaveTextContent("Earlier: 10 Dec");
    expect(container).toHaveTextContent("now 12 Dec");
    expect(container.querySelector("s, del, .line-through")).toBeNull();
  });
});

describe("TrustMeter", () => {
  it("says the level and the percentage", () => {
    expect(trustLevel(0.3)).toBe("low");
    expect(trustLevel(0.58)).toBe("medium");
    expect(trustLevel(0.7)).toBe("high");
    render(<TrustMeter value={0.58} />);
    expect(screen.getByText("Explanation trust: medium (58%)")).toBeInTheDocument();
  });
});

describe("AbstainCard", () => {
  it("says what is missing and offers the fix", async () => {
    render(
      <AbstainCard missing={["a document or event that gives the date"]} actions={<a href="/documents">Add a document</a>}>
        Your sources don&apos;t say when the pilot starts.
      </AbstainCard>,
    );
    expect(screen.getByText("Your sources don't say.")).toBeInTheDocument();
    expect(screen.getByText(/a document or event that gives the date/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add a document" })).toBeInTheDocument();
    await expectAccessible();
  });
});

describe("PipelineSteps", () => {
  it("marks the current step and says which steps are done", () => {
    render(<PipelineSteps current={2} />);
    const list = screen.getByRole("list", { name: "Processing" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(within(list).getByText("Extracted").closest("li")).toHaveAttribute("aria-current", "step");
    expect(list).toHaveTextContent("Parsed (done)");
  });

  it("shows a failure at its step", () => {
    render(<PipelineSteps current={1} failed />);
    expect(screen.getByRole("list", { name: "Processing" })).toHaveTextContent("Parsed (failed)");
  });
});

describe("Sources, sync and avatars", () => {
  it("maps the API's source types to the design's kinds", () => {
    expect(sourceKind("gmail")).toBe("email");
    expect(sourceKind("eml")).toBe("email");
    expect(sourceKind("google_drive")).toBe("drive");
    expect(sourceKind("gcal_calendar")).toBe("calendar");
    expect(sourceKind("user")).toBe("correction");
    expect(sourceKind(null)).toBe("document");
    render(<SourceBadge type="drive" />);
    expect(screen.getByText("Drive file")).toBeInTheDocument();
  });

  it("states sync status in words", () => {
    render(<SyncStatus state="reconnect" lastSynced="last synced 3 min ago" />);
    expect(screen.getByText("Needs reconnect")).toBeInTheDocument();
    expect(screen.getByText("last synced 3 min ago")).toBeInTheDocument();
  });

  it("derives initials and a stable hue from a name", () => {
    expect(initials("Dr. Ayesha Malik")).toBe("AM");
    expect(initials("sara@vendor.example.com")).toBe("S");
    expect(initials("Ali Khan")).toBe("AK");
    expect(nameHue("Ali Khan")).toBe(nameHue("Ali Khan"));
    const { container } = render(<Avatar name="Ali Khan" />);
    expect(container.firstChild).toHaveAttribute("aria-hidden", "true");
  });
});

describe("Base states and buttons", () => {
  it("an error state is announced and retries", async () => {
    const retry = vi.fn();
    render(<ErrorState title="Facts couldn't load" description="Something went wrong on our side." onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Facts couldn't load");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("an empty state has a title, a sentence and an action", async () => {
    render(<EmptyState illustration="documents" title="No documents yet" description="Upload one to start." action={<Button>Upload</Button>} />);
    expect(screen.getByText("No documents yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload" })).toBeInTheDocument();
    await expectAccessible();
  });

  it("a loading button keeps its name and says it is busy", () => {
    render(<Button loading>Save correction</Button>);
    const button = screen.getByRole("button", { name: "Save correction" });
    expect(button).toHaveAttribute("aria-busy", "true");
  });
});
