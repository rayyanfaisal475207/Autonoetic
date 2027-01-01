import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { modeText } from "./briefs";

// REQ-4.22-06: a brief the gateway's template step gave says plainly that no AI text was
// written, in the words of the versioned template (config/models/template-replies-v1.json).
const TEMPLATES = resolve(
  __dirname,
  "../../../../config/models/template-replies-v1.json",
);

describe("the brief shell template", () => {
  it("is what a template brief says", () => {
    const config = JSON.parse(readFileSync(TEMPLATES, "utf-8")) as {
      templates: { brief_shell: { text: string } };
    };
    expect(modeText("template")).toBe(config.templates.brief_shell.text);
    expect(modeText("template")).toContain("no AI text was written");
    expect(modeText("model")).toBeNull();
  });
});
