"""Turn a date or time copied from a document into a value, anchored to the document's time.

The deterministic parser (``dateparser``) reads the text first. The model's own reading
(``date_iso``) is used only when the parser cannot read the text (Roman Urdu, for example), and
then lowers the confidence. When both read it and disagree, the parser wins and the
disagreement is recorded.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import dateparser
from autonoetic_contracts.extraction import TemporalPrecision, TemporalValue

_TIME = re.compile(r"\b\d{1,2}[:.]\d{2}\b|\b\d{1,2}\s*(?:am|pm)\b|\bnoon\b|\bmidnight\b", re.I)
_RANGE = re.compile(r"\d{1,2}[:.]\d{2}\s*[-–]\s*\d{1,2}[:.]\d{2}")  # a slot, not an instant
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?$")

MODEL_ONLY_FACTOR = 0.8  # confidence factor when only the model could read the date
DISAGREE_FACTOR = 0.9  # parser and model disagreed (the parser's value is used)


@dataclass(frozen=True)
class ResolvedDate:
    temporal: TemporalValue
    method: str  # "parser" | "model"
    agreement: bool | None  # parser and model agree (None when only one read it)

    @property
    def factor(self) -> float:
        if self.method == "model":
            return MODEL_ONLY_FACTOR
        return DISAGREE_FACTOR if self.agreement is False else 1.0


def _parse_text(text: str, anchor: datetime, zone: ZoneInfo) -> datetime | None:
    if _RANGE.search(text):
        return None  # "Monday 09:00-10:30" is a recurring slot, kept as text
    settings = {
        "RELATIVE_BASE": anchor.astimezone(zone).replace(tzinfo=None),
        "TIMEZONE": zone.key,
        "RETURN_AS_TIMEZONE_AWARE": True,
        "PREFER_DATES_FROM": "future",
        "DATE_ORDER": "DMY",
    }
    try:
        parsed = dateparser.parse(text, languages=["en"], settings=settings)
    except (ValueError, OverflowError):
        return None
    return parsed.astimezone(zone) if parsed else None


def _parse_iso(value: str, zone: ZoneInfo) -> datetime | date | None:
    text = value.strip()
    if not _ISO.match(text):
        return None
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)


def _temporal(
    original: str, value: datetime | date, has_time: bool, anchor: datetime
) -> TemporalValue:
    if has_time:
        moment = value if isinstance(value, datetime) else datetime.combine(value, time(0))
        return TemporalValue(
            original_text=original,
            precision=TemporalPrecision.DATETIME,
            value=moment,
            anchor=anchor,
        )
    day = value.date() if isinstance(value, datetime) else value
    return TemporalValue(
        original_text=original, precision=TemporalPrecision.DATE, value=day, anchor=anchor
    )


def resolve(
    text: str | None, model_iso: str | None, *, anchor: datetime, timezone: str
) -> ResolvedDate | None:
    """``None`` when neither the parser nor the model gives a usable date."""
    if not text:
        return None
    zone = ZoneInfo(timezone)
    has_time = bool(_TIME.search(text))
    parsed = _parse_text(text, anchor, zone)
    model = _parse_iso(model_iso, zone) if model_iso else None
    if parsed is not None:
        agreement = None
        if model is not None:
            if has_time and isinstance(model, datetime):
                agreement = model.astimezone(zone).replace(second=0) == parsed.replace(second=0)
            else:
                model_day = model.date() if isinstance(model, datetime) else model
                agreement = model_day == parsed.date()
        return ResolvedDate(_temporal(text, parsed, has_time, anchor), "parser", agreement)
    if model is not None and not _RANGE.search(text):
        model_has_time = isinstance(model, datetime)
        return ResolvedDate(_temporal(text, model, model_has_time, anchor), "model", None)
    return None
