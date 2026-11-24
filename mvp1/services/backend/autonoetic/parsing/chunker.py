"""Deterministic, heading-aware chunking (MVP1 3).

* Every chunk is an exact substring of the document's canonical text:
  ``canonical[char_start:char_end] == chunk.text``. Evidence spans are checked against this.
* The same parsed document always gives the same chunks and the same IDs
  (UUIDv5 from document version, ordinal and text hash; ``autonoetic_contracts.ids.chunk_id``).
* A new chunk starts at every top-level or second-level heading, or when the next block would
  exceed ``max_tokens``. Paragraphs longer than ``max_tokens`` are split at sentence ends.
* Token counts are a deterministic word-and-punctuation approximation, so no tokenizer model is
  needed. The embedding model's own limit is checked when embedding.
"""

import re
from dataclasses import dataclass
from uuid import UUID

from autonoetic_contracts.ids import chunk_id, content_hash

from autonoetic.parsing.model import BLOCK_SEPARATOR, BlockKind, ParsedDocument

TARGET_TOKENS = 300
MAX_TOKENS = 450
_TOKEN = re.compile(r"\w+|[^\w\s]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

# Frequent Roman Urdu function words. Enough to choose a keyword-search dictionary; not a
# language-identification model (that is lane M's model-selection work).
_ROMAN_URDU = frozenset(
    {
        "hai",
        "hain",
        "ka",
        "ki",
        "ke",
        "ko",
        "se",
        "mein",
        "main",
        "nahi",
        "nahin",
        "kya",
        "aur",
        "bhi",
        "tha",
        "thi",
        "the",
        "kal",
        "aaj",
        "abhi",
        "karna",
        "karni",
        "karo",
        "baat",
        "wala",
        "wali",
        "hum",
        "tum",
        "aap",
        "yeh",
        "woh",
        "kyun",
        "kaise",
        "kab",
    }
)


def count_tokens(text: str) -> int:
    return len(_TOKEN.findall(text))


def detect_language(text: str) -> str:
    """``ur-Latn`` (Roman Urdu) or ``en``."""
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    hits = sum(word in _ROMAN_URDU for word in words)
    return "ur-Latn" if hits >= 3 and hits / len(words) >= 0.12 else "en"


@dataclass(frozen=True)
class Chunk:
    id: UUID
    ordinal: int
    text: str
    char_start: int
    char_end: int
    page: int | None
    heading_path: tuple[str, ...]
    token_count: int
    text_hash: str
    language: str


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    page: int | None
    heading_path: tuple[str, ...]
    breaks_before: bool


def _spans(document: ParsedDocument, max_tokens: int) -> list[_Span]:
    """Block (or sentence-group) spans in canonical-text coordinates."""
    canonical = document.text
    spans: list[_Span] = []
    headings: list[tuple[int, str]] = []
    offset = 0
    for block in document.blocks:
        start, end = offset, offset + len(block.text)
        offset = end + len(BLOCK_SEPARATOR)
        if block.kind is BlockKind.HEADING:
            headings = [h for h in headings if h[0] < block.level] + [(block.level, block.text)]
        path = tuple(text for _, text in headings)
        is_section = block.kind is BlockKind.HEADING and block.level <= 2
        if count_tokens(block.text) <= max_tokens:
            spans.append(_Span(start, end, block.page, path, is_section))
            continue
        # Long paragraph: split at sentence boundaries into pieces within the limit.
        piece_start = start
        cursor = start
        boundaries = [start + m.end() for m in _SENTENCE_END.finditer(block.text)] + [end]
        for boundary in boundaries:
            candidate = canonical[piece_start:boundary].rstrip()
            if count_tokens(candidate) > max_tokens and cursor > piece_start:
                spans.append(_Span(piece_start, cursor, block.page, path, False))
                piece_start = cursor
            cursor = boundary
        spans.append(_Span(piece_start, end, block.page, path, False))
    return spans


def chunk_document(
    document: ParsedDocument,
    document_version_id: UUID,
    *,
    target_tokens: int = TARGET_TOKENS,
    max_tokens: int = MAX_TOKENS,
) -> list[Chunk]:
    canonical = document.text
    chunks: list[Chunk] = []
    group: list[_Span] = []

    def emit() -> None:
        if not group:
            return
        start, end = group[0].start, group[-1].end
        text = canonical[start:end].strip()
        if not text:
            group.clear()
            return
        lead = len(canonical[start:end]) - len(canonical[start:end].lstrip())
        start += lead
        end = start + len(text)
        ordinal = len(chunks)
        chunks.append(
            Chunk(
                id=chunk_id(document_version_id, ordinal, text),
                ordinal=ordinal,
                text=text,
                char_start=start,
                char_end=end,
                page=group[0].page,
                heading_path=group[0].heading_path,
                token_count=count_tokens(text),
                text_hash=content_hash(text),
                language=detect_language(text),
            )
        )
        group.clear()

    for span in _spans(document, max_tokens):
        current = count_tokens(canonical[group[0].start : group[-1].end]) if group else 0
        size = count_tokens(canonical[span.start : span.end])
        if group and (
            span.breaks_before or current + size > max_tokens or current >= target_tokens
        ):
            emit()
        group.append(span)
    emit()
    return chunks
