"""Stated preferences as typed proposals (REQ-4.7-02).

A preference is a ``prefers_*`` claim (``PREFERENCE_PREDICATES``), so it is verified, stored,
corrected and cited like any claim. Its typed form, ``PreferenceProposal``, adds the polarity:
"please send bullet points" prefers bullet points; "no emails after 9 pm" or "I'd rather not
get calls" avoids them. An ``avoids`` preference is stored with the qualifier ``avoid``, so
it never reads as the opposite preference; a ``prefers`` one keeps no qualifier, as every
stored preference before it.
"""

import re

from autonoetic_contracts.extraction import PREFERENCE_PREDICATES

PREFERENCE_PREDICATE_SET = frozenset(PREFERENCE_PREDICATES.values())

# A negation that governs the value: right before it, or at most three words before it.
_AVOID = re.compile(
    r"\b(?:no|not|never|don't|do not|doesn't|does not|avoid|avoids|avoiding|without|"
    r"rather not|instead of|stop|dislikes?|hates?)\b(?:\W+\w+){0,3}\W*$",
    re.I,
)


def avoids(quote: str, value: str) -> bool:
    """True when the quote states the value as something to avoid."""
    at = quote.casefold().find(value.casefold())
    if at < 0:
        return False
    return _AVOID.search(quote[:at]) is not None
