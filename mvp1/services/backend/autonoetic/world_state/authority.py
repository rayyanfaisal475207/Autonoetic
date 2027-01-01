"""The authority map (MVP2 2; REQ-4.7-09, REQ-4.3-17): which source speaks with which authority.

Loaded from ``config/authority/map-v1.yaml`` (path overridable with
``AUTONOETIC_AUTHORITY_MAP``). The file is YAML in its JSON-compatible flow style: comment lines
are dropped and the rest is parsed as JSON, so no YAML library is needed at runtime (the same
rule as the identity policy).

:func:`resolve_authority` applies the map's rules in order (the file's header explains them):
a user-only predicate class, the authoritative tag, the calendar organizer's copy, how the
document speaks, then the provider default. It returns the rule that decided, which extraction
records with the evidence.
"""

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic_contracts.enums import SourceAuthority
from autonoetic_contracts.extraction import Predicate
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import DriveFile, SourceItem
from autonoetic.paths import config_path

DEFAULT_PATH = config_path("authority", "map-v1.yaml")
ENV_PATH = "AUTONOETIC_AUTHORITY_MAP"
AUTHORITATIVE = "authoritative"  # the tag value on uploads and Drive files


class AuthorityMapError(ValueError):
    """The authority map is missing a value or has one out of range."""


@dataclass(frozen=True)
class Grant:
    """An authority and the reliability that goes with it."""

    authority: str
    reliability: float


@dataclass(frozen=True)
class PredicateClass:
    name: str
    predicates: frozenset[str]
    issuers: tuple[str, ...]
    user_only: bool
    otherwise: Grant | None


@dataclass(frozen=True)
class AuthorityMap:
    version: str
    ranks: dict[str, int]
    document_kinds: dict[str, Grant]
    sources: dict[str, Grant]
    calendar: dict[str, Grant]
    authoritative_tag: Grant
    classes: tuple[PredicateClass, ...]

    def class_of(self, predicate: Predicate | str) -> PredicateClass | None:
        name = predicate.value if isinstance(predicate, Predicate) else predicate
        return next((c for c in self.classes if name in c.predicates), None)

    def rank(self, authority: str) -> int:
        return self.ranks.get(authority, self.ranks[SourceAuthority.UNKNOWN.value])


@dataclass(frozen=True)
class Decided:
    authority: str
    reliability: float
    rule: str  # user_only | authoritative_tag | calendar_organizer | calendar_attendee | ...


def _grant(raw: Any, where: str) -> Grant:
    if not isinstance(raw, dict):
        raise AuthorityMapError(f"{where}: expected an object")
    authority, reliability = raw.get("authority"), raw.get("reliability")
    if authority not in {a.value for a in SourceAuthority}:
        raise AuthorityMapError(f"{where}: unknown authority {authority!r}")
    if not isinstance(reliability, int | float) or not 0 <= reliability <= 1:
        raise AuthorityMapError(f"{where}: reliability must be in [0, 1]")
    return Grant(str(authority), float(reliability))


def parse_map(text: str) -> AuthorityMap:
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    try:
        raw = json.loads(body)
    except json.JSONDecodeError as exc:
        raise AuthorityMapError(f"not JSON-compatible YAML: {exc}") from exc
    ranks = raw.get("ranks")
    known = {a.value for a in SourceAuthority}
    if not isinstance(ranks, dict) or set(ranks) != known:
        raise AuthorityMapError("ranks must name every source authority exactly once")
    if ranks[SourceAuthority.USER_CORRECTION.value] != min(ranks.values()):
        raise AuthorityMapError("a user correction must outrank every other authority")
    classes = []
    for name, spec in (raw.get("predicate_classes") or {}).items():
        predicates = frozenset(spec.get("predicates", []))
        unknown = predicates - {p.value for p in Predicate}
        if unknown:
            raise AuthorityMapError(f"predicate_classes.{name}: unknown predicates {unknown}")
        user_only = bool(spec.get("user_only", False))
        otherwise = spec.get("otherwise")
        if user_only and otherwise is None:
            raise AuthorityMapError(f"predicate_classes.{name}: user_only needs 'otherwise'")
        classes.append(
            PredicateClass(
                name=name,
                predicates=predicates,
                issuers=tuple(spec.get("issuers", [])),
                user_only=user_only,
                otherwise=_grant(otherwise, f"predicate_classes.{name}.otherwise")
                if otherwise is not None
                else None,
            )
        )
    seen: set[str] = set()
    for c in classes:
        if c.predicates & seen:
            raise AuthorityMapError(f"predicate_classes.{c.name}: a predicate is in two classes")
        seen |= c.predicates
    return AuthorityMap(
        version=str(raw["map_version"]),
        ranks={str(k): int(v) for k, v in ranks.items()},
        document_kinds={
            k: _grant(v, f"document_kinds.{k}") for k, v in raw["document_kinds"].items()
        },
        sources={k: _grant(v, f"sources.{k}") for k, v in raw["sources"].items()},
        calendar={k: _grant(v, f"calendar.{k}") for k, v in raw["calendar"].items()},
        authoritative_tag=_grant(raw["authoritative_tag"], "authoritative_tag"),
        classes=tuple(classes),
    )


@lru_cache(maxsize=4)
def _load(path: str) -> AuthorityMap:
    return parse_map(Path(path).read_text(encoding="utf-8"))


def authority_map() -> AuthorityMap:
    return _load(os.environ.get(ENV_PATH) or str(DEFAULT_PATH))


def resolve_authority(
    amap: AuthorityMap,
    *,
    predicate: Predicate | str | None,
    source_type: str | None = None,
    document_kind: str | None = None,
    authority_tag: str | None = None,
    calendar_role: str | None = None,
    hearsay: bool = False,
    default: Grant | None = None,
) -> Decided:
    """The authority of one statement (see the module docstring for the order).

    ``source_type`` is the provider key in ``sources`` (upload, gmail, eml, google_drive,
    google_calendar); ``calendar_role`` is ``organizer`` or ``attendee`` for a calendar event;
    ``default`` is the source's own default when the provider has no row.
    """
    chosen = _base(amap, source_type, document_kind, authority_tag, calendar_role, hearsay, default)
    cls = amap.class_of(predicate) if predicate is not None else None
    if (
        cls is not None
        and cls.user_only
        and cls.otherwise is not None
        and chosen.authority
        not in (SourceAuthority.USER_CORRECTION.value, SourceAuthority.USER_EXPLICIT.value)
    ):
        return Decided(cls.otherwise.authority, cls.otherwise.reliability, "user_only")
    return chosen


def _base(
    amap: AuthorityMap,
    source_type: str | None,
    document_kind: str | None,
    authority_tag: str | None,
    calendar_role: str | None,
    hearsay: bool,
    default: Grant | None,
) -> Decided:
    if hearsay:
        grant = amap.document_kinds["hearsay"]
        return Decided(grant.authority, grant.reliability, "hearsay")
    if authority_tag == AUTHORITATIVE:
        grant = amap.authoritative_tag
        return Decided(grant.authority, grant.reliability, "authoritative_tag")
    if calendar_role in amap.calendar:
        grant = amap.calendar[calendar_role]
        return Decided(grant.authority, grant.reliability, f"calendar_{calendar_role}")
    if document_kind in amap.document_kinds:
        grant = amap.document_kinds[document_kind]
        return Decided(grant.authority, grant.reliability, f"document_kind:{document_kind}")
    if source_type in amap.sources:
        grant = amap.sources[source_type]
        return Decided(grant.authority, grant.reliability, f"source:{source_type}")
    if default is not None:
        return Decided(default.authority, default.reliability, "source_default")
    grant = amap.sources["upload"]
    return Decided(grant.authority, grant.reliability, "source:upload")


def authority_tag_of(session: Session, item: SourceItem) -> str | None:
    """The user's tag on an item: set on the upload, or on the Drive file at pick time."""
    if item.authority_tag is not None:
        return item.authority_tag
    drive = session.scalar(
        select(DriveFile.authority_tag).where(DriveFile.source_id == item.source_id)
    )
    return drive if drive == AUTHORITATIVE else None
