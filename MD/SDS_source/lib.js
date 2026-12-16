// Helpers for building the Autonoetic SDS with docx-js in the template's style.
const path = require("path");
const fs = require("fs");
const D = require(process.env.DOCX_MODULE || "docx");
const {
  Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType,
  AlignmentType, HeadingLevel, BorderStyle, ImageRun, PageBreak,
} = D;

const C = {
  navy: "17324D", accent: "2E6F95", text: "243342", label: "E8F0F7",
  zebra: "F5F8FB", border: "B8C7D6", grey: "6B7785", done: "2E7D32",
  amber: "B26A00", red: "B3261E",
};
const FONT = "Arial";
const CONTENT_W = 9638; // A4 width 11906 - 2 x 1134 margins

// Printed figure numbers follow the order FIG() is called in the content files.
const FIGMAP = (() => {
  const f = path.join(__dirname, "figorder.json");
  const order = fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, "utf8")) : [];
  const map = {};
  order.forEach((fileNo, i) => { map[fileNo] = i + 1; });
  return map;
})();
const figOrder = [];
const refs = (s) => s.replace(/\b(Fig\.|Figure) (\d+)(?!\d|:)/g, (m, w, n) => `${w} ${FIGMAP[Number(n)] ?? n}`);

function runs(text, base = {}, raw = false) {
  // Inline **bold** and `code` markup.
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m;
  const s = raw ? String(text) : refs(String(text));
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(new TextRun({ text: s.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), ...base, bold: true }));
    else out.push(new TextRun({ text: t.slice(1, -1), ...base, font: "Consolas", size: (base.size || 20) - 2 }));
    last = m.index + t.length;
  }
  if (last < s.length) out.push(new TextRun({ text: s.slice(last), ...base }));
  return out;
}

const P = (text, opts = {}) => new Paragraph({
  children: runs(text, opts.run || {}, opts.raw),
  spacing: { after: opts.after ?? 100, before: opts.before ?? 0, line: 276 },
  alignment: opts.align,
  keepNext: opts.keepNext,
});
// Headings written with a leading number ("4.1 Foo") are renumbered by position,
// so sections can be reordered; headings without a number stay unnumbered.
const NUMRE = /^\d+(\.\d+)*\.?\s+/;
const ctr = [0, 0, 0];
function numbered(level, t) {
  if (!NUMRE.test(t)) return t;
  ctr[level - 1] += 1;
  for (let i = level; i < 3; i++) ctr[i] = 0;
  const n = ctr.slice(0, level).join(".") + (level === 1 ? "." : "");
  return `${n} ${t.replace(NUMRE, "")}`;
}
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(numbered(1, t))], pageBreakBefore: true });
const H1n = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(numbered(1, t))] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(numbered(2, t))] });
const H3 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(numbered(3, t))] });
const B = (text, level = 0) => new Paragraph({
  children: runs(text), numbering: { reference: "bullets", level },
  spacing: { after: 60, line: 264 },
});
const N = (text, ref = "num1") => new Paragraph({
  children: runs(text), numbering: { reference: ref, level: 0 },
  spacing: { after: 60, line: 264 },
});
const Note = (text) => new Paragraph({
  children: runs(text, { italics: true, color: C.accent, size: 19 }),
  spacing: { after: 120, before: 40 },
  border: { left: { style: BorderStyle.SINGLE, size: 18, color: C.accent, space: 8 } },
  indent: { left: 160 },
});

const bdr = { style: BorderStyle.SINGLE, size: 4, color: C.border };
const borders = { top: bdr, bottom: bdr, left: bdr, right: bdr };

function cell(text, w, o = {}) {
  const lines = Array.isArray(text) ? text : [text];
  return new TableCell({
    borders, width: { size: w, type: WidthType.DXA },
    shading: o.fill ? { fill: o.fill, type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 50, bottom: 50, left: 90, right: 90 },
    columnSpan: o.span,
    children: lines.map((l) => new Paragraph({
      children: runs(l, { size: o.size || 17, bold: o.bold, color: o.color }),
      spacing: { after: 20, line: 240 },
    })),
  });
}

// Table with header row. widths are relative weights; scaled to CONTENT_W.
function T(headers, rows, weights, o = {}) {
  const n = headers ? headers.length : rows[0].length;
  const wts = weights || Array(n).fill(1);
  const sum = wts.reduce((a, b) => a + b, 0);
  const total = o.width || CONTENT_W;
  let ws = wts.map((x) => Math.floor((x / sum) * total));
  ws[ws.length - 1] += total - ws.reduce((a, b) => a + b, 0);
  const trs = [];
  if (headers) trs.push(new TableRow({
    tableHeader: true, cantSplit: true,
    children: headers.map((h, i) => cell(h, ws[i], { fill: "FFFFFF", bold: true, color: C.text, size: 17 })),
  }));
  rows.forEach((r, ri) => trs.push(new TableRow({
    cantSplit: true,
    children: r.map((c, i) => cell(c, ws[i], {
      fill: o.labelCol && i === 0 ? C.label : (ri % 2 ? C.zebra : undefined),
      bold: o.labelCol && i === 0,
    })),
  })));
  return [new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: ws, rows: trs }),
    new Paragraph({ children: [], spacing: { after: 100 } })];
}

// Two-column key/value table (label cells shaded).
const KV = (pairs, weights = [1, 3]) => T(null, pairs, weights, { labelCol: true });

let figNo = 0;
const figures = [];
function FIG(file, caption, maxH = 8.3, maxW = 6.69, landscape = false) {
  if (landscape) { maxW = 9.6; maxH = Math.min(maxH, 5.6); }
  const p = path.join(__dirname, "diagrams", file);
  const buf = fs.readFileSync(p);
  const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20);
  let wi = maxW, hi = (h / w) * wi;
  if (hi > maxH) { hi = maxH; wi = (w / h) * hi; }
  figNo += 1;
  figOrder.push(Number(file.slice(3, 5)));
  figures.push(`Figure ${figNo}: ${caption}`);
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ type: "png", data: buf,
        transformation: { width: Math.round(wi * 96), height: Math.round(hi * 96) },
        altText: { title: caption, description: caption, name: file } })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER, spacing: { after: 200 },
      children: [new TextRun({ text: `Figure ${figNo}: `, bold: true, size: 18, color: C.navy }),
        new TextRun({ text: caption, italics: true, size: 18, color: C.text })],
    }),
  ];
}
let tabNo = 0;
const tables = [];
function CAP(caption) {
  tabNo += 1;
  tables.push(`Table ${tabNo}: ${caption}`);
  return new Paragraph({
    keepNext: true, spacing: { before: 120, after: 60 },
    children: [new TextRun({ text: `Table ${tabNo}: `, bold: true, size: 18, color: C.navy }),
      new TextRun({ text: caption, italics: true, size: 18, color: C.text })],
  });
}
const BR = () => new Paragraph({ children: [new PageBreak()] });

const LANDSCAPE = { __section: "landscape" }, PORTRAIT = { __section: "portrait" };
// Title page in the layout of the SRS cover (NUST logo, centred text).
function COVER(title, version) {
  const c = (text, after, o = {}) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after, before: o.before },
    children: text ? [new TextRun({ text, size: o.size || 24, bold: o.bold, color: o.color === undefined ? "0B4F7C" : o.color || undefined })] : [] });
  const logo = fs.readFileSync(path.join(__dirname, "nust_logo.png"));
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 480, after: 200 },
      children: [new ImageRun({ type: "png", data: logo, transformation: { width: 125, height: 125 },
        altText: { title: "NUST logo", description: "NUST logo", name: "nust_logo.png" } })] }),
    c("National University of Sciences & Technology (NUST)", 40, { size: 28 }),
    c("School of Electrical Engineering and Computer Science (SEECS)", 40, { size: 28 }),
    c("Department of Computing", 480, { size: 28 }),
    c("Final Year Project", 360, { size: 32 }),
    c(title, 360, { size: 48, bold: true }),
    c("For", 360, { size: 28 }),
    c("Autonoetic", 120, { size: 48, bold: true }),
    c("An Intelligent Personal World-Model System", 560, { size: 28 }),
    c(`Version ${version}`, 560, { size: 32 }),
    c("Team Members", 60, { bold: true, color: null }),
    c("Zarsham Waleed (Reg. No. 466539)", 40, { color: null }),
    c("Muhammad Rayyan Faisal (Reg. No. 475207)", 0, { color: null }),
    c("", 240),
    c("Supervisor", 60, { bold: true, color: null }),
    c("Dr Seemab Latif", 200, { color: null }),
    c("Co-advisor", 60, { bold: true, color: null }),
    c("Dr Naima Iltaf", 480, { color: null }),
    c("Date of preparation: 6 December 2026", 0, { size: 26 }),
  ];
}

module.exports = { COVER, figOrder, LANDSCAPE, PORTRAIT, FIGMAP, D, C, FONT, CONTENT_W, P, H1, H1n, H2, H3, B, N, Note, T, KV, FIG, CAP, BR, runs, cell, figures, tables };
