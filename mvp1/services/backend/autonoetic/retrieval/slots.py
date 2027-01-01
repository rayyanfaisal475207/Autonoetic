"""Required slots of a question and the slots an evidence item fills (R5; REQ-4.9-06, -07).

A question asks for one or more kinds of information. Which kinds follows from how it is asked,
never from what it is about, so the same rules hold for every world and document:

* ``time``: when, what time or date, the deadline, how long ("kab", "kis din");
* ``place``: where, which room, hall or venue ("kahan");
* ``person``: who, whom, whose, with whom ("kaun");
* ``amount``: how much, how many, the cost, fee, price or budget ("kitna");
* ``status``: whether something is done, still on, open, confirmed or cancelled, or its status;
* ``contact``: an email address, phone number or contact detail.

A question that asks none of these ("what is the policy on late work?") has no required slot:
the package's other rules decide alone.

An item fills a slot when it states that kind of information: a date or clock time, a room or
venue, a person's name or address, an amount, a status, an email address or phone number. A
structured item fills the slots its fields hold (a calendar event's time and place, a
commitment's owner, due date and status). Only items relevant to the question count (the
package decides which), so a date in an unrelated item never fills ``time``.
"""

import re
from collections.abc import Iterable

SLOTS = ("time", "place", "person", "amount", "status", "contact")

# Plain words for each slot, as an abstention names what is missing.
SLOT_WORDS = {
    "time": "the date or time",
    "place": "the place",
    "person": "who it is",
    "amount": "the amount",
    "status": "its current status",
    "contact": "the contact details",
}

# Words a re-query adds to find what a missing slot holds (REQ-4.9-06).
SLOT_HINTS = {
    "time": ("date", "time", "deadline", "due", "schedule"),
    "place": ("room", "hall", "venue", "location", "building"),
    "person": ("owner", "contact", "responsible", "supervisor", "lead"),
    "amount": ("cost", "fee", "total", "amount", "price"),
    "status": ("status", "done", "cancelled", "confirmed", "pending"),
    "contact": ("email", "phone", "contact"),
}

_ASKS = {
    "time": re.compile(
        r"\b(when|what time|what date|which date|what day|which day|how long|how soon|by when|"
        r"until when|deadline|due date|due|start date|end date|kab|kis din|kis tareekh|"
        r"kitne baje|kis waqt)\b",
        re.I,
    ),
    "place": re.compile(
        r"\b(where|which (room|hall|building|venue|lab|office|campus|floor)|what (room|hall|"
        r"building|venue|location)|location|venue|kahan|kidhar)\b",
        re.I,
    ),
    "person": re.compile(
        r"\b(who|whom|whose|which person|with whom|kaun|kis ne|kisne|kis ko)\b", re.I
    ),
    "amount": re.compile(
        r"\b(how much|how many|what (is|was) the (cost|price|fee|budget|amount|total|limit)|"
        r"cost|price|fees?|budget|amount|kitna|kitni|kitne)\b",
        re.I,
    ),
    "status": re.compile(
        r"\b(status|still (on|open|happening|pending|valid)|is it (done|finished|complete|"
        r"confirmed|cancelled|canceled|open|closed|approved)|has (it|he|she|they) been|"
        r"have (i|we|you) (sent|submitted|finished|done|paid)|did (i|we|you) (send|submit|"
        r"finish|pay)|(done|finished|completed|cancelled|canceled|approved|confirmed) yet)\b",
        re.I,
    ),
    # An address or number is asked for, not the email a question is about ("the deadline in
    # Sara's email" asks for a date).
    "contact": re.compile(
        r"\b(e-?mail address(es)?|(what|which) is (\w+'s |the |his |her |their |my )?e-?mail|"
        r"e-?mail (of|for)|phone( number)?|mobile( number)?|contact( details| number| info)?)\b",
        re.I,
    ),
}


def required_slots(question: str) -> tuple[str, ...]:
    """The slots a question asks for, in ``SLOTS`` order."""
    return tuple(slot for slot in SLOTS if _ASKS[slot].search(question))


_MONTHS = (
    r"jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(t(ember)?)?|"
    r"oct(ober)?|nov(ember)?|dec(ember)?"
)
_DAYS = r"mon(day)?|tue(s(day)?)?|wed(nesday)?|thu(rs(day)?)?|fri(day)?|sat(urday)?|sun(day)?"
_STATES = {
    "time": re.compile(
        rf"\b\d{{1,2}}[:.]\d{{2}}\b|\b\d{{1,2}}\s*(am|pm)\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b|"
        rf"\b\d{{1,2}}[/-]\d{{1,2}}([/-]\d{{2,4}})?\b|\b\d{{1,2}}(st|nd|rd|th)?\s+({_MONTHS})\b|"
        rf"\b({_MONTHS})\s+\d{{1,2}}\b|\b({_DAYS})\b|\b(today|tomorrow|tonight|yesterday|"
        rf"noon|midnight)\b|\b\d+\s*(minutes?|mins?|hours?|hrs?|days?|weeks?|months?)\b",
        re.I,
    ),
    "place": re.compile(
        r"\b(room|hall|building|block|lab|laboratory|auditorium|venue|campus|floor|office|"
        r"library|street|road|avenue|centre|center|online|zoom|teams|meet)\b",
        re.I,
    ),
    "person": re.compile(
        r"\b(dr|mr|mrs|ms|prof|professor|sir|madam)\.?\s+[A-Z]|"
        r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b|[\w.+-]+@[\w-]+\.[\w.]+|\b(you|owner|supervisor|manager|"
        r"lead|organi[sz]er|assigned to)\b",
    ),
    "amount": re.compile(
        r"\b(pkr|rs|usd|eur|gbp|inr|aed|sar)\.?\s*\d|[$£€]\s*\d|\b\d[\d,.]*\s*(%|percent|"
        r"rupees|dollars|pounds|euros|hours|hrs|days|credits|marks|points|pages|words|people|"
        r"students|seats|items|units|times)\b|\b\d[\d,]*(\.\d+)?\b",
        re.I,
    ),
    "status": re.compile(
        r"\b(status|done|completed|complete|finished|pending|open|closed|cancelled|canceled|"
        r"postponed|moved|rescheduled|confirmed|approved|rejected|submitted|sent|paid|"
        r"in progress|on track|at risk|delayed|green|amber|red|active|paused|abandoned)\b",
        re.I,
    ),
    "contact": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s()-]{7,}\d"),
}
_PLACE_PREDICATE = re.compile(r"location|room|venue|place|address|hall|building", re.I)
_TIME_PREDICATE = re.compile(r"time|date|deadline|due|start|end|duration|schedule", re.I)
_PERSON_PREDICATE = re.compile(r"owner|person|contact|supervisor|lead|manager|with|by|who", re.I)
_STATUS_PREDICATE = re.compile(r"status|state|progress", re.I)


def filled_by(kind: str, text: str, meta: dict[str, object]) -> set[str]:
    """The slots an evidence item of ``kind`` fills, from what it states."""
    found = {slot for slot, pattern in _STATES.items() if pattern.search(text)}
    if kind == "calendar_event":
        found.add("time")
        if meta.get("location"):
            found.add("place")
        found.add("status")
    elif kind == "commitment":
        found |= {"person", "status"}
        if meta.get("due"):
            found.add("time")
    elif kind == "goal":
        found.add("status")
        if meta.get("target_date"):
            found.add("time")
    elif kind == "fact_version":
        predicate = str(meta.get("predicate") or "")
        for slot, pattern in (
            ("place", _PLACE_PREDICATE),
            ("time", _TIME_PREDICATE),
            ("person", _PERSON_PREDICATE),
            ("status", _STATUS_PREDICATE),
        ):
            if pattern.search(predicate):
                found.add(slot)
    return found


def missing(required: Iterable[str], filled: Iterable[str]) -> list[str]:
    have = set(filled)
    return [slot for slot in required if slot not in have]


def describe_missing(slots: Iterable[str]) -> str:
    """Plain words for the missing slots: "the date or time and the place"."""
    words = [SLOT_WORDS[s] for s in slots if s in SLOT_WORDS]
    if not words:
        return ""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
