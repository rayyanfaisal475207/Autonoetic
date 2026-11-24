"""Parsed document model.

A parser turns bytes into ordered ``Block`` s. The document's canonical text is the blocks'
normalised text joined by a blank line. Chunk offsets and, later, evidence spans are
positions in that canonical text, so they can always be checked against it.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum

BLOCK_SEPARATOR = "\n\n"


class BlockKind(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE_ROW = "table_row"


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    text: str
    level: int = 0  # heading level (1 = top); 0 for other blocks
    page: int | None = None


@dataclass(frozen=True)
class ParsedDocument:
    blocks: tuple[Block, ...]
    page_count: int | None = None
    pages_without_text: int = 0
    encoding: str | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def text(self) -> str:
        return BLOCK_SEPARATOR.join(b.text for b in self.blocks)

    @property
    def partial(self) -> bool:
        """Some pages had no text layer (for example scanned pages in a mostly-text PDF)."""
        return self.pages_without_text > 0


_SPACES = re.compile(r"[ \t  -​  　]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def normalize_text(text: str) -> str:
    """NFC, no control characters, single spaces, trimmed lines, no empty lines."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def make_block(
    kind: BlockKind, text: str, *, level: int = 0, page: int | None = None
) -> Block | None:
    cleaned = normalize_text(text)
    return Block(kind, cleaned, level, page) if cleaned else None
