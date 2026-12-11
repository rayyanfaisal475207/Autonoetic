"""Entity names written with other punctuation than the text: re-anchored to the text.

Small models drop or add punctuation inside a name ("ABC-12 Roof Works" for the text's
"ABC-12: Roof Works"). The verifier then finds neither the name nor its quote, rejects the
entity, and every claim about it is lost as ``unknown_subject``. When a name is not in the
batch's text as written, this looks for the same words in the same order with only
punctuation and spaces between them; if exactly one such text exists, the entity takes that
text as its name and the line it stands in as its quote. Nothing else changes, and the entity
goes through the same verification.
"""

import re
from collections.abc import Sequence

from autonoetic.extraction.draft import DraftExtraction
from autonoetic.extraction.verify import ChunkText, locate

_WORD = re.compile(r"\w+")


def _relaxed(name: str) -> re.Pattern[str] | None:
    words = _WORD.findall(name)
    if len(words) < 2:
        return None
    return re.compile(
        r"(?<!\w)" + r"[\W_]{0,3}".join(re.escape(w) for w in words) + r"(?!\w)", re.I
    )


def reanchor_names(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    entities = []
    changed = False
    for entity in draft.entities:
        name = entity.name.strip()
        if any(locate(name, c.text, fold_case=True) for c in chunks):
            entities.append(entity)
            continue
        pattern = _relaxed(name)
        found = (
            {(c.label, m.group(0), m.start()) for c in chunks for m in pattern.finditer(c.text)}
            if pattern is not None
            else set()
        )
        texts = {text for _, text, _ in found}
        if len(texts) != 1:
            entities.append(entity)
            continue
        label, text, start = min(found)
        chunk = next(c for c in chunks if c.label == label)
        line_start = chunk.text.rfind("\n", 0, start) + 1
        line_end = chunk.text.find("\n", start)
        line = chunk.text[line_start : line_end if line_end >= 0 else len(chunk.text)].strip()
        entities.append(entity.model_copy(update={"name": text, "chunk": label, "quote": line}))
        changed = True
    return draft.model_copy(update={"entities": entities}) if changed else draft


# Dates: the same words in the same order, with other separators ("Saturday 7 March 2026 at
# 10:00" for the text's "Saturday 7 March 2026, 10:00").
_DATE_TOKEN = re.compile(r"\d{1,2}:\d{2}|\w+")
_FILLER = frozenset({"at", "on", "the", "of", "by"})
_SEPARATOR = r"(?:[\s,.;:|/-]+(?:(?:at|on|the|of|by)\s+)?)"


def reanchor_dates(draft: DraftExtraction) -> DraftExtraction:
    """A claim's ``date_text`` that is not in its quote as written, but whose words are, in
    the same order with only separators or "at", "on", "the", "of", "by" between them, takes
    the quote's own wording (AUTONOETIC_EXTRACTION_STEPS "dates"). The verifier then reads
    the date from the text, as for any other date."""
    claims = []
    changed = False
    for claim in draft.claims:
        text = claim.date_text
        if not text or locate(text, claim.quote) is not None:
            claims.append(claim)
            continue
        words = [t for t in _DATE_TOKEN.findall(text) if t.lower() not in _FILLER]
        if len(words) < 2:
            claims.append(claim)
            continue
        pattern = re.compile(
            r"(?<!\w)" + _SEPARATOR.join(re.escape(w) for w in words) + r"(?!\w)", re.I
        )
        found = {m.group(0) for m in pattern.finditer(claim.quote)}
        if len(found) != 1:
            claims.append(claim)
            continue
        claims.append(claim.model_copy(update={"date_text": found.pop()}))
        changed = True
    return draft.model_copy(update={"claims": claims}) if changed else draft
