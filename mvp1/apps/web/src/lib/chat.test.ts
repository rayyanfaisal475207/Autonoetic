import { describe, expect, it } from "vitest";

import { abstention, parseSse } from "@/lib/chat";
import { basis, factTitle, reasonText, versionStatus } from "@/lib/memory";

describe("parseSse", () => {
  it("splits complete frames and keeps the incomplete tail", () => {
    const buffer =
      'event: run.status\ndata: {"event":"run.status","stage":"retrieving"}\n\n' +
      ": keep-alive\n\n" +
      'event: answer.delta\ndata: {"event":"answer.delta","text":"It is';
    const { events, rest } = parseSse(buffer);
    expect(events).toEqual([{ event: "run.status", stage: "retrieving" }]);
    expect(rest).toContain("answer.delta");
  });

  it("ignores a malformed frame", () => {
    expect(parseSse("data: {nope\n\n").events).toEqual([]);
  });
});

describe("words for the user", () => {
  it("names what an abstention is missing and how to fix it", () => {
    expect(abstention("no_relevant_evidence").action?.href).toBe("/documents");
    expect(abstention("unsupported").text).toMatch(/couldn't support/);
    expect(abstention(undefined).text).toBe("Your sources don't state this.");
    expect(abstention("model_unavailable").text).toMatch(/model is unavailable/); // REQ-4.22-06
  });

  it("describes facts in words, never only colour", () => {
    expect(factTitle({ subject: { id: "e", name: "CS-401", entity_type: "project", is_self: false }, qualifier: "midterm", predicate: "event_time" }))
      .toBe("CS-401 midterm · time");
    expect(basis({ created_by: "user", verification: "user_confirmed", source_authority: "user_correction" })).toBe("Your correction");
    expect(basis({ created_by: "system", verification: "unverified", source_authority: "authoritative_issuer" }))
      .toBe("Stated in an official document");
    const now = new Date("2026-03-20T00:00:00Z");
    expect(versionStatus({ claim_status: "current", stale_after: "2026-03-01T00:00:00Z", valid_until: null }, now).text)
      .toBe("May be out of date");
    expect(versionStatus({ claim_status: "disputed", stale_after: null, valid_until: null }, now).tone).toBe("warning");
    expect(reasonText("MISSING_FROM_NEW_VERSION")).toBe("no longer in the document");
  });
});
