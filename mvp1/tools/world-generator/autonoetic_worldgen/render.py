"""Deterministic TXT, DOCX and PDF writers, and the robustness files of a world.

Same transcript in, same bytes out: DOCX core properties and ZIP timestamps are fixed, and
ReportLab runs in invariant mode (fixed creation date and document ID). That keeps manifest
hashes stable, so a regenerated world can be compared file by file.
"""

import io
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

from autonoetic_worldgen.text import RenderedBlock, Transcript

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
AUTHOR = "Autonoetic world generator"


def render_txt(transcript: Transcript) -> bytes:
    lines = [f"# {b.text}" if b.kind == "h" else b.text for b in transcript.blocks]
    return ("\n\n".join(lines) + "\n").encode("utf-8")


def _normalize_zip(data: bytes) -> bytes:
    """Rewrite a ZIP with fixed timestamps and attributes (python-docx stamps the wall clock)."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = 0o600 << 16
            target.writestr(fixed, source.read(info.filename))
    return out.getvalue()


def _row_groups(blocks: list[RenderedBlock]) -> list[list[RenderedBlock]]:
    """Consecutive table rows with the same number of cells form one table."""
    groups: list[list[RenderedBlock]] = []
    for block in blocks:
        previous = groups[-1] if groups else None
        same_table = (
            previous is not None
            and block.kind == "row"
            and previous[0].kind == "row"
            and len(previous[0].cells or ()) == len(block.cells or ())
        )
        if same_table and previous is not None:
            previous.append(block)
        else:
            groups.append([block])
    return groups


def render_docx(transcript: Transcript, title: str, when: datetime, font_size: int = 11) -> bytes:
    from docx import Document
    from docx.shared import Pt

    document = Document()
    document.styles["Normal"].font.size = Pt(font_size)
    props = document.core_properties
    props.author = AUTHOR
    props.last_modified_by = AUTHOR
    props.title = title
    props.created = when.replace(tzinfo=None)
    props.modified = when.replace(tzinfo=None)
    props.revision = transcript.version
    for group in _row_groups(transcript.blocks):
        first = group[0]
        if first.kind == "row":
            table = document.add_table(rows=len(group), cols=len(first.cells or ()))
            for r, block in enumerate(group):
                for c, cell in enumerate(block.cells or ()):
                    table.cell(r, c).text = cell
        elif first.kind == "h":
            document.add_heading(first.text, level=1)
        else:
            document.add_paragraph(first.text)
    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_zip(buffer.getvalue())


def render_pdf(transcript: Transcript, title: str) -> bytes:
    from reportlab import rl_config
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    rl_config.invariant = 1  # fixed creation date and document ID
    styles = getSampleStyleSheet()
    story = []
    for block in transcript.blocks:
        style = styles["Heading2"] if block.kind == "h" else styles["BodyText"]
        story.append(Paragraph(escape(block.text), style))
        story.append(Spacer(1, 4))
    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer, pagesize=A4, title=title, author=AUTHOR, creator=AUTHOR, invariant=1
    ).build(story)
    return buffer.getvalue()


def render_file(fmt: str, transcript: Transcript, title: str, when: datetime) -> bytes:
    if fmt == "txt":
        return render_txt(transcript)
    if fmt == "docx":
        return render_docx(transcript, title, when)
    return render_pdf(transcript, title)


# --- robustness files -------------------------------------------------------------------------


def scanned_pdf() -> bytes:
    """An image-only page: shapes that look like a scan, no text layer (ocr_not_enabled)."""
    from reportlab import rl_config
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    rl_config.invariant = 1
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    page.setFillGray(0.85)
    page.rect(50, 80, 495, 680, fill=1, stroke=0)
    page.setFillGray(0.3)
    for row in range(32):
        y = 730 - row * 20
        page.rect(70, y, 300 + (row * 37) % 150, 7, fill=1, stroke=0)
    page.showPage()
    page.save()
    return buffer.getvalue()


def corrupt_pdf(valid: bytes) -> bytes:
    return valid[: max(64, len(valid) * 2 // 5)]


def spoofed_pdf() -> bytes:
    """A ZIP archive named .pdf: the content check must reject it."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("notes.txt", date_time=FIXED_ZIP_TIME)
        archive.writestr(info, "This is not a PDF.")
    return buffer.getvalue()


EMPTY_TXT = b"   \n\n  \n"
