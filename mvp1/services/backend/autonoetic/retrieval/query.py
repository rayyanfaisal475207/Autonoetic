"""Query understanding (deterministic): terms, time point, history intent and date hints.

MVP 1 uses rules only, so the same question always gets the same plan. A model rewrite can be
added behind the same ``QueryPlan`` later; nothing downstream depends on how it was made.

R5 (REQ-4.9-02, -06): the plan also holds the question's required slots (``retrieval.slots``),
its purpose (``chat`` unless a caller says otherwise; eligibility is decided for it) and an
optional source filter: when set, only candidates from those sources answer.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from dateparser.search import search_dates

from autonoetic.retrieval.slots import required_slots

_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")
_DATE_SPAN = re.compile(r"\d|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "before",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "right",
        "should",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "about",
        "any",
        "still",
        "now",
        "isn't",
        "is",
        "it's",
        "tell",
        "please",
        "kab",
        "hai",
        "ki",
        "ka",
        "ke",
        "mein",
        "ko",
        "se",
        "kis",
        "kya",
    ]
)
# Asking about the past: "originally", "before it was revised", "used to", "the old date".
HISTORY = re.compile(
    r"\b(originally|original|initially|previous(ly)?|used to|before (it|the|they|that) "
    r"((last|most recently) )?(was|were|moved|changed|got)|old (date|value|room|time)|"
    r"first (planned|scheduled)|before (the )?(last )?(change|revision|update)|"
    r"how (has|have|did)( [\w'-]+){0,6} chang(e|ed)|over time|what (has|have) changed|"
    # "before I corrected it", "before my correction" (G11; DEV-01..03 c113, c114)
    r"before (i|you|we) (last )?(corrected|changed|updated|edited|fixed)|"
    r"before (my|your|our|the) (last )?(correction|edit)|"
    # "Where was the demo going to be held ...?" (DEV-01 c113)
    r"(was|were)( [\w'-]+){0,5} (going|supposed|meant) to)\b",
    re.I,
)


@dataclass(frozen=True)
class QueryPlan:
    question: str
    terms: list[str]
    time_point: datetime  # answer as of this moment (the simulated or real now)
    include_history: bool  # superseded versions may answer ("what was it originally?")
    dates: list[date] = field(default_factory=list)  # dates the question mentions
    language: str = "en"
    timezone: str = "UTC"  # the user's zone: events are shown and matched in local time
    slots: tuple[str, ...] = ()  # what the question asks for (time, place, person, ...)
    purpose: str = "chat"  # what the evidence is used for: eligibility is decided for it
    sources: tuple[UUID, ...] = ()  # only these sources answer; empty: every eligible source


def terms_of(text: str) -> list[str]:
    seen: list[str] = []
    for word in _WORD.findall(text.lower()):
        keep = (len(word) > 2 or any(c.isdigit() for c in word)) and word not in STOPWORDS
        if keep and word not in seen:
            seen.append(word)
    return seen


def plan_query(
    question: str,
    *,
    now: datetime,
    timezone: str,
    language: str = "en",
    purpose: str = "chat",
    sources: tuple[UUID, ...] = (),
) -> QueryPlan:
    zone = ZoneInfo(timezone)
    found = (
        search_dates(
            question,
            languages=["en"],
            settings={
                "RELATIVE_BASE": now.astimezone(zone).replace(tzinfo=None),
                "PREFER_DATES_FROM": "future",
                "DATE_ORDER": "DMY",
                "REQUIRE_PARTS": ["day", "month"],
            },
        )
        or []
    )
    # Only spans that name a date ("7 April", "23 March"), not words like "now" or "today".
    dates = sorted({moment.date() for span, moment in found if _DATE_SPAN.search(span)})
    return QueryPlan(
        question=question,
        terms=terms_of(question),
        time_point=now,
        include_history=bool(HISTORY.search(question)),
        dates=dates,
        language=language,
        timezone=timezone,
        slots=required_slots(question),
        purpose=purpose,
        sources=tuple(sorted(set(sources), key=str)),
    )
