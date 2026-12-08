"""Quoted replies and signatures in plain-text bodies (REQ-4.5-08).

Conservative on purpose: only well-known markers cut text, because cutting real content loses
evidence while leaving a quote in only duplicates it (and duplicates are grouped by origin).

Cut from the first of:

* a line starting with ``>`` (the quoted block), together with its attribution line just above
  ("On <date>, <name> wrote:", possibly wrapped over two lines);
* ``-----Original Message-----``;
* an Outlook reply header: ``From:`` followed within four lines by ``Sent:`` and ``To:``/
  ``Subject:``, after some body text.

Then the signature: the RFC 3676 delimiter ``-- `` (or ``--``) and what follows, when at most
12 lines follow; and a closing "Sent from my ..." line.

A forwarded message ("---------- Forwarded message ----------") is content, not a quote: it is
kept, and the message is marked as forwarding.
"""

import re

_ATTRIBUTION = re.compile(r"^\s*On\b.{0,300}\bwrote:\s*$", re.IGNORECASE)
_ATTRIBUTION_START = re.compile(r"^\s*On\b", re.IGNORECASE)
_ORIGINAL = re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.IGNORECASE)
_OUTLOOK_FROM = re.compile(r"^\s*From:\s+\S", re.IGNORECASE)
_OUTLOOK_SENT = re.compile(r"^\s*(Sent|Date):\s+\S", re.IGNORECASE)
_OUTLOOK_TO = re.compile(r"^\s*(To|Subject):\s+", re.IGNORECASE)
_FORWARDED = re.compile(r"^\s*-{2,}\s*Forwarded message\s*-{2,}\s*$", re.IGNORECASE)
_SIGNATURE = re.compile(r"^--\s?$")
_SENT_FROM = re.compile(r"^\s*Sent from my \S.*$", re.IGNORECASE)
_SIGNATURE_MAX_LINES = 12


def _quote_start(lines: list[str]) -> int | None:
    for index, line in enumerate(lines):
        if line.lstrip().startswith(">"):
            start = index
            # Step back over blank lines to an attribution line, wrapped over at most two lines.
            above = index - 1
            while above >= 0 and not lines[above].strip():
                above -= 1
            if above >= 0 and _ATTRIBUTION.match(lines[above]):
                start = above
            elif (
                above >= 1
                and _ATTRIBUTION_START.match(lines[above - 1])
                and _ATTRIBUTION.match(f"{lines[above - 1]} {lines[above]}")
            ):
                start = above - 1
            return start
        if _ORIGINAL.match(line):
            return index
        if index > 0 and _OUTLOOK_FROM.match(line):
            window = lines[index + 1 : index + 5]
            if any(_OUTLOOK_SENT.match(w) for w in window) and any(
                _OUTLOOK_TO.match(w) for w in window
            ):
                return index
    return None


def _signature_start(lines: list[str]) -> int | None:
    for index in range(len(lines) - 1, -1, -1):
        if _SIGNATURE.match(lines[index]) and len(lines) - index - 1 <= _SIGNATURE_MAX_LINES:
            return index
    return None


def split_reply(text: str) -> tuple[str, str, bool]:
    """(new text, quoted text, forwards a message) of a plain-text body."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    forwarded = any(_FORWARDED.match(line) for line in lines)
    quoted: list[str] = []
    cut = None if forwarded else _quote_start(lines)
    if cut is not None:
        lines, quoted = lines[:cut], lines[cut:]
    signature = _signature_start(lines)
    if signature is not None:
        lines = lines[:signature]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and _SENT_FROM.match(lines[-1]):
        lines.pop()
    return "\n".join(lines).strip(), "\n".join(quoted).strip(), forwarded
