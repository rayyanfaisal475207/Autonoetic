"""Semantic versioning for ``ext-contract``.

The extension contract uses three-part semver, unlike the two-part ``MAJOR.MINOR`` event
schemas in ``autonoetic_contracts.compat``. The backend serves the current minor version and
the previous one, so an extension one release behind keeps working.
"""

import re
from typing import NamedTuple

_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class ContractVersion(NamedTuple):
    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, value: str) -> "ContractVersion":
        match = _SEMVER.match(value)
        if match is None:
            raise ValueError(f"contract version must look like MAJOR.MINOR.PATCH, got {value!r}")
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def supported_range(current: str) -> tuple[ContractVersion, ContractVersion]:
    """Return ``(min, max)`` versions the backend serves when ``current`` is its newest."""
    newest = ContractVersion.parse(current)
    oldest_minor = max(newest.minor - 1, 0)
    return ContractVersion(newest.major, oldest_minor, 0), newest


def is_supported(client: str, current: str) -> bool:
    """True if a client speaking ``client`` can talk to a backend whose newest is ``current``.

    Patch versions never change compatibility; only the major and minor numbers are compared.
    """
    version = ContractVersion.parse(client)
    low, high = supported_range(current)
    return version.major == high.major and low.minor <= version.minor <= high.minor
