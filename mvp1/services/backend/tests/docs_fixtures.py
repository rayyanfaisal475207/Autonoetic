"""Robustness files for upload tests, generated at test time (nothing large is stored in git).

Mirrors the robustness set in mvp1/README.md §5.3: text documents, duplicates, a scanned PDF,
images, corrupt, spoofed, encrypted, macro-enabled, oversized and zip-bomb files.
"""

import io
import zipfile

from pypdf import PdfWriter


def _pdf(page_streams: list[tuple[bytes, bytes]]) -> bytes:
    """Minimal PDF. Each page is (resources dictionary, content stream)."""
    objects: list[bytes] = []
    font_id = 3
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(page_streams)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_streams)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    image_id = 4 + len(page_streams) * 2
    for resources, content in page_streams:
        page_id = len(objects) + 1
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
            + resources.replace(b"FONT", f"{font_id} 0 R".encode()).replace(
                b"IMAGE", f"{image_id} 0 R".encode()
            )
            + f" /Contents {page_id + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objects.append(
        b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray"
        b" /BitsPerComponent 8 /Length 4 >>\nstream\n\x10\x80\x80\x10\nendstream"
    )
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def text_pdf(
    text: str = "Course outline: the final exam is on 12 May 2026 in Hall B.", pages: int = 1
) -> bytes:
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode()
    return _pdf([(b"<< /Font << /F1 FONT >> >>", stream)] * pages)


def scanned_pdf(pages: int = 2) -> bytes:
    """Image-only pages, no text layer: what a scanner produces."""
    stream = b"q 400 0 0 500 100 150 cm /Im1 Do Q"
    return _pdf([(b"<< /XObject << /Im1 IMAGE >> >>", stream)] * pages)


def blank_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret-password")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def corrupt_pdf() -> bytes:
    return b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 9 0 R >>\n" + b"\x00garbage" * 50


CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="{doc_type}"/></Types>'
)
DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
PACKAGE_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Target="word/document.xml" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
    "</Relationships>"
)
DOCM_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"


def docx(
    text: str = "Project charter: deadline 30 June 2026.",
    *,
    pages: int | None = None,
    macro: bool = False,
) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml", CONTENT_TYPES.format(doc_type=DOCM_MAIN if macro else DOCX_MAIN)
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
        if pages is not None:
            archive.writestr("docProps/app.xml", f"<Properties><Pages>{pages}</Pages></Properties>")
        if macro:
            archive.writestr("word/vbaProject.bin", b"\x00macro")
    return out.getvalue()


def docx_bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES.format(doc_type=DOCX_MAIN))
        archive.writestr(
            "word/document.xml", b"<w:document>" + b"\x20" * (30 * 1024 * 1024) + b"</w:document>"
        )
    return out.getvalue()


def plain_zip() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("readme.txt", "not a word document")
    return out.getvalue()


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
EXE = b"MZ\x90\x00" + b"\x00" * 64
TXT_UTF8 = b"Planning note: meet Ali Khan on Thursday about the FYP demo. Exam moved to 19 May."
TXT_UTF16 = "Roman Urdu note: kal FYP demo hai, Ali se baat karni hai.".encode("utf-16")
TXT_BINARY = bytes(range(256)) * 4


# --- parsing-quality corpus (E01): files with known gold text -----------------------------


def pdf_lines(pages: list[list[str]]) -> bytes:
    """A text PDF with several lines per page (14 pt leading)."""
    streams = []
    for lines in pages:
        parts = ["BT /F1 11 Tf 72 740 Td 14 TL"]
        for line in lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            parts.append(f"({safe}) Tj T*")
        parts.append("ET")
        streams.append((b"<< /Font << /F1 FONT >> >>", " ".join(parts).encode("latin-1")))
    return _pdf(streams)


def placed_pdf(pages: list[list[tuple[float, float, float, str]]]) -> bytes:
    """A text PDF whose lines are drawn one by one at (x, y) in a given font size.

    Each line is its own text object, the way a layout engine draws table cells and columns.
    """
    streams = []
    for lines in pages:
        parts = []
        for x, y, size, text in lines:
            safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            parts.append(f"BT /F1 {size} Tf {x} {y} Td ({safe}) Tj ET")
        streams.append((b"<< /Font << /F1 FONT >> >>", "\n".join(parts).encode("latin-1")))
    return _pdf(streams)


def rich_docx(blocks: list[tuple[str, object]]) -> bytes:
    """A real Word document (python-docx default template). Block kinds: title, h1, h2,
    p, bullet, table (list of rows)."""
    from docx import Document

    document = Document()
    for kind, value in blocks:
        if kind == "title":
            document.add_heading(str(value), level=0)
        elif kind in ("h1", "h2"):
            document.add_heading(str(value), level=int(kind[1]))
        elif kind == "bullet":
            document.add_paragraph(str(value), style="List Bullet")
        elif kind == "table":
            rows = value
            assert isinstance(rows, list)
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    table.cell(r, c).text = cell
        else:
            document.add_paragraph(str(value))
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def e01_corpus() -> list[tuple[str, bytes, str]]:
    """(file name, bytes, gold transcript) for the parsing evaluation."""
    syllabus = [
        [
            "COURSE OUTLINE",
            "CS-401 Machine Learning, Spring 2026.",
            "Instructor: Dr. Ayesha Malik.",
        ],
        [
            "ASSESSMENT",
            "Midterm exam: 10 March 2026 (25%).",
            "Final exam: 12 May 2026 in Hall B (40%).",
        ],
    ]
    status = [
        [
            "Weekly status report",
            "Client portal: login page done.",
            "Payments API blocked on vendor keys.",
            "Next review: Thursday 3 pm with Sara Ahmed.",
        ]
    ]
    charter = [
        ("title", "Project Charter"),
        ("h1", "Scope"),
        ("p", "Build a crop disease detector for wheat leaves using a mobile camera."),
        ("h2", "Out of scope"),
        ("p", "Drone imagery and soil sensors."),
        ("bullet", "Milestone 1: dataset collected by 15 February 2026."),
        ("bullet", "Milestone 2: model accuracy above 85 percent by 30 April 2026."),
        (
            "table",
            [["Role", "Name"], ["Supervisor", "Dr. Ayesha Malik"], ["Student", "Hamid Raza"]],
        ),
    ]
    charter_gold = (
        "Project Charter Scope Build a crop disease detector for wheat leaves using a mobile camera. "
        "Out of scope Drone imagery and soil sensors. Milestone 1: dataset collected by 15 February 2026. "
        "Milestone 2: model accuracy above 85 percent by 30 April 2026. Role | Name Supervisor | "
        "Dr. Ayesha Malik Student | Hamid Raza"
    )
    note = "# Planning\nMeet Ali Khan on Thursday about the FYP demo.\n\nExam moved to 19 May.\n"
    urdu = "Kal FYP demo hai aur Ali se baat karni hai.\nAssignment ki deadline 23 January hai.\n"
    cafe = "Café meeting notes: résumé review on Friday."
    return [
        ("syllabus.pdf", pdf_lines(syllabus), " ".join(" ".join(p) for p in syllabus)),
        ("status.pdf", pdf_lines(status), " ".join(status[0])),
        ("charter.docx", rich_docx(charter), charter_gold),
        (
            "note.txt",
            note.encode(),
            "Planning Meet Ali Khan on Thursday about the FYP demo. Exam moved to 19 May.",
        ),
        ("roman-urdu.txt", urdu.encode("utf-16"), urdu.replace("\n", " ")),
        ("cafe.txt", cafe.encode("cp1252"), cafe),
    ]
