"""Request field types shared by several routes."""

from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, Field


def iana_timezone(value: str) -> str:
    """An IANA time zone name the server knows (``Asia/Karachi``, ``UTC``)."""
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("unknown IANA timezone") from exc
    return value


# Registration, Google sign-up and the profile all check the zone the same way (REQ-4.1-01).
IanaTimezone = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(iana_timezone)]
