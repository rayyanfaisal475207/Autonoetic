"""Normalization and blocking keys for identity resolution (MVP2 1; REQ-4.8-02).

* An address is lower-cased and trimmed; ``is_role_account`` flags shared or automated
  mailboxes (office@, noreply@ ...), which never ground an automatic merge (REQ-4.8-03).
* A name is folded like MVP 1's ``name_key`` (titles such as "Dr." dropped, punctuation folded,
  case-folded), then diacritics are stripped and the words are sorted: "Khan, Ali" and
  "Dr. Ali Khan" share the blocking key ``ali khan``.
* ``jaro_winkler`` is the name-similarity feature. rapidfuzz is not a dependency of this
  project (and none may be added), so it is implemented here, following Winkler (1990): Jaro
  similarity with a common-prefix bonus of 0.1 per character for up to four characters.

Pure functions only: no database, no model.
"""

import hashlib
import unicodedata

from autonoetic.email.mime import is_role_account as _role_local_part
from autonoetic.extraction.verify import name_key

MAX_VALUE = 320
PREFIX_SCALE = 0.1
MAX_PREFIX = 4
# "I", "me", "my" ... in a note the user wrote: the user's own is_self entity (REQ-4.8-04).
SELF_WORDS = frozenset({"i", "me", "myself", "my", "mine", "i'm", "im"})


def strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def name_block_key(name: str) -> str:
    """The token-sorted, folded name key used for blocking ("" when nothing is left)."""
    key = name_key(strip_diacritics(name))
    return " ".join(sorted(key.split()))[:MAX_VALUE].strip()


def name_tokens(block_key: str) -> list[str]:
    return [t for t in block_key.split(" ") if t]


def normalize_email(address: str | None) -> str | None:
    """A plausible address, lower-cased; None for anything that is not one."""
    if not address:
        return None
    value = address.strip().strip("<>").strip().lower()
    local, at, domain = value.partition("@")
    if not at or not local or "." not in domain or " " in value or len(value) > MAX_VALUE:
        return None
    return value


def email_domain(address: str | None) -> str | None:
    return address.rsplit("@", 1)[1] if address and "@" in address else None


def is_role_account(address: str | None) -> bool:
    return bool(address) and _role_local_part(address or "")


def alias_hash(alias_type: str, normalized: str) -> str:
    return hashlib.sha256(f"{alias_type}:{normalized}".encode()).hexdigest()


def is_self_word(name: str | None) -> bool:
    return bool(name) and name_key(name or "") in SELF_WORDS


def jaro(a: str, b: str) -> float:
    if a == b:
        return 1.0 if a else 0.0
    if not a or not b:
        return 0.0
    window = max(len(a), len(b)) // 2 - 1
    window = max(window, 0)
    a_matched = [False] * len(a)
    b_matched = [False] * len(b)
    matches = 0
    for i, char in enumerate(a):
        low, high = max(0, i - window), min(len(b), i + window + 1)
        for j in range(low, high):
            if not b_matched[j] and b[j] == char:
                a_matched[i] = b_matched[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    transpositions = 0
    j = 0
    for i, char in enumerate(a):
        if not a_matched[i]:
            continue
        while not b_matched[j]:
            j += 1
        if char != b[j]:
            transpositions += 1
        j += 1
    m = float(matches)
    return (m / len(a) + m / len(b) + (m - transpositions / 2) / m) / 3


def jaro_winkler(a: str, b: str) -> float:
    """Jaro-Winkler similarity in [0, 1]; 1.0 only for equal strings."""
    similarity = jaro(a, b)
    prefix = 0
    for x, y in zip(a[:MAX_PREFIX], b[:MAX_PREFIX], strict=False):
        if x != y:
            break
        prefix += 1
    return similarity + prefix * PREFIX_SCALE * (1 - similarity)


def token_overlap(a: set[str], b: set[str]) -> float:
    """Jaccard overlap of two token sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
