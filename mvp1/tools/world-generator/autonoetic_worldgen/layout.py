"""DS3 layout-hard parsing files (mvp1/README.md §5.5, E01).

Each development or validation world gets five files that pack its synthetic documents into a
hard page layout, plus a gold transcript for each:

=================  ==============================================================================
``<w>-tables.pdf``   every document that has a table, as real ReportLab tables (grid, bold header
                     row, a caption row spanning all columns); running header and "Page n of N"
``<w>-tables.docx``  the same content as Word tables (``Table Grid``, bold header row marked as
                     a repeating header, a merged caption row); header and PAGE/NUMPAGES footer
``<w>-columns.pdf``  every document without a table, on two-column pages; header and footer
``<w>-columns.docx`` the same, in a two-column Word section; header and footer
``<w>-mixed.pdf``    every document, two columns, tables inside the columns; header and footer
=================  ==============================================================================

The latest version of each document is used, in ``documents.yaml`` order; documents with a
planted injection are left out (the world package already tests those).

**Gold transcript convention** (the parser's canonical text, as for DS1):

* body blocks in reading order, joined by a blank line: headings and paragraphs as written,
  list items with their leading ``"- "``, each table row as its cells joined by ``" | "``;
* a table's header row is an ordinary row, once, even where a renderer repeats it on a new page;
* a caption row merged across all columns is one row holding one cell (the parser keeps one copy
  of a merged cell);
* two-column pages read the whole left column, then the right column;
* **running headers and footers, page numbers included, are not in the gold.** They are page
  furniture repeated on every page, not document content. The DOCX parser already reads only the
  body; a PDF parser that keeps them loses precision, and that is what E01 should show.

The pack files are parsing gold only. They are not uploaded in any timeline step, so they change
no case, ledger fact or extraction span. Like the world packages, they are generated (ignored by
git, DVC-tracked) and byte-identical from the same specifications:

    python -m autonoetic_worldgen.layout datasets/worlds/dev-01 datasets/worlds/dev-02 \\
        datasets/worlds/val-01 --out datasets/ds3/layout-hard

The output folder is flat (``<name>.<pdf|docx>`` beside ``<name>.gold.txt``), so the backend's
scorer reads it directly: ``python -m autonoetic.parsing.quality datasets/ds3/layout-hard``.
The locked test partition is refused before anything is read or written.
"""

import argparse
import hashlib
import io
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any, Literal
from xml.sax.saxutils import escape

import yaml

from autonoetic_worldgen import GENERATOR_VERSION
from autonoetic_worldgen.build import render_all
from autonoetic_worldgen.render import AUTHOR, _normalize_zip, _row_groups
from autonoetic_worldgen.spec import DocumentSpec, WorldSpecBundle, load_spec
from autonoetic_worldgen.text import BLOCK_SEPARATOR, RenderedBlock

ALLOWED_PARTITIONS = frozenset({"development", "validation"})
FIXED_WHEN = datetime(2026, 1, 1)  # DOCX core properties; not a world date
Layout = Literal["tables", "columns", "mixed"]
LAYOUTS: tuple[tuple[Layout, Literal["pdf", "docx"]], ...] = (
    ("tables", "pdf"),
    ("tables", "docx"),
    ("columns", "pdf"),
    ("columns", "docx"),
    ("mixed", "pdf"),
)
PACK_TITLES: dict[Layout, str] = {
    "tables": "schedules and tables",
    "columns": "notes and correspondence",
    "mixed": "complete document pack",
}


class LockedPartitionError(Exception):
    """A world outside the development and validation partitions was given."""


@dataclass(frozen=True)
class LayoutFile:
    name: str  # file stem, e.g. "dev-01-tables"
    world_id: str
    partition: str
    layout: Layout
    fmt: Literal["pdf", "docx"]
    sources: tuple[str, ...]  # "doc_id@version", in pack order
    gold: str
    data: bytes


# --- content ----------------------------------------------------------------------------------


def world_partition(world_dir: Path) -> str:
    spec = yaml.safe_load((world_dir / "spec" / "world.yaml").read_text(encoding="utf-8"))
    return str(spec["partition"])


def _has_table(doc: DocumentSpec) -> bool:
    return any(b.row is not None for b in doc.blocks)


def _selected(bundle: WorldSpecBundle, layout: Layout) -> list[DocumentSpec]:
    docs = [d for d in bundle.documents if not d.injection]
    if layout == "tables":
        return [d for d in docs if _has_table(d)]
    if layout == "columns":
        return [d for d in docs if not _has_table(d)]
    return docs


def caption(doc: DocumentSpec, version: int) -> RenderedBlock:
    text = f"Table from {doc.title}, version {version}"
    return RenderedBlock("row", text, (text,))


def pack_blocks(
    bundle: WorldSpecBundle, layout: Layout
) -> tuple[list[RenderedBlock], tuple[str, ...]]:
    """The pack's body blocks (the gold, in reading order) and the source versions."""
    transcripts, problems = render_all(bundle)
    if problems:
        raise ValueError(f"{bundle.world.world_id}: specification problems: {problems}")
    blocks: list[RenderedBlock] = []
    sources: list[str] = []
    for doc in _selected(bundle, layout):
        version = doc.versions[-1].version
        sources.append(f"{doc.doc_id}@{version}")
        previous: RenderedBlock | None = None
        for block in transcripts[(doc.doc_id, version)].blocks:
            if block.kind == "row" and (previous is None or previous.kind != "row"):
                blocks.append(caption(doc, version))  # each table opens with a caption row
            blocks.append(block)
            previous = block
    return blocks, tuple(sources)


def gold_text(blocks: Sequence[RenderedBlock]) -> str:
    return BLOCK_SEPARATOR.join(b.text for b in blocks) + "\n"


def _tables(blocks: list[RenderedBlock]) -> list[list[RenderedBlock]]:
    """Group blocks: each caption row with the table rows after it, every other block alone."""
    merged: list[list[RenderedBlock]] = []
    for group in _row_groups(blocks):
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and group[0].kind == "row"
            and prev[-1].kind == "row"
            and len(prev) == 1
            and len(prev[0].cells or ()) == 1
        ):
            prev.extend(group)  # caption row + the table it introduces
        else:
            merged.append(list(group))
    return merged


# --- PDF ----------------------------------------------------------------------------------------


def _numbered_canvas() -> Any:
    from reportlab.pdfgen import canvas

    class NumberedCanvas(canvas.Canvas):  # type: ignore[misc]
        """Draws the running header at the start and "Page n of N" at the end of each page."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._pages: list[dict[str, Any]] = []

        def showPage(self) -> None:  # noqa: N802 - ReportLab API
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            total = len(self._pages)
            for number, state in enumerate(self._pages, start=1):
                self.__dict__.update(state)
                width = self._pagesize[0]
                self.setFont("Helvetica", 8)
                self.drawRightString(width - 50, 30, f"Page {number} of {total}")
                super().showPage()
            super().save()

    return NumberedCanvas


def render_layout_pdf(blocks: list[RenderedBlock], title: str, header: str, columns: int) -> bytes:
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
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=9, leading=11)
    head_cell = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold")
    width, height = A4
    margin, gap = 50, 18
    frame_width = (width - 2 * margin - gap * (columns - 1)) / columns
    frames = [
        Frame(
            margin + i * (frame_width + gap),
            margin,
            frame_width,
            height - 2 * margin - 10,
            id=f"col{i}",
        )
        for i in range(columns)
    ]

    def draw_header(page: Any, _doc: Any) -> None:
        page.saveState()
        page.setFont("Helvetica", 8)
        page.drawString(margin, height - 30, header)
        page.line(margin, height - 34, width - margin, height - 34)
        page.restoreState()

    story: list[Any] = []
    for group in _tables(blocks):
        first = group[0]
        if first.kind != "row":
            style = styles["Heading2"] if first.kind == "h" else styles["BodyText"]
            story.append(Paragraph(escape(first.text), style))
            story.append(Spacer(1, 4))
            continue
        has_caption = len(first.cells or ()) == 1 and len(group) > 1
        body = group[1:] if has_caption else group
        ncols = len(body[0].cells or ())
        data: list[list[Any]] = []
        if has_caption:
            data.append([Paragraph(escape(first.text), head_cell)] + [""] * (ncols - 1))
        for r, row in enumerate(body):
            style = head_cell if r == 0 else cell
            data.append([Paragraph(escape(c), style) for c in row.cells or ()])
        header_row = 1 if has_caption else 0
        commands: list[tuple[Any, ...]] = [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, header_row), (-1, header_row), colors.lightgrey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        if has_caption:
            commands.append(("SPAN", (0, 0), (-1, 0)))
        table = Table(
            data,
            colWidths=[frame_width / ncols] * ncols,
            repeatRows=header_row + 1,
            style=TableStyle(commands),
        )
        story.append(table)
        story.append(Spacer(1, 6))

    buffer = io.BytesIO()
    doc = BaseDocTemplate(
        buffer, pagesize=A4, title=title, author=AUTHOR, creator=AUTHOR, invariant=1
    )
    doc.addPageTemplates([PageTemplate(id="body", frames=frames, onPage=draw_header)])
    doc.build(story, canvasmaker=_numbered_canvas())
    return buffer.getvalue()


# --- DOCX ---------------------------------------------------------------------------------------


def _field(paragraph: Any, instruction: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def render_layout_docx(blocks: list[RenderedBlock], title: str, header: str, columns: int) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    document = Document()
    document.styles["Normal"].font.size = Pt(10)
    props = document.core_properties
    props.author = AUTHOR
    props.last_modified_by = AUTHOR
    props.title = title
    props.created = FIXED_WHEN
    props.modified = FIXED_WHEN
    props.revision = 1
    section = document.sections[0]
    section.header.paragraphs[0].text = header
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("Page ")
    _field(footer, "PAGE")
    footer.add_run(" of ")
    _field(footer, "NUMPAGES")
    if columns > 1:
        sect = section._sectPr
        cols = sect.find(qn("w:cols"))
        if cols is None:
            cols = OxmlElement("w:cols")
            sect.append(cols)
        cols.set(qn("w:num"), str(columns))
        cols.set(qn("w:space"), "425")

    for group in _tables(blocks):
        first = group[0]
        if first.kind == "h":
            document.add_heading(first.text, level=1)
            continue
        if first.kind != "row":
            document.add_paragraph(first.text)
            continue
        has_caption = len(first.cells or ()) == 1 and len(group) > 1
        body = group[1:] if has_caption else group
        ncols = len(body[0].cells or ())
        table = document.add_table(rows=len(group), cols=ncols)
        table.style = "Table Grid"
        offset = 0
        if has_caption:
            merged = table.cell(0, 0).merge(table.cell(0, ncols - 1))
            merged.paragraphs[0].add_run(first.text).bold = True
            offset = 1
        for r, row in enumerate(body):
            for c, text in enumerate(row.cells or ()):
                table.cell(r + offset, c).paragraphs[0].add_run(text).bold = r == 0
        header_tr = table.rows[offset]._tr
        tr_pr = header_tr.get_or_add_trPr()
        repeat = OxmlElement("w:tblHeader")
        tr_pr.append(repeat)

    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_zip(buffer.getvalue())


# --- the set ------------------------------------------------------------------------------------


def build_layout_files(world_dir: Path) -> list[LayoutFile]:
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    bundle = load_spec(world_dir / "spec")
    world_id = bundle.world.world_id
    files: list[LayoutFile] = []
    renderers: dict[str, Callable[[list[RenderedBlock], str, str, int], bytes]] = {
        "pdf": render_layout_pdf,
        "docx": render_layout_docx,
    }
    for layout, fmt in LAYOUTS:
        blocks, sources = pack_blocks(bundle, layout)
        title = f"{world_id.upper()} {PACK_TITLES[layout]}"
        header = f"{title} · synthetic evaluation data"
        columns = 1 if layout == "tables" else 2
        data = renderers[fmt](blocks, title, header, columns)
        files.append(
            LayoutFile(
                name=f"{world_id}-{layout}",
                world_id=world_id,
                partition=partition,
                layout=layout,
                fmt=fmt,
                sources=sources,
                gold=gold_text(blocks),
                data=data,
            )
        )
    return files


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_layout_set(world_dirs: Sequence[Path], out: Path) -> list[LayoutFile]:
    """Render every world's layout files into ``out``; refuses before writing if any is locked."""
    for world_dir in world_dirs:
        partition = world_partition(world_dir)
        if partition not in ALLOWED_PARTITIONS:
            raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    files = [f for world_dir in world_dirs for f in build_layout_files(world_dir)]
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
                "world_id": f.world_id,
                "partition": f.partition,
                "layout": f.layout,
                "format": f.fmt,
                "sources": list(f.sources),
                "sha256": _sha(f.data),
                "gold_sha256": _sha(gold),
            }
        )
    manifest = {
        "dataset": "DS3 layout-hard parsing gold (E01)",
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
    parser.add_argument("world_dirs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        files = write_layout_set(args.world_dirs, args.out)
    except LockedPartitionError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"{len(files)} layout-hard files written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
