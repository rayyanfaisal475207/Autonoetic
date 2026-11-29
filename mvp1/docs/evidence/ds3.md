# Evidence — DS3 layout-hard parsing files (E01)

| Field | Value |
|---|---|
| Epic | DS2 / DS3 generated gold: the layout-hard part of DS3 |
| Lane | D — Dataset |
| Status | **15 layout-hard files built and scored.** E01 mean **0.9894**, min **0.9326** (target: mean ≥ 0.98). Still open for DS3: the 15 RPWC renders (M2), and the DVC remote. |
| Recorded | 2026-11-30 |

Requirement (README §5.5): "60 files: 15 per MVP 1 world plus 15 RPWC renders, including at least 10 layout-hard files (tables, multi-column pages, headers and footers)". The 96 DS1 transcripts already give each world more than 15 plain files ([ds1.md](ds1.md)). This record covers the layout-hard files.

## What was delivered

| Change | Where |
|---|---|
| Layout-hard renderer and CLI: deterministic, refuses the locked test partition before reading or writing anything | `tools/world-generator/autonoetic_worldgen/layout.py` |
| Tests: 15 files, byte-identical rebuilds, real layout features, gold equals the world transcripts, E01 with the backend parser, locked test refused | `tools/world-generator/tests/test_layout.py` (7 tests) |
| Parser fix: PDF running headers, footers and page numbers are dropped | `services/backend/autonoetic/parsing/parsers.py` (`_strip_running_text`), tests in `tests/unit/test_parsing.py` |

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

| File | Pages | Gold chars | Before the parser fix | **After** |
|---|---|---|---|---|
| dev-01-tables.pdf | 1 | 609 | 0.9237 | **0.9326** |
| dev-01-tables.docx | – | 609 | 1.0000 | **1.0000** |
| dev-01-columns.pdf | 3 | 5,723 | 0.9815 | **1.0000** |
| dev-01-columns.docx | – | 5,723 | 1.0000 | **1.0000** |
| dev-01-mixed.pdf | 3 | 6,333 | 0.9815 | **0.9978** |
| dev-02-tables.pdf | 1 | 1,467 | 0.9635 | **0.9675** |
| dev-02-tables.docx | – | 1,467 | 1.0000 | **1.0000** |
| dev-02-columns.pdf | 2 | 3,605 | 0.9804 | **1.0000** |
| dev-02-columns.docx | – | 3,605 | 1.0000 | **1.0000** |
| dev-02-mixed.pdf | 3 | 5,073 | 0.9758 | **0.9960** |
| val-01-tables.pdf | 1 | 779 | 0.9426 | **0.9497** |
| val-01-tables.docx | – | 779 | 1.0000 | **1.0000** |
| val-01-columns.pdf | 2 | 3,838 | 0.9816 | **1.0000** |
| val-01-columns.docx | – | 3,838 | 1.0000 | **1.0000** |
| val-01-mixed.pdf | 3 | 4,618 | 0.9752 | **0.9974** |
| **Mean / min** | | | 0.9804 / 0.9237 | **0.9894 / 0.9326** |

DS1 is unchanged: all 96 files still parse at the DS1 thresholds with the fix (`test_backend_parses_every_file_at_e01_quality`, all 39 generator tests pass). They are one-page files with no repeated edge lines.

A character diff of every PDF against its gold leaves only the two causes in the findings below. No text was lost, garbled or reordered: two-column reading order is right in every file, and so is text that flows across columns and pages.

## Parser findings

1. **Fixed: PDF running headers, footers and page numbers were kept as body text.** They cost 0.016–0.022 F1 on every multi-page PDF. The fix (`_strip_running_text`) is deliberately conservative. A line is dropped only if it is one of the first or last two non-empty lines of its page, and either:
   - it is a page number ("Page 3", "Page 3 of 7", "3 / 7"); or
   - the PDF has two or more pages with text and the same line, compared exactly, is at the edge of every one of them.

   Repeated lines are kept if dropping them would leave a page empty (identical pages), and lines that only differ in a number ("Week 1", "Week 2") are not treated as one repeated line. Unit tests cover each rule. A known edge case remains: a table that starts at the very top of page 1 and repeats its header row at the top of every later page would lose that header row.
2. **Open: PDF table rows lose their `" | "` cell separators.** pypdf returns a row's cells separated by a space, so the cell text survives in order but the row structure doesn't. Alone this costs 0.014–0.024 F1 on the tables PDFs (0.9765, 0.9862 and 0.9844 with the header removed by hand) and 0.002–0.004 on the mixed PDFs. Recovering cells needs text positions (for example pypdf's `visitor_text` x/y) or a table extractor. That isn't a small change, so it's left for MVP1 3's owner. It matters for evidence quotes that span a PDF table row: the DOCX version of the same table quotes `Milestone | Date`, the PDF version `Milestone Date`.
3. **Open: a one-page PDF keeps its running header.** On one page, a header can't be told apart from a title without its position on the page, so only the "Page 1 of 1" footer is dropped. This is the rest of the tables PDFs' loss (about 55 characters each). A position-based rule (text above the top margin) would need the same positional extraction as finding 2.
4. **Note: the DOCX parser ignores layout completely.** It reads the body XML in order, so two columns, headers and footers, merged cells and repeating header rows all score 1.000. The flip side: real content placed in a DOCX header or footer (for example a confidentiality notice or a document number) is never indexed. Under the gold convention above that is correct, but it is a product decision worth recording.

## Not covered

- A table split across a page break with its header row repeated. `repeatRows` is set, but no table in these worlds is long enough to split. The gold convention for it is defined above.
- Scanned or image-only layouts. OCR is out of MVP 1, and the robustness set already covers a scanned page.
- The 15 RPWC renders (M2, lane M), which complete DS3's 60 files.
