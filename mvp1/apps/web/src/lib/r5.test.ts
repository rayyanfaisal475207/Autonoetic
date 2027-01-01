import { describe, expect, it } from "vitest";

import { slotWords } from "@/lib/chat";
import { extractionView } from "@/lib/documents";
import { disclosureText } from "@/lib/explanation";
import { TRIGGER_TEXT } from "@/lib/plans";
import { ITEM_KINDS, periodRange } from "@/lib/remembered";

describe("R5: answers name what is missing (REQ-4.9-07)", () => {
  it("puts each missing slot in plain words", () => {
    expect(slotWords(["time", "place"])).toEqual(["the date or time", "the place"]);
    expect(slotWords(["contact"])).toEqual(["the contact details"]);
    expect(slotWords([])).toEqual([]);
    expect(slotWords(undefined)).toEqual([]);
  });

  it("discloses a partial answer's missing slot", () => {
    expect(disclosureText("missing_place")).toBe("Nothing found states the place you asked about.");
    expect(disclosureText("missing_status")).toBe("Nothing found states its current status.");
  });
});

describe("R5: extraction status on the documents screen (REQ-4.7-03)", () => {
  it("shows a partial or failed extraction, and nothing for a successful one", () => {
    expect(extractionView({ extraction_status: "partial", extraction_error: null })?.tone).toBe("warning");
    expect(extractionView({ extraction_status: "failed", extraction_error: "ModelError" })?.tone).toBe("bad");
    expect(extractionView({ extraction_status: "succeeded", extraction_error: null })).toBeNull();
    expect(extractionView({ extraction_status: null, extraction_error: null })).toBeNull();
  });
});

describe("R5: the memory list's filters (REQ-4.11-01)", () => {
  it("offers every memory kind", () => {
    expect(ITEM_KINDS.map((k) => k.value)).toEqual(["fact", "preference", "interest", "observation", "document_summary"]);
  });

  it("turns a period into whole-day bounds", () => {
    const now = new Date("2027-01-15T18:30:00Z");
    expect(periodRange("all", now)).toEqual({});
    expect(periodRange("week", now)).toEqual({ since: "2027-01-08T00:00:00.000Z" });
    expect(periodRange("month", now).since).toBe("2026-12-16T00:00:00.000Z");
  });
});

describe("R5: plans re-evaluated on a fact change (REQ-4.7-16)", () => {
  it("says why the plan was made again", () => {
    expect(TRIGGER_TEXT.evidence_changed).toBe("something the plan relied on changed");
  });
});
