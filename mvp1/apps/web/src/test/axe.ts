import axe from "axe-core";
import { expect } from "vitest";

/**
 * WCAG 2.2 AA checks (axe) on rendered components. jsdom has no layout, so colour contrast is
 * checked in the Playwright runs (e2e/, same tags) instead.
 */
export async function expectAccessible(root: Element = document.body): Promise<void> {
  const results = await axe.run(root, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
    rules: { "color-contrast": { enabled: false } },
  });
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`)).toEqual([]);
}
