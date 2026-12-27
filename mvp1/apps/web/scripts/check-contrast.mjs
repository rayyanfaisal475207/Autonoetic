#!/usr/bin/env node
// Checks the colour tokens in src/app/globals.css against WCAG 2.2 AA in both themes
// (redesign plan §4.1): 4.5:1 for text pairs, 3:1 for icons, focus rings and large text.
// Usage: node scripts/check-contrast.mjs   (exit code 1 when a pair fails)
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(join(here, "..", "src", "app", "globals.css"), "utf8");

/** Declarations of the first block that starts with `selector {`. */
function block(selector) {
  const start = css.indexOf(`${selector} {`);
  if (start < 0) throw new Error(`no block ${selector}`);
  let depth = 0;
  let i = css.indexOf("{", start);
  const open = i;
  for (; i < css.length; i += 1) {
    if (css[i] === "{") depth += 1;
    if (css[i] === "}") {
      depth -= 1;
      if (depth === 0) break;
    }
  }
  const vars = {};
  for (const match of css.slice(open + 1, i).matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) vars[match[1]] = match[2].trim();
  return vars;
}

const light = block(":root");
const themes = { light, dark: { ...light, ...block(':root[data-theme="dark"]') } };

function resolve(vars, value, depth = 0) {
  if (depth > 10) throw new Error(`var() cycle at ${value}`);
  const ref = /^var\((--[\w-]+)\)$/.exec(value);
  return ref ? resolve(vars, vars[ref[1]], depth + 1) : value;
}

/** oklch(L C h [/ a]) → sRGB 0..1 with alpha. */
function oklch(value) {
  const m = /^oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*(?:\/\s*([\d.]+)(%?))?\s*\)$/.exec(value);
  if (!m) throw new Error(`not an oklch colour: ${value}`);
  const [L, C, h] = [Number(m[1]), Number(m[2]), (Number(m[3]) * Math.PI) / 180];
  const alpha = m[4] === undefined ? 1 : Number(m[4]) / (m[5] ? 100 : 1);
  const a = C * Math.cos(h);
  const b = C * Math.sin(h);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const mm = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear = [
    4.0767416621 * l - 3.3077115913 * mm + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * mm - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * mm + 1.707614701 * s,
  ].map((c) => Math.min(1, Math.max(0, c)));
  const gamma = linear.map((c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055));
  return { rgb: gamma, alpha };
}

function over(top, bottom) {
  return top.rgb.map((c, i) => c * top.alpha + bottom[i] * (1 - top.alpha));
}

function luminance(rgb) {
  const [r, g, b] = rgb.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(vars, fg, bg) {
  const background = oklch(resolve(vars, vars[bg]));
  const base = over(background, [1, 1, 1]);
  const text = over(oklch(resolve(vars, vars[fg])), base);
  const [hi, lo] = [luminance(text), luminance(base)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const TEXT = 4.5;
const NON_TEXT = 3;
const surfaces = ["--background", "--card", "--muted", "--surface-sunken"];
const pairs = [
  ...surfaces.map((bg) => ["--foreground", bg, TEXT]),
  ...surfaces.map((bg) => ["--muted-foreground", bg, TEXT]),
  ["--foreground", "--accent", TEXT],
  ["--foreground", "--secondary", TEXT],
  ["--popover-foreground", "--popover", TEXT],
  ["--muted-foreground", "--accent", TEXT],
  ["--primary", "--background", TEXT],
  ["--primary", "--card", TEXT],
  ["--primary-foreground", "--primary", TEXT],
  ["--primary-soft-foreground", "--primary-soft", TEXT],
  ["--primary", "--primary-soft", TEXT],
  ["--foreground", "--primary-soft", TEXT],
  ["--evidence", "--background", TEXT],
  ["--evidence", "--card", TEXT],
  ["--evidence", "--evidence-soft", TEXT],
  ["--highlight-foreground", "--highlight", TEXT],
  ["--destructive", "--background", TEXT],
  ["--destructive", "--card", TEXT],
  ["--destructive-foreground", "--destructive", TEXT],
  ["--warning", "--card", TEXT],
  ["--warning", "--background", TEXT],
  ["--background", "--warning", TEXT],
  ...["current", "earlier", "possible", "conflict", "excluded"].flatMap((s) => [
    [`--state-${s}`, `--state-${s}-soft`, TEXT],
    [`--state-${s}`, "--card", TEXT],
    [`--state-${s}`, "--background", TEXT],
  ]),
  ...["document", "email", "drive", "calendar", "task", "chat"].flatMap((s) => [
    [`--source-${s}`, "--card", NON_TEXT],
    [`--source-${s}`, "--muted", NON_TEXT],
  ]),
  ["--ring", "--background", NON_TEXT],
  ["--ring", "--card", NON_TEXT],
];

let failed = 0;
for (const [theme, vars] of Object.entries(themes)) {
  for (const [fg, bg, min] of pairs) {
    const value = ratio(vars, fg, bg);
    const ok = value >= min;
    if (!ok) failed += 1;
    if (!ok || process.argv.includes("--verbose")) {
      console.log(`${ok ? "ok  " : "FAIL"} ${theme.padEnd(5)} ${fg} on ${bg}: ${value.toFixed(2)} (needs ${min})`);
    }
  }
}
console.log(failed ? `${failed} pair(s) below WCAG 2.2 AA.` : `All ${pairs.length * 2} pairs meet WCAG 2.2 AA in light and dark.`);
process.exit(failed ? 1 : 0);
