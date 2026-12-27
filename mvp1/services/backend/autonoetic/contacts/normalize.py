"""A People API person → the three fields Autonoetic keeps (MVP3 M3-03; REQ-4.6-04).

Only **names**, **email addresses** and **organizations** are read from a contact, and of
those only the values: a name's display form (or its given and family names), an address, an
organization's name. Everything else Google holds about a person (phone numbers, postal
addresses, birthdays, notes, photos, relations, URLs, an organization's title or department,
an address's type) is dropped here, before anything is stored, so no later code can use it.

Pure functions only: no database, no network.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from autonoetic.identity.normalize import normalize_email

MAX_VALUES = 20  # names, addresses or organizations kept from one contact
MAX_NAME = 200
MAX_ORGANIZATION = 200
# The keys of the minimized record the connector hands on (and the sink stores).
KEPT_KEYS = ("names", "emails", "organizations")


class ContactFormatError(ValueError):
    """The minimized record is not one this module produced."""


@dataclass(frozen=True)
class ContactFields:
    names: tuple[str, ...]  # display forms, primary first
    emails: tuple[str, ...]  # normalized (lower-cased) addresses, primary first
    organizations: tuple[str, ...]  # organization names, primary first

    @property
    def display_name(self) -> str | None:
        return self.names[0] if self.names else None

    def as_structured(self) -> dict[str, list[str]]:
        return {
            "names": list(self.names),
            "emails": list(self.emails),
            "organizations": list(self.organizations),
        }


def _clean(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:limit] if text else None


def _primary_first(entries: Any) -> list[Mapping[str, Any]]:
    """Google marks one entry of a field ``metadata.primary``; it comes first, the rest keep
    their order."""
    if not isinstance(entries, list):
        return []
    found = [e for e in entries if isinstance(e, Mapping)]
    return sorted(found, key=lambda e: not bool((e.get("metadata") or {}).get("primary")))


def _unique(values: Iterable[str | None]) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for value in values:
        if value and value.casefold() not in seen:
            seen[value.casefold()] = value
    return tuple(seen.values())[:MAX_VALUES]


def _name(entry: Mapping[str, Any]) -> str | None:
    display = _clean(entry.get("displayName"), MAX_NAME)
    if display:
        return display
    parts = [entry.get(k) for k in ("givenName", "middleName", "familyName")]
    return _clean(" ".join(p for p in parts if isinstance(p, str)), MAX_NAME)


def minimize_person(person: Mapping[str, Any]) -> ContactFields:
    """The kept fields of a ``people.connections.list`` person."""
    names = _unique(_name(e) for e in _primary_first(person.get("names")))
    emails = _unique(
        normalize_email(e.get("value") if isinstance(e.get("value"), str) else None)
        for e in _primary_first(person.get("emailAddresses"))
    )
    organizations = _unique(
        _clean(e.get("name"), MAX_ORGANIZATION) for e in _primary_first(person.get("organizations"))
    )
    return ContactFields(names, emails, organizations)


def from_structured(structured: Mapping[str, Any]) -> ContactFields:
    """The record the connector built, checked: exactly the kept keys, lists of strings."""
    if set(structured) != set(KEPT_KEYS):
        raise ContactFormatError(f"unexpected keys {sorted(set(structured) ^ set(KEPT_KEYS))}")
    out: list[tuple[str, ...]] = []
    for key, limit in (("names", MAX_NAME), ("emails", 320), ("organizations", MAX_ORGANIZATION)):
        values = structured[key]
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ContactFormatError(f"{key} is not a list of strings")
        out.append(tuple(v[:limit] for v in values if v)[:MAX_VALUES])
    emails = tuple(e for e in (normalize_email(v) for v in out[1]) if e)
    return ContactFields(out[0], emails, out[2])
