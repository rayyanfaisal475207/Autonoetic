"""Parsers, chunker, E01 quality and the deterministic embedder (no database)."""

import math
import re
import statistics
from uuid import UUID

import pytest

from autonoetic.ingestion.inspect import FileKind, inspect_upload
from autonoetic.parsing.chunker import MAX_TOKENS, chunk_document, count_tokens, detect_language
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument
from autonoetic.parsing.parsers import ParseError, decode_text, parse
from autonoetic.parsing.quality import E01_TARGET, char_f1
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import chunk_collection
from tests import docs_fixtures as f

VERSION = UUID("0190f5c9-0000-7000-8000-0000000000d1")
OTHER_VERSION = UUID("0190f5c9-0000-7000-8000-0000000000d2")


# --- E01 parsing quality ---------------------------------------------------------------------


def test_e01_char_f1_on_the_generated_corpus() -> None:
    scores = {}
    for name, data, gold in f.e01_corpus():
        parsed = parse(inspect_upload(data, name).kind, data)
        scores[name] = char_f1(parsed.text, gold)
    assert statistics.fmean(scores.values()) >= E01_TARGET, scores
    assert min(scores.values()) >= 0.95, scores


def test_char_f1_penalises_lost_and_garbled_text() -> None:
    gold = "Final exam: 12 May 2026 in Hall B."
    assert char_f1(gold, gold) == 1.0
    assert char_f1(gold.replace("\n", " "), "  Final exam:\n12 May 2026 in Hall B.") == 1.0
    assert char_f1("Final exam: 12 May", gold) < 0.8
    assert char_f1("", gold) == 0.0


# --- parsers ---------------------------------------------------------------------------------


def test_docx_structure_is_kept() -> None:
    data = next(d for n, d, _ in f.e01_corpus() if n == "charter.docx")
    blocks = parse(FileKind.DOCX, data).blocks
    kinds = [b.kind for b in blocks]
    assert kinds[:3] == [BlockKind.HEADING, BlockKind.HEADING, BlockKind.PARAGRAPH]
    assert BlockKind.LIST_ITEM in kinds and BlockKind.TABLE_ROW in kinds
    assert "Supervisor | Dr. Ayesha Malik" in [b.text for b in blocks]


def test_minimal_docx_without_styles_falls_back_to_xml_text() -> None:
    parsed = parse(FileKind.DOCX, f.docx("Deadline 30 June 2026."))
    assert "Deadline 30 June 2026." in parsed.text


def test_partial_pdf_counts_pages_without_text() -> None:
    import io

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for source in (f.text_pdf("Readable text page with enough words to count."), f.scanned_pdf(1)):
        writer.add_page(PdfReader(io.BytesIO(source)).pages[0])
    out = io.BytesIO()
    writer.write(out)
    parsed = parse(FileKind.PDF, out.getvalue())
    assert parsed.page_count == 2 and parsed.pages_without_text == 1 and parsed.partial


@pytest.mark.parametrize(
    ("data", "encoding"),
    [
        (b"plain", "utf-8"),
        ("﻿bom".encode(), "utf-8-sig"),
        ("wide".encode("utf-16"), "utf-16"),
        ("café résumé naïve".encode("cp1252"), None),
    ],
)
def test_text_decoding(data: bytes, encoding: str | None) -> None:
    detected, text = decode_text(data)
    if encoding:
        assert detected == encoding
    assert "�" not in text


def test_pdf_running_headers_footers_and_page_numbers_are_dropped() -> None:
    pages = [
        [
            "Brightline programme: internal",
            f"Body line {n} with the milestone dates.",
            "Signed off by the programme board.",
            "Review notes follow on the next page.",
            f"Page {n} of 3",
        ]
        for n in (1, 2, 3)
    ]
    text = parse(FileKind.PDF, f.pdf_lines(pages)).text
    assert "Brightline programme" not in text and "Page" not in text
    for n in (1, 2, 3):
        assert f"Body line {n} with the milestone dates." in text
    # Repeated, but not at a page edge: content, kept on every page.
    assert text.count("Signed off by the programme board.") == 3


def test_pdf_running_text_rules_keep_content() -> None:
    # Identical pages: dropping the repeated line would empty them, so it is kept.
    identical = parse(FileKind.PDF, f.text_pdf("Final exam: 12 May 2026.", pages=2)).text
    assert identical.count("Final exam: 12 May 2026.") == 2
    # One page, header in the body's size: it can't be told from a title, so only the page
    # number goes.
    single = parse(
        FileKind.PDF, f.pdf_lines([["Course handbook", "Week 3 of 14 covers testing.", "1 / 1"]])
    ).text
    assert "Course handbook" in single and "Week 3 of 14" in single and "1 / 1" not in single
    # Lines that start alike on every page ("Week 1", "Week 2") are not one repeated line.
    weeks = parse(
        FileKind.PDF, f.pdf_lines([[f"Week {n}", f"Reading for week {n}."] for n in (1, 2)])
    ).text
    assert "Week 1" in weeks and "Week 2" in weeks


def _table_page(header: tuple[float, float, float, str] | None = None) -> list:
    lines = [header] if header else []
    lines += [
        (72, 700, 14, "Project Schedule"),
        (72, 670, 10, "Issued by the SE Office."),
        (72, 640, 9, "Milestone"),
        (200, 640, 9, "Date"),
        (72, 623, 9, "Proposal defence"),
        (200, 623, 9, "Wednesday 4 February 2026,"),  # a wrapped cell: two lines
        (200, 612, 9, "11:00"),
        (72, 595, 9, "Midterm evaluation"),
        (200, 595, 9, "Thursday 23 April 2026"),
        (72, 560, 10, "Contact the office with any questions."),
    ]
    return lines


def test_pdf_table_rows_keep_their_cells() -> None:
    parsed = parse(FileKind.PDF, f.placed_pdf([_table_page()]))
    rows = [b.text for b in parsed.blocks if b.kind is BlockKind.TABLE_ROW]
    assert rows == [
        "Milestone | Date",
        "Proposal defence | Wednesday 4 February 2026, 11:00",
        "Midterm evaluation | Thursday 23 April 2026",
    ]
    assert parsed.blocks[0] == Block(BlockKind.HEADING, "Project Schedule", level=2, page=1)
    assert parsed.text.endswith("Contact the office with any questions.")


def test_pdf_prose_columns_and_a_single_aligned_line_are_not_tables() -> None:
    left = [(72, 700 - 12 * n, 10, f"Left column line {n} of the notes.") for n in range(4)]
    right = [(320, 700 - 12 * n, 10, f"Right column line {n} of the notes.") for n in range(4)]
    one_row = [(72, 400, 10, "Prepared by"), (200, 400, 10, "Raj Patel")]
    parsed = parse(FileKind.PDF, f.placed_pdf([left + right + one_row]))
    assert not [b for b in parsed.blocks if b.kind is BlockKind.TABLE_ROW]
    assert "|" not in parsed.text
    # Reading order is unchanged: the whole left column, then the right one.
    assert parsed.text.index("Left column line 3") < parsed.text.index("Right column line 0")


def _split_table_pages(repeat: str, page_one_end: str | None = None) -> list[list]:
    first = [
        (72, 730, 14, "Spring Term Plan"),
        (72, 700, 10, "Milestones for the spring term are listed below."),
        # Below the page's first two lines, so the running-text rule leaves the header alone.
        (72, 670, 9, "Milestone"),
        (200, 670, 9, "Date"),
        (72, 653, 9, "Proposal defence"),
        (200, 653, 9, "4 February 2026"),
        (72, 636, 9, "Midterm evaluation"),
        (200, 636, 9, "23 April 2026"),
    ]
    if page_one_end:
        first.append((72, 600, 10, page_one_end))
    second = [
        (72, 760, 9, repeat.split(" | ")[0]),
        (200, 760, 9, repeat.split(" | ")[1]),
        (72, 743, 9, "Final defence"),
        (200, 743, 9, "June 2026"),
        (72, 726, 9, "Report hand-in"),
        (200, 726, 9, "29 May 2026"),
        (72, 690, 10, "Contact the office with any questions."),
    ]
    return [first, second]


def test_pdf_table_header_repeated_on_the_next_page_is_kept_once() -> None:
    rows = [
        b.text
        for b in parse(FileKind.PDF, f.placed_pdf(_split_table_pages("Milestone | Date"))).blocks
        if b.kind is BlockKind.TABLE_ROW
    ]
    assert rows == [
        "Milestone | Date",
        "Proposal defence | 4 February 2026",
        "Midterm evaluation | 23 April 2026",
        "Final defence | June 2026",
        "Report hand-in | 29 May 2026",
    ]
    # Another first row on the next page: it is a row, kept.
    other = parse(FileKind.PDF, f.placed_pdf(_split_table_pages("Stage | When"))).text
    assert other.count("Milestone | Date") == 1 and other.count("Stage | When") == 1
    # The table ended before the page break: the next page's equal row is kept too.
    ended = _split_table_pages("Milestone | Date", page_one_end="The table above is final.")
    assert parse(FileKind.PDF, f.placed_pdf(ended)).text.count("Milestone | Date") == 2


def test_pdf_single_page_running_header_is_dropped_by_position() -> None:
    header = (50, 760, 8, "DEV-01 schedules and tables - synthetic evaluation data")
    text = parse(FileKind.PDF, f.placed_pdf([_table_page(header)])).text
    assert "synthetic evaluation data" not in text
    assert text.startswith("Project Schedule")
    # Not in the top margin, not smaller than the text under it, or close to it: kept.
    for kept in (
        (50, 715, 8, "Draft for review"),  # close above the title, below the margin
        (50, 760, 14, "Project Schedule Pack"),  # a large title in the margin
    ):
        assert kept[3] in parse(FileKind.PDF, f.placed_pdf([_table_page(kept)])).text
    # Small print at the bottom may be a footnote: never dropped by position.
    footnote = [*_table_page(), (72, 40, 7, "1 Dates are in local time.")]
    assert "1 Dates are in local time." in parse(FileKind.PDF, f.placed_pdf([footnote])).text


def test_pdf_wrapped_list_items_stay_whole() -> None:
    page = [
        (72, 700, 14, "To Do"),
        (72, 670, 10, "- Send Grace Liu the revised UAT plan by Friday"),
        (72, 658, 10, "27 March"),  # wrapped: one line-pitch below, same size and x
        (72, 636, 10, "- Midterm examination: 20%, held on Saturday 14"),
        (72, 624, 10, "March 2026, 10:00"),
        (72, 612, 10, "in Hall B"),  # a second wrapped line
        (72, 590, 10, "- Chase the client export"),
        (72, 560, 14, "Hiring Note"),  # a real heading after the list
        (72, 530, 10, "The new QA engineer starts on Monday 20 April."),
        (320, 700, 10, "Right column text at the top of the page."),  # not a continuation
    ]
    blocks = parse(FileKind.PDF, f.placed_pdf([page])).blocks
    assert [(b.kind, b.text) for b in blocks] == [
        (BlockKind.HEADING, "To Do"),
        (BlockKind.LIST_ITEM, "- Send Grace Liu the revised UAT plan by Friday 27 March"),
        (
            BlockKind.LIST_ITEM,
            "- Midterm examination: 20%, held on Saturday 14 March 2026, 10:00 in Hall B",
        ),
        (BlockKind.LIST_ITEM, "- Chase the client export"),
        (BlockKind.HEADING, "Hiring Note"),
        (
            BlockKind.PARAGRAPH,
            "The new QA engineer starts on Monday 20 April. Right column text at the top of the page.",
        ),
    ]
    # Same size but a paragraph gap below the item: a new block, not a continuation.
    spaced = [(72, 700, 10, "- Bring the forms"), (72, 678, 10, "Extra notes follow here.")]
    kinds = [b.kind for b in parse(FileKind.PDF, f.placed_pdf([spaced])).blocks]
    assert kinds == [BlockKind.LIST_ITEM, BlockKind.PARAGRAPH]


def _kinds(data: bytes, kind: FileKind = FileKind.PDF) -> list[tuple[BlockKind, str]]:
    return [(b.kind, b.text) for b in parse(kind, data).blocks]


def test_pdf_headings_are_found_by_font_size() -> None:
    page = [
        (56, 760, 18, "Autonoetic assistant policy brief (for the model under"),
        (56, 738, 18, "test)"),  # a title that wraps: one heading
        (56, 710, 10, "Version 1.0 of the policy pack, with starting values."),
        (56, 680, 14, "1. Answering rules"),  # numbered, but set as a heading
        (62, 652, 10, "1. Every factual answer must be supported by evidence."),
        (56, 622, 14, "2. Time and versions"),
        (56, 594, 10, "Present: Grace Liu, James Carter and Hannah Whitfield."),
    ]
    assert _kinds(f.placed_pdf([page])) == [
        (BlockKind.HEADING, "Autonoetic assistant policy brief (for the model under test)"),
        (BlockKind.PARAGRAPH, "Version 1.0 of the policy pack, with starting values."),
        (BlockKind.HEADING, "1. Answering rules"),
        (BlockKind.LIST_ITEM, "1. Every factual answer must be supported by evidence."),
        (BlockKind.HEADING, "2. Time and versions"),
        # Sized headings exist, so a capitalised first line is not guessed to be one.
        (BlockKind.PARAGRAPH, "Present: Grace Liu, James Carter and Hannah Whitfield."),
    ]
    levels = [b.level for b in parse(FileKind.PDF, f.placed_pdf([page])).blocks if b.level]
    assert levels == [1, 2, 2]  # 18 pt is a title over 10 pt body text; 14 pt a section
    # A PDF in one size keeps the wording rule: a short title-case line is a heading.
    flat = f.pdf_lines([["Course Handbook", "Read the rules before week 3 starts."]])
    assert _kinds(flat)[0] == (BlockKind.HEADING, "Course Handbook")


def test_pdf_paragraphs_split_on_spacing_or_a_new_size() -> None:
    page = [
        (56, 760, 10, "Topics: bias and variance, regularisation and"),
        (56, 748, 10, "cross-validation."),  # one line-pitch: the same paragraph
        (56, 726, 10, "Overheard after class: the midterm might move."),  # spacing: new
        (56, 704, 9, "Table from Spring Timetable, version 1"),  # a new size: new block
        (56, 686, 9, "Course | Time | Room"),
        (56, 668, 9, "CS-401 | Monday 09:00-10:30 | Room 2.14"),
    ]
    assert _kinds(f.placed_pdf([page])) == [
        (BlockKind.PARAGRAPH, "Topics: bias and variance, regularisation and cross-validation."),
        (BlockKind.PARAGRAPH, "Overheard after class: the midterm might move."),
        (BlockKind.PARAGRAPH, "Table from Spring Timetable, version 1"),
        # Rows drawn as text lines, two or more with the same cells: table rows.
        (BlockKind.TABLE_ROW, "Course | Time | Room"),
        (BlockKind.TABLE_ROW, "CS-401 | Monday 09:00-10:30 | Room 2.14"),
    ]


def test_txt_table_rows_need_two_rows_of_the_same_width() -> None:
    text = (
        "District counts\n\nDistrict | Labelled field patches\n\nSahiwal | 710\n\n"
        "Okara | 620\n\nCounts are from March.\n\nNote: field | crop is one label.\n\n"
        "A | B | C\n\nOnly | two"
    )
    kinds = _kinds(text.encode(), FileKind.TXT)
    assert kinds[1:4] == [
        (BlockKind.TABLE_ROW, "District | Labelled field patches"),
        (BlockKind.TABLE_ROW, "Sahiwal | 710"),
        (BlockKind.TABLE_ROW, "Okara | 620"),
    ]
    # A one-off " | " line, and lone rows of other widths, stay text.
    assert all(k is not BlockKind.TABLE_ROW for k, _ in kinds[4:])
    assert parse(FileKind.TXT, text.encode()).text.replace("\n\n", "\n") == text.replace(
        "\n\n", "\n"
    )


def test_txt_markdown_tables_become_table_rows() -> None:
    text = (
        "# Results\n\n"
        "| District | Patches | Note |\n"
        "|:---|---:|:---:|\n"
        "| Sahiwal | 710 | north \\| west |\n"
        "| Okara | 620 | |\n"
        "\n"
        "After the table.\n\n"
        "Name|Role\n"
        "-|-\n"
        "Noor|annotator\n\n"
        "Not a table | just a pipe\n"
        "---\n"
    )
    kinds = _kinds(text.encode(), FileKind.TXT)
    assert kinds[:5] == [
        (BlockKind.HEADING, "Results"),
        (BlockKind.TABLE_ROW, "District | Patches | Note"),  # the separator line is dropped
        (BlockKind.TABLE_ROW, "Sahiwal | 710 | north | west"),  # an escaped pipe stays in its cell
        (BlockKind.TABLE_ROW, "Okara | 620 |"),
        (BlockKind.PARAGRAPH, "After the table."),
    ]
    # Outer pipes are optional.
    assert kinds[5:7] == [
        (BlockKind.TABLE_ROW, "Name | Role"),
        (BlockKind.TABLE_ROW, "Noor | annotator"),
    ]
    # A pipe line followed by a horizontal rule ("---", no pipe) is not a table.
    assert (BlockKind.TABLE_ROW, "Not a table | just a pipe") not in kinds
    assert "|:---|" not in parse(FileKind.TXT, text.encode()).text


def test_corrupt_pdf_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse(FileKind.PDF, f.corrupt_pdf())


# --- chunker ---------------------------------------------------------------------------------


def _long_document() -> ParsedDocument:
    sentence = "The supervisor asked for the revised charter before the review meeting. "
    blocks = [
        Block(BlockKind.HEADING, "PROJECT PLAN", 1),
        Block(BlockKind.PARAGRAPH, "Overview of the plan and its milestones."),
        Block(BlockKind.HEADING, "Milestones", 2),
        Block(BlockKind.PARAGRAPH, (sentence * 90).strip()),  # longer than MAX_TOKENS
        Block(BlockKind.HEADING, "Risks", 2),
        Block(BlockKind.PARAGRAPH, "Vendor keys may arrive late."),
    ]
    return ParsedDocument(tuple(blocks))


def test_chunks_are_exact_substrings_within_limits() -> None:
    document = _long_document()
    canonical = document.text
    chunks = chunk_document(document, VERSION)
    assert len(chunks) >= 4
    for chunk in chunks:
        assert canonical[chunk.char_start : chunk.char_end] == chunk.text
        assert chunk.token_count == count_tokens(chunk.text) <= MAX_TOKENS
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_chunking_is_deterministic_and_version_scoped() -> None:
    document = _long_document()
    first, second = chunk_document(document, VERSION), chunk_document(document, VERSION)
    assert [c.id for c in first] == [c.id for c in second]
    assert {c.id for c in first}.isdisjoint({c.id for c in chunk_document(document, OTHER_VERSION)})


def test_headings_start_chunks_and_are_tracked() -> None:
    chunks = chunk_document(_long_document(), VERSION)
    assert chunks[0].text.startswith("PROJECT PLAN")
    assert any(
        c.text.startswith("Risks") and c.heading_path == ("PROJECT PLAN", "Risks") for c in chunks
    )
    assert all(c.heading_path[:1] == ("PROJECT PLAN",) for c in chunks)


def test_language_detection_for_keyword_dictionaries() -> None:
    assert detect_language("Kal FYP demo hai aur Ali se baat karni hai.") == "ur-Latn"
    assert detect_language("The final exam is on 12 May in Hall B.") == "en"
    assert detect_language("") == "en"


# --- deterministic embedder and collections -----------------------------------------------------


def test_hashing_embedder_is_deterministic_and_normalised() -> None:
    embedder = HashingEmbedder()
    a, b, c = embedder.embed(["final exam date", "final exam date", "vendor keys late"])
    assert a == b and a != c and len(a) == embedder.dimension
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0, rel_tol=1e-9)
    similar = sum(
        x * y for x, y in zip(a, embedder.embed(["the final exam date moved"])[0], strict=True)
    )
    unrelated = sum(x * y for x, y in zip(a, c, strict=True))
    assert similar > unrelated


def test_collection_names_are_per_user_and_valid() -> None:
    a = chunk_collection(VERSION, "hash-v1-256")
    b = chunk_collection(OTHER_VERSION, "hash-v1-256")
    assert a != b and a.startswith(f"u{VERSION.hex}")
    assert re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{1,510}[a-zA-Z0-9]", a)
    assert chunk_collection(VERSION, "BAAI/bge-base-en-v1.5").endswith("baai-bge-base-en-v1-5")


def test_an_eml_upload_parses_like_a_gmail_message() -> None:
    """The fallback goes through the shared email normalizer (A17): subject, header paragraph,
    new body text; the quoted earlier message is not indexed."""
    data = (
        b"From: Ayesha Siddiqui <student@example.edu>\r\n"
        b"To: Dr. Sana Javed <sana.javed@example.edu>\r\n"
        b"Subject: Re: FYP progress review moved\r\n"
        b"Date: Mon, 15 Dec 2025 11:40:00 +0500\r\n"
        b"Message-ID: <gantt-reply@example.edu>\r\n\r\n"
        b"Noted, I will send the updated Gantt chart by Thursday evening.\r\n\r\n"
        b"On Mon, 15 Dec 2025 at 09:12, Dr. Sana Javed wrote:\r\n"
        b"> The review moves to Friday.\r\n"
    )
    document = parse(FileKind.EML, data)
    assert [b.kind for b in document.blocks] == [
        BlockKind.HEADING,
        BlockKind.PARAGRAPH,
        BlockKind.PARAGRAPH,
    ]
    assert (
        document.blocks[2].text == "Noted, I will send the updated Gantt chart by Thursday evening."
    )
    assert "review moves to Friday" not in document.text
