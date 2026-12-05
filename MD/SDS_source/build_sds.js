const fs = require("fs");
const path = require("path");
const L = require("./lib");
const { D, C, FONT } = L;
const { Document, Packer, Header, Footer, Paragraph, TextRun, AlignmentType, PageNumber, PageOrientation, LevelFormat, BorderStyle, TabStopType } = D;
const c1 = require("./content1"), c2 = require("./content2"), c3 = require("./content3"), c4 = require("./content4");

const c5 = require("./content5");
const body = [
  ...c1.control(), ...c1.toc(), ...c1.s1(),
  ...c5.drivers(), ...c1.s2(), ...c1.s3(),
  ...c2.s4(), ...c5.ai(),
  ...c2.s5().slice(0, -1), ...c5.evolution(), L.PORTRAIT,
  ...c3.s6(), ...c5.apiver(),
  ...c3.s7(), ...c3.s8(), ...c5.ops(), ...c3.s9(), ...c5.release(),
  ...c4.s10(), ...c5.evalDesign(), ...c4.s12(),
  ...c5.delivery(), ...c5.decisions(),
];
const apx = [...c4.appendices(), ...c5.templateRationale()]; // built last so figure/table lists are complete

const mkHeader = () => new Header({ children: [new Paragraph({
  border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: C.accent, space: 4 } },
  children: [new TextRun({ text: "SOFTWARE DESIGN SPECIFICATION", bold: true, size: 14, color: C.accent })] })] });
const mkFooter = (pos) => new Footer({ children: [new Paragraph({
  tabStops: [{ type: TabStopType.RIGHT, position: pos }],
  border: { top: { style: BorderStyle.SINGLE, size: 4, color: C.border, space: 4 } },
  children: [
    new TextRun({ text: "SOFTWARE DESIGN SPECIFICATION | AUTONOETIC", size: 14, color: C.grey }),
    new TextRun({ children: ["\tPage ", PageNumber.CURRENT, " of ", PageNumber.TOTAL_PAGES], size: 14, color: C.grey }),
  ] })] });

const page = { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134, header: 567, footer: 567 } };
function splitSections(items) {
  const out = []; let cur = [], land = false;
  const flush = () => {
    if (!cur.length) return;
    const pg = land ? { ...page, size: { ...page.size, orientation: PageOrientation.LANDSCAPE } } : page;
    out.push({ properties: { page: pg }, headers: { default: mkHeader() }, footers: { default: mkFooter(land ? 14570 : 9638) }, children: cur });
    cur = [];
  };
  for (const it of items) {
    if (it && it.__section) { flush(); land = it.__section === "landscape"; continue; }
    cur.push(it);
  }
  flush();
  return out;
}
const doc = new Document({
  creator: "Autonoetic project team", title: "Autonoetic Software Design Specification",
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: 20, color: C.text } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 34, bold: true, color: C.navy },
        paragraph: { spacing: { before: 120, after: 200 }, keepNext: true, outlineLevel: 0,
          border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: C.navy, space: 4 } } } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 24, bold: true, color: C.accent },
        paragraph: { spacing: { before: 240, after: 100 }, keepNext: true, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 21, bold: true, color: C.navy },
        paragraph: { spacing: { before: 180, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: { config: [
    { reference: "bullets", levels: [
      { level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 400, hanging: 240 } } } },
      { level: 1, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 800, hanging: 240 } } } } ] },
    { reference: "num1", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 400, hanging: 280 } } } }] },
  ] },
  sections: [
    { properties: { page }, children: c1.cover() },
    ...splitSections([...body, ...apx]),
  ],
});
const out = path.join(__dirname, "..", process.argv[2] || "18080_Autonoetic_SDS_v1.0.docx");
fs.writeFileSync(path.join(__dirname, "figorder.json"), JSON.stringify(L.figOrder));
Packer.toBuffer(doc).then((b) => { fs.writeFileSync(out, b); console.log("wrote", out, b.length); });
