"""DS3 RPWC renders (mvp1/README.md §5.5 and §6 step M2, E01).

Fifteen renders of the RPWC v2 markdown documents complete DS3's 60 files. RPWC v2 has twelve
documents (ten Drive files, the uploaded meeting notes and the assistant policy brief), so the
three documents with the most structure (the policy brief, handbook v2 and the Chapter 3 outline)
are rendered twice, as PDF and as DOCX. The mix is 6 PDF, 6 DOCX and 3 TXT:

* **PDF** (ReportLab): real headings, list items with a hanging indent, real tables (grid,
  shaded bold header row, wrapped cells), a running header and a "Page n of N" footer.
* **DOCX** (python-docx): ``Heading 1`` / ``Heading 2``, list items in the ``List Paragraph``
  style, ``Table Grid`` tables with a bold header row marked as a repeating header, a header part
  and a footer with ``PAGE`` / ``NUMPAGES`` fields.
* **TXT**: plain text with markdown-style ``#`` headings, one block per paragraph, table rows as
  ``cell | cell`` lines.

List markers are written as text ("- ", "1. "), as in the markdown, so all three formats carry
the same characters. The YAML front matter is document metadata: it becomes the file's title
property, not body text. Inline ``**bold**`` becomes bold text; a ``---`` rule is dropped.

**Gold transcript convention:** the same as the layout-hard files (``layout.py`` and
``docs/evidence/ds3.md``): body blocks in reading order joined by a blank line, list items with
their marker, each table row as its cells joined by ``" | "``, no running headers, footers or
page numbers.

Decision A10: RPWC is a development smoke fixture. These renders are parsing gold (E01) only,
never validation, locked test or acceptance numbers. The sources under ``model-eval/`` are only
read. The output is generated (ignored by git, DVC-tracked) and byte-identical on every build:

    python -m autonoetic_worldgen.rpwc ../model-eval/datasets/RPWC_v2 --out datasets/ds3/rpwc

and is scored with ``python -m autonoetic.parsing.quality datasets/ds3/rpwc``.
"""

import argparse
import hashlib
import io
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any, Literal
from xml.sax.saxutils import escape

import yaml

from autonoetic_worldgen import GENERATOR_VERSION
from autonoetic_worldgen.layout import _field, _numbered_canvas
from autonoetic_worldgen.render import AUTHOR, _normalize_zip
from autonoetic_worldgen.text import BLOCK_SEPARATOR, CELL_SEPARATOR

Format = Literal["pdf", "docx", "txt"]
FIXED_WHEN = datetime(2026, 1, 1)  # DOCX core properties; not an RPWC date
EXCLUDED = "00_RPWC_v2_Design_and_Usage.md"  # evaluator-only design notes, never rendered

# (source path under RPWC_v2, output stem, format), in output order.
RENDERS: tuple[tuple[str, str, Format], ...] = (
    ("policy/assistant_policy.md", "rpwc-assistant-policy", "pdf"),
    ("policy/assistant_policy.md", "rpwc-assistant-policy", "docx"),
    ("drive/fyp_handbook_v2.md", "rpwc-fyp-handbook-v2", "pdf"),
    ("drive/fyp_handbook_v2.md", "rpwc-fyp-handbook-v2", "docx"),
    ("drive/ch3_methodology_outline.md", "rpwc-ch3-methodology-outline", "pdf"),
    ("drive/ch3_methodology_outline.md", "rpwc-ch3-methodology-outline", "docx"),
    ("drive/syllabus_cs471_v1.md", "rpwc-syllabus-cs471-v1", "pdf"),
    ("drive/nexora_churn_dashboard_requirements.md", "rpwc-nexora-churn-requirements", "pdf"),
    ("drive/fyp_proposal_final.md", "rpwc-fyp-proposal-final", "pdf"),
    ("drive/fyp_handbook_v1.md", "rpwc-fyp-handbook-v1", "docx"),
    ("drive/syllabus_cs471_v2.md", "rpwc-syllabus-cs471-v2", "docx"),
    ("drive/db_project_phase2_spec.md", "rpwc-db-project-phase2-spec", "docx"),
    ("uploads/meeting_notes_supervisor_2026-11-19.md", "rpwc-meeting-notes-supervisor", "txt"),
    ("drive/pipeline_notes_hassan_2026-11-16.md", "rpwc-pipeline-notes-hassan", "txt"),
    ("drive/dataset_report_noor_2026-11-14.md", "rpwc-dataset-report-noor", "txt"),
)

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LIST = re.compile(r"^(-|\d{1,3}\.)\s+(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_RULE = re.compile(r"^-{3,}$")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


@dataclass(frozen=True)
class MdBlock:
    kind: Literal["h", "p", "li", "row"]
    text: str  # inline markdown kept (``**bold**``); ``plain`` strips it
    level: int = 0  # heading level
    cells: tuple[str, ...] | None = None

    @property
    def plain(self) -> str:
        if self.cells is not None:
            return CELL_SEPARATOR.join(_strip(c) for c in self.cells)
        return _strip(self.text)


@dataclass(frozen=True)
class RpwcDocument:
    source: str  # path under RPWC_v2
    meta: dict[str, Any]
    blocks: tuple[MdBlock, ...]
    source_sha256: str

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.source)


@dataclass(frozen=True)
class RpwcFile:
    name: str
    fmt: Format
    document: RpwcDocument
    gold: str
    data: bytes


# --- markdown -----------------------------------------------------------------------------------


def _strip(text: str) -> str:
    return _BOLD.sub(r"\1", text)


def _cells(line: str) -> tuple[str, ...]:
    return tuple(c.strip() for c in line.strip().strip("|").split("|"))


def parse_markdown(text: str) -> tuple[dict[str, Any], list[MdBlock]]:
    """Front matter and body blocks of an RPWC markdown document (the subset RPWC uses)."""
    meta: dict[str, Any] = {}
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[0].strip() == "---":
        end = lines.index("---", 1)
        meta = yaml.safe_load("\n".join(lines[1:end])) or {}
        lines = lines[end + 1 :]
    blocks: list[MdBlock] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(MdBlock("p", " ".join(paragraph)))
            paragraph.clear()

    for raw in lines:
        line = raw.strip()
        heading = _HEADING.match(line)
        item = _LIST.match(line)
        if not line or _RULE.match(line):
            flush()
        elif heading:
            flush()
            blocks.append(MdBlock("h", heading.group(2), level=len(heading.group(1))))
        elif line.startswith("|"):
            flush()
            if not _TABLE_SEPARATOR.match(line):
                cells = _cells(line)
                blocks.append(MdBlock("row", CELL_SEPARATOR.join(cells), cells=cells))
        elif item:
            flush()
            blocks.append(MdBlock("li", line))
        else:
            paragraph.append(line)
    flush()
    return meta, blocks


def load_document(rpwc_dir: Path, source: str) -> RpwcDocument:
    if Path(source).name == EXCLUDED:
        raise ValueError(f"{source} is evaluator-only and is never rendered")
    data = (rpwc_dir / source).read_bytes()
    meta, blocks = parse_markdown(data.decode("utf-8"))
    return RpwcDocument(source, meta, tuple(blocks), hashlib.sha256(data).hexdigest())


def gold_text(blocks: tuple[MdBlock, ...]) -> str:
    return BLOCK_SEPARATOR.join(b.plain for b in blocks) + "\n"


def _header(doc: RpwcDocument) -> str:
    return f"RPWC v2 · {doc.title} · synthetic evaluation data"


def _tables(blocks: tuple[MdBlock, ...]) -> list[list[MdBlock]]:
    """Consecutive table rows form one table; every other block stands alone."""
    groups: list[list[MdBlock]] = []
    for block in blocks:
        if block.kind == "row" and groups and groups[-1][0].kind == "row":
            groups[-1].append(block)
        else:
            groups.append([block])
    return groups


# --- PDF ----------------------------------------------------------------------------------------


def _markup(text: str) -> str:
    return _BOLD.sub(r"<b>\1</b>", escape(text))


def render_pdf(doc: RpwcDocument) -> bytes:
    from reportlab import rl_config
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )

    rl_config.invariant = 1
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    item = ParagraphStyle("item", parent=body, leftIndent=18, firstLineIndent=-12)
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=11)
    head_cell = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold")
    headings = {1: styles["Heading1"], 2: styles["Heading2"]}
    width, height = A4
    margin = 50
    frame_width = width - 2 * margin
    frame = Frame(margin, margin, frame_width, height - 2 * margin - 10, id="body")
    header = _header(doc)

    def draw_header(page: Any, _doc: Any) -> None:
        page.saveState()
        page.setFont("Helvetica", 8)
        page.drawString(margin, height - 30, header)
        page.line(margin, height - 34, width - margin, height - 34)
        page.restoreState()

    story: list[Any] = []
    for group in _tables(doc.blocks):
        first = group[0]
        if first.kind == "row":
            ncols = len(first.cells or ())
            data = [
                [Paragraph(_markup(c), head_cell if r == 0 else cell) for c in row.cells or ()]
                for r, row in enumerate(group)
            ]
            table = Table(
                data,
                colWidths=[frame_width / ncols] * ncols,
                repeatRows=1,
                style=TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                ),
            )
            story.extend([table, Spacer(1, 6)])
            continue
        if first.kind == "h":
            style = headings.get(first.level, styles["Heading3"])
        else:
            style = item if first.kind == "li" else body
        story.extend([Paragraph(_markup(first.text), style), Spacer(1, 2)])

    buffer = io.BytesIO()
    template = BaseDocTemplate(
        buffer, pagesize=A4, title=doc.title, author=AUTHOR, creator=AUTHOR, invariant=1
    )
    template.addPageTemplates([PageTemplate(id="body", frames=[frame], onPage=draw_header)])
    template.build(story, canvasmaker=_numbered_canvas())
    return buffer.getvalue()


# --- DOCX ---------------------------------------------------------------------------------------


def _runs(paragraph: Any, text: str) -> None:
    """Add ``text`` as runs, ``**bold**`` spans bold."""
    position = 0
    for match in _BOLD.finditer(text):
        if match.start() > position:
            paragraph.add_run(text[position : match.start()])
        paragraph.add_run(match.group(1)).bold = True
        position = match.end()
    if position < len(text):
        paragraph.add_run(text[position:])


def render_docx(doc: RpwcDocument) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Pt

    document = Document()
    document.styles["Normal"].font.size = Pt(10)
    props = document.core_properties
    props.author = AUTHOR
    props.last_modified_by = AUTHOR
    props.title = doc.title
    props.created = FIXED_WHEN
    props.modified = FIXED_WHEN
    props.revision = 1
    section = document.sections[0]
    section.header.paragraphs[0].text = _header(doc)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("Page ")
    _field(footer, "PAGE")
    footer.add_run(" of ")
    _field(footer, "NUMPAGES")

    for group in _tables(doc.blocks):
        first = group[0]
        if first.kind == "h":
            document.add_heading(_strip(first.text), level=min(first.level, 9))
        elif first.kind == "li":
            _runs(document.add_paragraph(style="List Paragraph"), first.text)
        elif first.kind == "p":
            _runs(document.add_paragraph(), first.text)
        else:
            ncols = len(first.cells or ())
            table = document.add_table(rows=len(group), cols=ncols)
            table.style = "Table Grid"
            for r, row in enumerate(group):
                for c, text in enumerate(row.cells or ()):
                    paragraph = table.cell(r, c).paragraphs[0]
                    _runs(paragraph, f"**{_strip(text)}**" if r == 0 else text)
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))

    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_zip(buffer.getvalue())


# --- TXT ----------------------------------------------------------------------------------------


def render_txt(doc: RpwcDocument) -> bytes:
    parts = [f"{'#' * b.level} {b.plain}" if b.kind == "h" else b.plain for b in doc.blocks]
    return (BLOCK_SEPARATOR.join(parts) + "\n").encode("utf-8")


# --- the set ------------------------------------------------------------------------------------

RENDERERS: dict[Format, Callable[[RpwcDocument], bytes]] = {
    "pdf": render_pdf,
    "docx": render_docx,
    "txt": render_txt,
}


def build_rpwc_files(rpwc_dir: Path) -> list[RpwcFile]:
    documents: dict[str, RpwcDocument] = {}
    files: list[RpwcFile] = []
    for source, name, fmt in RENDERS:
        if source not in documents:
            documents[source] = load_document(rpwc_dir, source)
        doc = documents[source]
        files.append(RpwcFile(name, fmt, doc, gold_text(doc.blocks), RENDERERS[fmt](doc)))
    return files


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_rpwc_set(rpwc_dir: Path, out: Path) -> list[RpwcFile]:
    """Render the 15 RPWC files and their gold into ``out`` with a ``manifest.json``."""
    files = build_rpwc_files(rpwc_dir)
    out.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    for f in files:
        gold = f.gold.encode("utf-8")
        (out / f"{f.name}.{f.fmt}").write_bytes(f.data)
        (out / f"{f.name}.gold.txt").write_bytes(gold)
        entries.append(
            {
                "file": f"{f.name}.{f.fmt}",
                "gold": f"{f.name}.gold.txt",
                "format": f.fmt,
                "source": f"RPWC_v2/{f.document.source}",
                "source_doc_id": f.document.meta.get("doc_id"),
                "source_version": f.document.meta.get("version"),
                "source_sha256": f.document.source_sha256,
                "sha256": _sha(f.data),
                "gold_sha256": _sha(gold),
            }
        )
    manifest = {
        "dataset": "DS3 RPWC renders, parsing gold (E01)",
        "use": "RPWC is a development smoke fixture (decision A10): never validation or acceptance",
        "generator_version": GENERATOR_VERSION,
        "libraries": {lib: package_version(lib) for lib in ("python-docx", "reportlab")},
        "files": entries,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("rpwc_dir", type=Path, help="the RPWC_v2 folder (read only)")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        files = write_rpwc_set(args.rpwc_dir, args.out)
    except FileNotFoundError as exc:
        print(f"missing RPWC source: {exc.filename}", file=sys.stderr)
        return 2
    print(f"{len(files)} RPWC renders written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
