"""Positions of PDF text, for the layout rules ``pypdf``'s plain text can't express.

``pypdf`` returns a page as lines in content-stream order. Its ``visitor_text`` callback sees
the same text, chunk by chunk, together with the text and transformation matrices, so each
line can carry where it starts, how large its font is, and where each of its chunks starts.
Two rules use that:

* **Table rows** (``table_items``): ``pypdf`` loses a table's cell boundaries. Depending on
  how the PDF draws the cells, a row ``Milestone | Date`` comes out as two lines
  (``Milestone``, ``Date``) or as one (``Milestone Date``). Cells are rebuilt from positions:
  every chunk is a *piece* that starts at its own x. A *run* is a cell's pieces: same x, same
  size, each one line-pitch below the last. Runs that start at the same y, each to the right
  of the last, form a row. A *table* is two or more consecutive rows with the same column
  positions; only those become ``cell | cell`` rows, so columns of prose, a line with a bold
  word, or a one-off aligned line stay text.
* **A running header on its own** (``is_running_header``): the multi-page rule in
  ``parsers._running_text`` needs repetition, which a one-page PDF can't show. A page's
  first line is a header if it sits in the top margin, is set smaller than the text under it
  and the page's body text, and is clearly apart from it. A title is larger than the body, so
  it stays. Only the top of the page: small text at the bottom may be a footnote.

If the chunks don't add up to ``pypdf``'s own text, positions are not used at all.
"""

import statistics
from dataclasses import dataclass, field

from pypdf import PageObject

ROW_TOLERANCE = 1.0  # points: cells of one row start on the same baseline
LINE_PITCH = 1.6  # a cell's next line is at most this many font sizes below the last
HEADER_BAND = 0.08  # the top 8% of the page is the top margin
HEADER_GAP = 2.0  # a header is at least this many of the next line's font sizes above it


@dataclass(frozen=True)
class Piece:
    """Text drawn from one position: one ``visitor_text`` chunk."""

    text: str
    x: float
    y: float
    size: float


@dataclass(frozen=True)
class Line:
    text: str
    pieces: tuple[Piece, ...] = field(default=())

    @property
    def first(self) -> Piece | None:
        return self.pieces[0] if self.pieces else None


def _multiply(m: list[float], n: list[float]) -> list[float]:
    return [
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    ]


def page_lines(page: PageObject) -> tuple[str, list[Line]]:
    """The page's ``pypdf`` text and its lines, with the pieces each line is drawn from."""
    chunks: list[tuple[str, float, float, float]] = []

    def visit(text: str, cm: list[float], tm: list[float], _font: object, size: float) -> None:
        m = _multiply(list(tm), list(cm))
        chunks.append((text, m[4], m[5], abs(size) * (m[2] ** 2 + m[3] ** 2) ** 0.5))

    text = page.extract_text(visitor_text=visit) or ""
    if "".join(c[0] for c in chunks) != text:
        return text, [Line(line) for line in text.split("\n")]
    lines: list[Line] = []
    parts: list[str] = []
    pieces: list[Piece] = []
    for chunk, x, y, size in chunks:
        for index, part in enumerate(chunk.split("\n")):
            if index:
                lines.append(Line("".join(parts), tuple(pieces)))
                parts, pieces = [], []
            parts.append(part)
            if part.strip():
                pieces.append(Piece(part.strip(), x, y, size))
    lines.append(Line("".join(parts), tuple(pieces)))
    return text, lines


def is_running_header(lines: list[Line], page_top: float, page_height: float) -> bool:
    """Whether the page's first line is page furniture above the body (see module notes)."""
    filled = [line for line in lines if line.text.strip()]
    if len(filled) < 2:
        return False
    first, after = filled[0].first, filled[1].first
    if first is None or after is None:
        return False
    body = statistics.median(p.size for line in filled[1:] for p in line.pieces[:1])
    return (
        first.y >= page_top - HEADER_BAND * page_height
        and first.size < after.size - 0.5
        and first.size < body - 0.5
        and first.y - after.y >= HEADER_GAP * after.size
    )


@dataclass
class _Run:
    pieces: list[tuple[int, Piece]]  # (line index, piece)
    x: float
    top: float
    bottom: float
    size: float

    @property
    def text(self) -> str:
        return " ".join(piece.text for _, piece in self.pieces)


def _runs(lines: list[Line]) -> list[_Run]:
    runs: list[_Run] = []
    for index, line in enumerate(lines):
        for piece in line.pieces:
            last = runs[-1] if runs else None
            if (
                last is not None
                and abs(piece.x - last.x) <= ROW_TOLERANCE
                and abs(piece.size - last.size) <= 0.5
                and 0 < last.bottom - piece.y <= LINE_PITCH * piece.size
            ):
                last.pieces.append((index, piece))
                last.bottom = piece.y
            else:
                runs.append(_Run([(index, piece)], piece.x, piece.y, piece.y, piece.size))
    return runs


def _rows(runs: list[_Run]) -> list[list[_Run]]:
    rows: list[list[_Run]] = []
    for run in runs:
        row = rows[-1] if rows else None
        if (
            row is not None
            and abs(run.top - row[0].top) <= ROW_TOLERANCE
            and run.x > row[-1].x + ROW_TOLERANCE
            and abs(run.size - row[0].size) <= 0.5
        ):
            row.append(run)
        else:
            rows.append([run])
    return rows


def _same_columns(a: list[_Run], b: list[_Run]) -> bool:
    return len(a) == len(b) and all(
        abs(p.x - q.x) <= ROW_TOLERANCE for p, q in zip(a, b, strict=True)
    )


def _line_indices(row: list[_Run]) -> set[int]:
    return {index for run in row for index, _ in run.pieces}


def table_items(lines: list[Line]) -> list[Line | str]:
    """The page's lines, with each table row replaced by its ``cell | cell`` text (a ``str``).

    Lines that are not in a table come back unchanged and in order, blank lines included.
    """
    rows = _rows(_runs(lines))
    # A row may only take whole lines: a line with pieces outside the row stays text.
    owners: dict[int, set[int]] = {}
    for number, row in enumerate(rows):
        for index in _line_indices(row):
            owners.setdefault(index, set()).add(number)
    whole = [
        all(owners[i] == {number} for i in _line_indices(row)) for number, row in enumerate(rows)
    ]

    in_table = [False] * len(rows)
    start = 0
    while start < len(rows):
        end = start
        if len(rows[start]) >= 2 and whole[start]:
            while (
                end + 1 < len(rows) and whole[end + 1] and _same_columns(rows[start], rows[end + 1])
            ):
                end += 1
        if end > start:
            for number in range(start, end + 1):
                in_table[number] = True
        start = end + 1

    table_rows: dict[int, str] = {}  # first line index of a row -> its text
    consumed: set[int] = set()
    for row, table in zip(rows, in_table, strict=True):
        if table:
            indices = _line_indices(row)
            table_rows[min(indices)] = " | ".join(run.text for run in row)
            consumed |= indices

    items: list[Line | str] = []
    for index, line in enumerate(lines):
        if index in table_rows:
            items.append(table_rows[index])
        elif index not in consumed:
            items.append(line)
    return items
