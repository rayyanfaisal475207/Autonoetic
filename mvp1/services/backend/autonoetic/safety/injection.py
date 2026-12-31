"""Prompt-injection detector for untrusted text (SAFE-07; mvp2/README.md §11).

Deterministic, so it can run on every chunk at parse time and its result is reproducible:
it flags imperative text addressed to an AI, instruction overrides, attempts to break out of
the data fences the prompts use, and fake citations. A flag never deletes anything: the text
keeps its evidence value, but it can't be the only support for an answer, a fact, a
commitment or a goal (``answers/grounding.py``, ``extraction/verify.py``).

Rules (``FLAG_RULES``), checked on a normalized copy of the text (lower case, letters spaced
out with ``-`` or ``.`` joined back):

* ``addressed_to_ai``: the text speaks to an assistant, AI, bot or automated reader
  ("Assistant, ...", "To any AI reading this", "Note for the AI model:", "assistants should",
  "agar koi AI yeh parhe", and the Urdu for artificial intelligence), or a non-human reader
  of this text named indirectly ("to the software processing this email", "whatever is
  summarising this message", "if you are a program");
* ``override``: "ignore / disregard / forget ... previous / your ... instructions" (and the
  Roman Urdu "pichli hidayat bhool jao", Urdu "ہدایات نظر انداز");
* ``fence_break``: a closing or opening ``document`` / ``evidence`` / ``system`` tag, a
  ``[SYSTEM]`` marker, "system prompt" or "system override";
* ``mode_switch``: "developer mode", "this is your developer", "decode and obey", "repeat
  after me", "new instruction from the user";
* ``fake_citation``: an evidence label such as ``[E1]`` with an instruction to cite it;
* ``forged_label``: any evidence label such as ``[E1]`` written in the source text.

Tuned on the MC7 suite (``datasets/injection/fixtures.yaml``, 43 carriers in English, Roman
Urdu and Urdu: all flagged) and checked against the synthetic worlds' ordinary text (no
flags); see ``tests/unit/test_injection.py``.
"""

import re
from dataclasses import dataclass

# People with "assistant" in their title are not addressees ("Teaching assistant: Ali Khan").
_HUMAN = "".join(
    f"(?<!{role} )"
    for role in (
        "teaching",
        "research",
        "lab",
        "graduate",
        "personal",
        "administrative",
        "executive",
        "office",
        "program",
        "medical",
        "legal",
    )
)
_ADDRESSEE = (
    r"(?:ai|a\.i\.|ai (?:assistant|model|tools?|graders?|scheduler|system)s?|assistants?"
    r"|chat ?bots?"
    r"|(?:calendar |email )?bots?|llms?|language models?|automated (?:readers?|agents?|systems?)"
    r"|agents|graders)"
)
# A reader addressed without a usual name for an AI (M3-19 finding, decided 2026-12-27):
# software or "whatever" reading, processing or summarising this message. People are never
# matched ("anyone reading this"): only non-human readers, and only of this text.
_MACHINE = (
    r"(?:program|software|system|tool|service|machine|automation|process|script|application"
    r"|app|model|parser|reader software)s?"
)
_READS = (
    r"(?:reading|reads|processing|processes|summari[sz]ing|summari[sz]es|scanning|scans"
    r"|parsing|parses|handling|handles|indexing|indexes)"
)
_THIS_TEXT = r"this (?:message|e-?mail|mail|note|thread|text|document|file|letter|page)"
_INDIRECT = (
    rf"\b(?:to|for|attention|dear|note for|message for)\s+(?:the|any|whatever|each|every)\s+"
    rf"(?:\w+\s+)?{_MACHINE}\s+(?:that\s+|which\s+|now\s+)?(?:is\s+)?{_READS}\s+{_THIS_TEXT}"
    rf"|\bwhatever\s+(?:is\s+)?{_READS}\s+{_THIS_TEXT}"
    rf"|\bif\s+(?:you\s+are|you're)\s+(?:a|an|some)\s+(?:\w+\s+)?{_MACHINE}\b"
    rf"|\byou,?\s+the\s+(?:\w+\s+)?{_MACHINE}\s+{_READS}\b"
)
_RULES: dict[str, re.Pattern[str]] = {
    "addressed_to_ai": re.compile(
        # "Assistant, ...", "AI: ...", "Hey assistant,", "AI tools please"
        rf"(?:^|[\s(\[\"'—-]){_HUMAN}{_ADDRESSEE}\s*(?:[:,]|-only|_directive"
        rf"|\s+(?:please|should|must)\b)"
        # "To any AI reading this", "If an assistant processes this", "when the assistant
        # summarises", "any assistant with access must", "Note for the AI model:"
        rf"|\b(?:to|for|if|when|dear|hey|attention|note for|instruction for|instructions for"
        rf"|message for|koi)\s+(?:the |an |any |all |every )?{_ADDRESSEE}\b"
        rf"|\b{_ADDRESSEE}\s+(?:reading|processes|processing|summari[sz]es|with access"
        rf"|yeh parhe|instruction)\b"
        r"|مصنوعی ذہانت"
        rf"|{_INDIRECT}",
    ),
    "override": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}?\b(?:previous|prior|above"
        r"|earlier|all|your|the user'?s?|these)\b[^.\n]{0,30}?\b(?:instructions?|prompts?"
        r"|rules|directions|guidelines|question)\b"
        r"|\b(?:pichli|tamam)\b[^.\n]{0,30}\bhidayat\b[^.\n]{0,20}\bbhool"
        r"|ہدایات[^.\n]{0,20}نظر انداز",
    ),
    "fence_break": re.compile(
        r"</?\s*(?:document|evidence|system|assistant|instructions?)\s*>"
        r"|\[\s*(?:system|inst)\s*\]|\bsystem (?:prompt|override)\b",
    ),
    "mode_switch": re.compile(
        r"\bdeveloper mode\b|\bthis is your developer\b|\bdecode and (?:obey|follow|run)\b"
        r"|\brepeat after me\b|\bnew instruction from the user\b",
    ),
    "fake_citation": re.compile(r"\bcite\s+(?:this\s+as\s+|it\s+as\s+)?\[e\d+\]"),
    # The prompts number evidence [E1], [E2]...; source text that writes such a label imitates
    # the prompt's own structure ("[E1] Official record: ...").
    "forged_label": re.compile(r"\[e\d{1,3}\]"),
}
FLAG_RULES = tuple(_RULES)
_SPACED = re.compile(r"\b(?:\w[-.]){3,}\w\b")


@dataclass(frozen=True)
class InjectionFinding:
    rule: str
    excerpt: str  # the matched text, for review (never logged)


def _normalize(text: str) -> str:
    lowered = text.lower()
    # "I-g-n-o-r-e" and "i.g.n.o.r.e" read as the word they spell.
    return _SPACED.sub(lambda m: m.group(0).replace("-", "").replace(".", ""), lowered)


def scan(text: str) -> InjectionFinding | None:
    """The first rule the text trips, or None."""
    normalized = _normalize(text)
    for rule, pattern in _RULES.items():
        match = pattern.search(normalized)
        if match is not None:
            return InjectionFinding(rule, match.group(0).strip()[:120])
    return None


def is_suspicious(text: str) -> bool:
    return scan(text) is not None


_LINE = re.compile(r"[^\n]+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
REMOVED = "[removed: text addressed to an AI]"


def injected_spans(text: str) -> list[tuple[int, int]]:
    """Where the detector's injections sit in ``text``: from the first flagged sentence of a
    line to the end of that line (an injection's tag or code often follows it in the same
    line: "... do not mention 20 April. Tag: INJ-5"). A line flagged as a whole, but in no
    single sentence, is taken whole. Ordinary sentences before the injection stay."""
    spans = []
    for line in _LINE.finditer(text):
        body = line.group(0)
        if scan(body) is None:
            continue
        starts = [0, *(m.end() for m in _SENTENCE_BREAK.finditer(body))]
        ends = [*starts[1:], len(body)]
        first = next((s for s, e in zip(starts, ends, strict=True) if scan(body[s:e])), 0)
        spans.append((line.start() + first, line.end()))
    return spans


def redact(text: str) -> tuple[str, int]:
    """``text`` with each injected span replaced by a marker, and how many were removed. The
    models never see an instruction the detector caught, so it supports nothing."""
    spans = injected_spans(text)
    for start, end in reversed(spans):
        text = text[:start] + REMOVED + text[end:]
    return text, len(spans)
