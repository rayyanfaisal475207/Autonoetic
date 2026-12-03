"""PDF, DOCX and TXT parsers (MVP1 3).

* **PDF** (``pypdf``, BSD): text per page. Paragraphs are separated by blank lines. Short
  title-like lines become headings. Pages without a text layer are counted, so a mostly-text
  PDF with a few scanned pages is ``partial``, not silently complete. Running headers, footers
  and page numbers are page furniture, not content, so they are dropped (``_running_text``,
  and ``pdf_layout.is_running_header`` for a header on a single page). Table rows become
  ``cell | cell`` lines, rebuilt from text positions (``pdf_layout.table_items``). A list
  item's wrapped lines are joined back onto it by position (``_join_list_continuations``).
  A table header row repeated at the top of the next page is kept once
  (``_drop_repeated_table_header``).
* **DOCX** (``python-docx``, MIT): body paragraphs and tables in document order. ``Heading N``
  and ``Title`` styles become headings, list styles become list items, and table rows become
  ``cell | cell`` lines. If the package can't be opened as a full Word document, the raw
  ``word/document.xml`` text is used instead.
* **TXT**: a BOM decides UTF-8 or UTF-16; otherwise strict UTF-8, then ``charset-normalizer``.
  Markdown-style ``#`` lines become headings.

Parsers never execute content or follow links.
"""

import io
import logging
import re
import zipfile
from collections.abc import Iterable, Iterator

from charset_normalizer import from_bytes
from pypdf import PdfReader

from autonoetic.ingestion.inspect import FileKind
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument, make_block
from autonoetic.parsing.pdf_layout import (
    LINE_PITCH,
    ROW_TOLERANCE,
    Line,
    is_running_header,
    page_lines,
    table_items,
)

logger = logging.getLogger(__name__)

MIN_PAGE_TEXT = 20
_LIST_MARK = re.compile(r"^(?:[-*•▪]|\d{1,3}[.)])\s+")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PAGE_NUMBER = re.compile(
    r"^(?:page\s+\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?|\d{1,4}\s*(?:of|/)\s*\d{1,4})$", re.IGNORECASE
)
EDGE_LINES = 2  # running headers and footers sit in a page's first or last lines


class ParseError(Exception):
    """The file passed upload validation but its content could not be parsed."""


def parse(kind: FileKind, data: bytes) -> ParsedDocument:
    if kind is FileKind.PDF:
        return parse_pdf(data)
    if kind is FileKind.DOCX:
        return parse_docx(data)
    return parse_txt(data)


def _is_heading_line(line: str, next_line: str | None) -> bool:
    words = line.split()
    if not (1 <= len(words) <= 10) or len(line) > 80 or line.endswith((".", ",", ";", ":")):
        return False
    if _LIST_MARK.match(line):
        return False
    titled = line.isupper() or all(w[:1].isupper() or not w[:1].isalpha() for w in words)
    return titled and next_line is not None


def _paragraph_blocks(
    lines: list[str], page: int | None, more_follows: bool = False
) -> Iterator[Block]:
    """Group lines into paragraphs; detect headings and list items.

    ``more_follows``: content (a table row) comes after these lines, so the last line may be
    a heading.
    """
    paragraph: list[str] = []

    def flush() -> Iterator[Block]:
        if paragraph:
            block = make_block(BlockKind.PARAGRAPH, " ".join(paragraph), page=page)
            paragraph.clear()
            if block:
                yield block

    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            yield from flush()
            continue
        following = next((x.strip() for x in lines[index + 1 :] if x.strip()), None)
        if following is None and more_follows:
            following = ""
        if not paragraph and _is_heading_line(line, following):
            heading = make_block(
                BlockKind.HEADING, line, level=1 if line.isupper() else 2, page=page
            )
            if heading:
                yield heading
            continue
        if _LIST_MARK.match(line):
            yield from flush()
            item = make_block(BlockKind.LIST_ITEM, line, page=page)
            if item:
                yield item
            continue
        paragraph.append(line)
    yield from flush()


def _running_text(pages: list[list[str]]) -> list[set[int]]:
    """Indices of running headers and footers per page, the way the DOCX parser reads only the body.

    A line is dropped only if it is one of the first or last ``EDGE_LINES`` non-empty lines of
    its page, and either it is a page number ("Page 3", "Page 3 of 7", "3 / 7"), or the PDF has
    at least two pages with text and the same line is at the edge of every one of them. Repeated
    lines are kept if dropping them would leave a page without text (identical pages).
    """

    def key(line: str) -> str:
        return " ".join(line.split())

    edges: list[set[int]] = []
    for lines in pages:
        filled = [i for i, line in enumerate(lines) if line.strip()]
        edges.append(set(filled[:EDGE_LINES] + filled[-EDGE_LINES:]))
    with_text = [(lines, e) for lines, e in zip(pages, edges, strict=True) if e]
    repeated: set[str] = set()
    if len(with_text) >= 2:
        repeated = set.intersection(*({key(lines[i]) for i in e} for lines, e in with_text))
        if any(all(key(x) in repeated for x in lines if x.strip()) for lines, _ in with_text):
            repeated = set()
    return [
        {i for i in e if _PAGE_NUMBER.match(key(lines[i])) or key(lines[i]) in repeated}
        for lines, e in zip(pages, edges, strict=True)
    ]


def _join_list_continuations(lines: list[Line]) -> list[Line]:
    """Join a list item's wrapped lines back onto it, using their positions.

    PDF text has no blank line between a list item and what follows, so a wrapped item's next
    line ("27 March") would start a paragraph or pass as a heading, and a date could be split
    across two blocks. A line continues the item if it is set in the same size, starts no
    further left than the item, is one line-pitch below the item's last line, and doesn't
    start a list item itself. A heading (larger, or further below) still starts a new block.
    Lines without positions are left as they are.
    """
    out: list[Line] = []
    head = tail = None  # first pieces of the open item's first and last physical line
    for line in lines:
        piece = line.first
        if (
            head is not None
            and tail is not None
            and piece is not None
            and not _LIST_MARK.match(line.text.strip())
            and abs(piece.size - tail.size) <= 0.5
            and 0 < tail.y - piece.y <= LINE_PITCH * piece.size
            and piece.x >= head.x - ROW_TOLERANCE
        ):
            item = out[-1]
            out[-1] = Line(f"{item.text.rstrip()} {line.text.strip()}", item.pieces + line.pieces)
            tail = piece
            continue
        out.append(line)
        head = tail = piece if piece is not None and _LIST_MARK.match(line.text.strip()) else None
    return out


def _page_blocks(items: list[Line | str], page: int) -> Iterator[Block]:
    """Paragraph blocks for text lines and a table-row block for each rebuilt row."""
    lines: list[Line] = []

    def text_lines() -> list[str]:
        return [line.text for line in _join_list_continuations(lines)]

    for item in items:
        if isinstance(item, Line):
            lines.append(item)
            continue
        yield from _paragraph_blocks(text_lines(), page, more_follows=True)
        lines = []
        row = make_block(BlockKind.TABLE_ROW, item, page=page)
        if row:
            yield row
    yield from _paragraph_blocks(text_lines(), page)


def _drop_repeated_table_header(
    page: list[Block], open_header: str | None
) -> tuple[list[Block], str | None]:
    """Drop a table's header row where the renderer repeats it at the top of the next page.

    A table split across a page break often repeats its header row on the new page. The header
    is content once, the same as in DOCX, so the copy goes if the previous page ended inside a
    table and this page starts with a table row equal to that table's header row. Returns the
    page's blocks and the header of the table this page ends in, if any.
    """
    continued = open_header is not None and bool(page) and page[0].kind is BlockKind.TABLE_ROW
    if continued and page[0].text == open_header:
        page = page[1:]
    start = len(page)
    while start > 0 and page[start - 1].kind is BlockKind.TABLE_ROW:
        start -= 1
    if start == len(page):
        return page, None
    if start == 0 and continued:
        return page, open_header  # the whole page continues the same table
    return page, page[start].text


def parse_pdf(data: bytes) -> ParsedDocument:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        pages = reader.pages
        placed = [page_lines(page) for page in pages]
        empty = sum(1 for text, _ in placed if len(text.strip()) < MIN_PAGE_TEXT)
        page_text = [[line.text for line in lines] for _, lines in placed]
        dropped = _running_text(page_text)
        blocks: list[Block] = []
        open_header: str | None = None  # header row of a table that runs off the previous page
        for number, (page, (_, lines), drop) in enumerate(
            zip(pages, placed, dropped, strict=True), start=1
        ):
            kept = [line for i, line in enumerate(lines) if i not in drop]
            box = page.mediabox
            if is_running_header(kept, float(box.top), float(box.height)):
                first = next(i for i, line in enumerate(kept) if line.text.strip())
                kept = kept[first + 1 :]
            page_blocks = list(_page_blocks(table_items(kept), number))
            page_blocks, open_header = _drop_repeated_table_header(page_blocks, open_header)
            blocks.extend(page_blocks)
        return ParsedDocument(tuple(blocks), page_count=len(pages), pages_without_text=empty)
    except Exception as exc:  # noqa: BLE001 - any parser failure is a visible parse failure
        raise ParseError(f"PDF could not be parsed: {type(exc).__name__}") from exc


def parse_docx(data: bytes) -> ParsedDocument:
    try:
        return ParsedDocument(tuple(_docx_blocks(data)))
    except Exception as exc:  # noqa: BLE001 - fall back to the raw XML text below
        logger.info(
            "python-docx could not open the document (%s); using XML text", type(exc).__name__
        )
    try:
        return ParsedDocument(tuple(_docx_xml_blocks(data)), warnings=("docx_xml_fallback",))
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"DOCX could not be parsed: {type(exc).__name__}") from exc


def _docx_blocks(data: bytes) -> Iterator[Block]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(io.BytesIO(data))
    for element in document.element.body.iterchildren():
        tag = element.tag.removeprefix(_W_NS)
        if tag == "p":
            paragraph = Paragraph(element, document)
            style = (paragraph.style.name if paragraph.style is not None else "") or ""
            text = paragraph.text
            block: Block | None
            if style == "Title":
                block = make_block(BlockKind.HEADING, text, level=1)
            elif style.startswith("Heading"):
                level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
                block = make_block(BlockKind.HEADING, text, level=level)
            elif "List" in style or _LIST_MARK.match(text.strip()):
                block = make_block(BlockKind.LIST_ITEM, text)
            else:
                block = make_block(BlockKind.PARAGRAPH, text)
            if block:
                yield block
        elif tag == "tbl":
            for row in Table(element, document).rows:
                cells = _dedupe(cell.text.strip() for cell in row.cells)
                block = make_block(BlockKind.TABLE_ROW, " | ".join(cells))
                if block:
                    yield block


def _dedupe(cells: Iterable[str]) -> list[str]:
    """Merged cells repeat their text in python-docx; keep one copy of adjacent repeats."""
    out: list[str] = []
    for cell in cells:
        if not out or out[-1] != cell:
            out.append(cell)
    return out


def _docx_xml_blocks(data: bytes) -> Iterator[Block]:
    from lxml import etree

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = etree.fromstring(  # noqa: S320 - lxml with entity resolution disabled
            archive.read("word/document.xml"),
            parser=etree.XMLParser(resolve_entities=False, no_network=True),
        )
    for paragraph in root.iter(f"{_W_NS}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{_W_NS}t"))
        block = make_block(BlockKind.PARAGRAPH, text)
        if block:
            yield block


def parse_txt(data: bytes) -> ParsedDocument:
    encoding, text = decode_text(data)
    blocks: list[Block] = []
    lines = text.split("\n")
    buffer: list[str] = []
    for line in [*lines, ""]:
        match = _MD_HEADING.match(line.strip())
        if match:
            blocks.extend(_paragraph_blocks(buffer, None))
            buffer = []
            heading = make_block(BlockKind.HEADING, match.group(2), level=len(match.group(1)))
            if heading:
                blocks.append(heading)
        else:
            buffer.append(line)
    blocks.extend(_paragraph_blocks(buffer, None))
    return ParsedDocument(tuple(blocks), encoding=encoding)


def decode_text(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", data.decode("utf-8-sig")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16", data.decode("utf-16")
    try:
        return "utf-8", data.decode("utf-8")
    except UnicodeDecodeError:
        best = from_bytes(data).best()
        if best is None:
            return "cp1252", data.decode("cp1252", errors="replace")
        return best.encoding, str(best)
