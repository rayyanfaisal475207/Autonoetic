import { describe, expect, it } from "vitest";

import { blockedText, disclosureText, relationText, whyNotText, whyNotTitle } from "./explanation";

describe("explanation text", () => {
  it("words graph edges, disclosures and blocked sources", () => {
    expect(relationText("WORKS_ON")).toBe("works on");
    expect(relationText("SOME_NEW_EDGE")).toBe("some new edge");
    expect(disclosureText("stale")).toMatch(/out of date/);
    expect(
      blockedText([
        { reason: "excluded", unit: "source", count: 2 },
        { reason: "excluded", unit: "item", count: 5 },
      ]),
    ).toBe("2 sources excluded");
  });

  it("states only the recorded reason for a Why-not", () => {
    const replaced = { kind: "chunk", ref: "r", relation: "replaced", reason_code: "NEWER_DOCUMENT_VERSION", version_no: 1 } as const;
    expect(whyNotTitle(replaced)).toBe("Why not version 1?");
    expect(whyNotText(replaced)).toBe("Version 1 is the earlier version, replaced. Recorded reason: a newer version of the same document.");
    const runnerUp = { kind: "fact_version", ref: "r", relation: "runner_up", reason_code: "HIGHER_AUTHORITY", value: "Hall C" } as const;
    expect(whyNotText(runnerUp)).toBe("“Hall C” was considered and not chosen. Recorded reason: from a more authoritative source.");
  });
});
