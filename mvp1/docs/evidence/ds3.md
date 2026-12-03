# Evidence — DS3 layout-hard parsing files (E01)

| Field | Value |
|---|---|
| Epic | DS2 / DS3 generated gold: the layout-hard part of DS3 |
| Lane | D — Dataset |
| Status | **15 layout-hard files built and scored.** E01 mean **1.0000**, min **1.0000** (target: mean ≥ 0.98), after the second parser fix on 2026-12-03 (0.9894 / 0.9326 before it). Still open for DS3: the 15 RPWC renders (M2), and the DVC remote. |
| Recorded | 2026-11-30; parser fixes 2 and 3 on 2026-12-03 |

Requirement (README §5.5): "60 files: 15 per MVP 1 world plus 15 RPWC renders, including at least 10 layout-hard files (tables, multi-column pages, headers and footers)". The 96 DS1 transcripts already give each world more than 15 plain files ([ds1.md](ds1.md)). This record covers the layout-hard files.

## What was delivered

| Change | Where |
|---|---|
| Layout-hard renderer and CLI: deterministic, refuses the locked test partition before reading or writing anything | `tools/world-generator/autonoetic_worldgen/layout.py` |
| Tests: 15 files, byte-identical rebuilds, real layout features, gold equals the world transcripts, E01 with the backend parser, locked test refused | `tools/world-generator/tests/test_layout.py` (7 tests) |
| Parser fix 1: PDF running headers, footers and page numbers are dropped | `services/backend/autonoetic/parsing/parsers.py` (`_running_text`), tests in `tests/unit/test_parsing.py` |
| Parser fix 2 (2026-12-03): PDF table rows keep their cells as `cell \| cell`, and a one-page PDF's running header is dropped by its position | `services/backend/autonoetic/parsing/pdf_layout.py`, tests in `tests/unit/test_parsing.py` |
| Parser fix 3 (2026-12-03): a PDF list item's wrapped lines are joined back onto it by position (finding 5) | `services/backend/autonoetic/parsing/parsers.py` (`_join_list_continuations`), test in `tests/unit/test_parsing.py` |

Build and score (the generated files are ignored by git, under `datasets/**`, so they will be DVC-tracked like the worlds):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.layout datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/val-01 --out datasets/ds3/layout-hard
```

```powershell
uv run --package autonoetic-backend python -m autonoetic.parsing.quality datasets/ds3/layout-hard
```

The renderer reads each world's specification and renders its transcripts in memory, so it doesn't need a built world. The output is 377 KB for 15 files, their 15 gold transcripts and `manifest.json` (SHA-256 of each file and its gold, source document versions, library versions).

## The files

Each world (DEV-01, DEV-02, VAL-01) gets five files. Each file packs the latest version of the world's synthetic documents, in `documents.yaml` order. Documents with a planted injection are left out. Every page has a running header ("`<WORLD>` *pack title* · synthetic evaluation data", with a rule under it) and a "Page n of N" footer.

| Layout | Format | Content | Hard features |
|---|---|---|---|
| `tables` | PDF | documents that contain a table | real ReportLab tables: grid, shaded bold header row, a caption row spanning all columns, wrapped cells; one page |
| `tables` | DOCX | the same | Word `Table Grid` tables, bold header row marked as a repeating header (`w:tblHeader`), caption row merged across all columns (`w:gridSpan`); header part, and a footer with `PAGE` / `NUMPAGES` fields |
| `columns` | PDF | documents without a table | two-column frames, text flowing across columns and pages; 2–3 pages |
| `columns` | DOCX | the same | two-column section (`w:cols w:num="2"`); header and field footer |
| `mixed` | PDF | all documents | two columns with tables inside the columns; 3 pages |

The pack files are parsing gold only. No timeline step uploads them, so they change no case, ledger fact or extraction span.

## Gold transcript convention

The gold is the canonical text the parser should produce, the same convention as DS1 (`autonoetic_worldgen/text.py`), and it doesn't depend on the format:

- **Body blocks in reading order**, joined by a blank line. Headings and paragraphs are as written, list items keep their leading `"- "`, and each table row is its cells joined by `" | "`.
- **Two-column pages** read the whole left column, then the right column.
- **A table's header row** is an ordinary row and appears once, even where a renderer repeats it on a new page.
- **A caption row merged across all columns** is one row with one cell. The DOCX parser already keeps one copy of a merged cell.
- **Running headers, footers and page numbers are not in the gold.** They are page furniture repeated on every page, not document content: they would add "Page 2 of 3" to chunks and evidence. The DOCX parser already reads only the body, so the rule is the same for both formats.

## E01 results

Scored with the backend's own parser and `autonoetic.parsing.quality.char_f1` (whitespace-normalised character F1).

| File | Pages | Gold chars | Before the parser fixes | After fix 1 | **After fix 2** |
|---|---|---|---|---|---|
| dev-01-tables.pdf | 1 | 609 | 0.9237 | 0.9326 | **1.0000** |
| dev-01-tables.docx | – | 609 | 1.0000 | 1.0000 | **1.0000** |
| dev-01-columns.pdf | 3 | 5,723 | 0.9815 | 1.0000 | **1.0000** |
| dev-01-columns.docx | – | 5,723 | 1.0000 | 1.0000 | **1.0000** |
| dev-01-mixed.pdf | 3 | 6,333 | 0.9815 | 0.9978 | **1.0000** |
| dev-02-tables.pdf | 1 | 1,467 | 0.9635 | 0.9675 | **1.0000** |
| dev-02-tables.docx | – | 1,467 | 1.0000 | 1.0000 | **1.0000** |
| dev-02-columns.pdf | 2 | 3,605 | 0.9804 | 1.0000 | **1.0000** |
| dev-02-columns.docx | – | 3,605 | 1.0000 | 1.0000 | **1.0000** |
| dev-02-mixed.pdf | 3 | 5,073 | 0.9758 | 0.9960 | **1.0000** |
| val-01-tables.pdf | 1 | 779 | 0.9426 | 0.9497 | **1.0000** |
| val-01-tables.docx | – | 779 | 1.0000 | 1.0000 | **1.0000** |
| val-01-columns.pdf | 2 | 3,838 | 0.9816 | 1.0000 | **1.0000** |
| val-01-columns.docx | – | 3,838 | 1.0000 | 1.0000 | **1.0000** |
| val-01-mixed.pdf | 3 | 4,618 | 0.9752 | 0.9974 | **1.0000** |
| **Mean / min** | | | 0.9804 / 0.9237 | 0.9894 / 0.9326 | **1.0000 / 1.0000** |

DS1 is unchanged: all 96 files still parse at the DS1 thresholds with the fix (`test_backend_parses_every_file_at_e01_quality`, all 39 generator tests pass). They are one-page files with no repeated edge lines.

After fix 1, a character diff of every PDF against its gold left only findings 2 and 3 below. No text was lost, garbled or reordered: two-column reading order is right in every file, and so is text that flows across columns and pages. Fix 2 closed both, and every file now matches its gold exactly after whitespace normalisation. The backend's 179 unit tests and the generator's 39 tests (DS1's 96 files at E01 quality among them) pass with it.

## Parser findings

1. **Fixed: PDF running headers, footers and page numbers were kept as body text.** They cost 0.016–0.022 F1 on every multi-page PDF. The fix (`_strip_running_text`) is deliberately conservative. A line is dropped only if it is one of the first or last two non-empty lines of its page, and either:
   - it is a page number ("Page 3", "Page 3 of 7", "3 / 7"); or
   - the PDF has two or more pages with text and the same line, compared exactly, is at the edge of every one of them.

   Repeated lines are kept if dropping them would leave a page empty (identical pages), and lines that only differ in a number ("Week 1", "Week 2") are not treated as one repeated line. Unit tests cover each rule. A known edge case remains: a table that starts at the very top of page 1 and repeats its header row at the top of every later page would lose that header row.
2. **Fixed (2026-12-03): PDF table rows lost their `" | "` cell separators.** pypdf put each cell on its own line, or joined a row's cells with a space when they share a text object, so the cell text survived in order but the row structure didn't. It cost 0.014–0.024 F1 on the tables PDFs and 0.002–0.004 on the mixed PDFs, and it mattered for evidence: the DOCX version of a table quoted `Milestone | Date`, the PDF version `Milestone Date`. The fix (`pdf_layout.table_items`) reads where pypdf's `visitor_text` chunks start. A cell is the chunks at one x, each a line below the last, so wrapped cells stay one cell. Cells that start on the same baseline, left to right, form a row. Only two or more consecutive rows with the same column positions count as a table, and a row must own every chunk of its lines, so two columns of prose, a line with a bold word, or a single aligned line ("Prepared by    Raj Patel") stay text. Table rows are now `table_row` blocks, as in DOCX. If the chunks don't add up to pypdf's own text, positions aren't used.
3. **Fixed (2026-12-03): a one-page PDF kept its running header.** The fix (`pdf_layout.is_running_header`) drops a page's first line only if it sits in the top 8% of the page, is set smaller than both the line under it and the page's body text, and is at least two of that line's font sizes above it. A title is larger than the body and stays; so does a same-size first line (the earlier rule is unchanged). The rule is for the top only: small print at the bottom may be a footnote, and footers are still dropped by repetition or as page numbers. This was about 55 characters of each tables PDF's loss.
4. **Note: the DOCX parser ignores layout completely.** It reads the body XML in order, so two columns, headers and footers, merged cells and repeating header rows all score 1.000. The flip side: real content placed in a DOCX header or footer (for example a confidentiality notice or a document number) is never indexed. Under the gold convention above that is correct, but it is a product decision worth recording.

5. **Fixed (2026-12-03, not an E01 loss): a list item that wrapped in a PDF was split.** Its next line ("27 March", "2026, 09:00") passed as a heading, or was glued onto the start of the next paragraph, so a date such as "Saturday 14 March 2026, 10:00" was split across two blocks. The text was complete and in order, so E01 didn't see it, but block kinds, chunk starts and evidence quotes did. PDF text has no blank line between a list item and what follows, so the fix (`parsers._join_list_continuations`) uses positions. A line continues the item if it has the same font size, starts no further left than the item, sits one line-pitch below the item's last line, and doesn't start a list item itself. A heading (larger, or further below) still starts a new block. Across the 51 PDFs (DS3 and every world's PDF documents) the parsed text is unchanged; 6 DS3 files change blocks: 4 false headings and 8 stray paragraph starts are back inside their list items. Known limit: a paragraph set directly under a list item, in the same size and with no paragraph spacing, is read as part of the item.

## Not covered

- A table split across a page break with its header row repeated. `repeatRows` is set, but no table in these worlds is long enough to split. The gold convention for it is defined above.
- Scanned or image-only layouts. OCR is out of MVP 1, and the robustness set already covers a scanned page.
- The 15 RPWC renders (M2, lane M), which complete DS3's 60 files.
