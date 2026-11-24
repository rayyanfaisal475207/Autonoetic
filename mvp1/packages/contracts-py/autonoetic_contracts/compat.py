"""Schema versioning and the N / N-1 compatibility rule.

* Event and contract schemas use ``MAJOR.MINOR`` versions.
* A minor change is additive (new optional fields, new enum values a consumer may ignore).
* A major change is breaking. Consumers accept the current major ``N`` and the previous major
  ``N-1``, so producers and consumers can be upgraded one at a time.
"""

import re
from typing import NamedTuple

_VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class SchemaVersion(NamedTuple):
    major: int
    minor: int

    @classmethod
    def parse(cls, value: str) -> "SchemaVersion":
        match = _VERSION.match(value)
        if match is None:
            raise ValueError(f"schema version must look like MAJOR.MINOR, got {value!r}")
        return cls(int(match.group(1)), int(match.group(2)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"


def consumer_accepts(consumer_major: int, schema_version: str) -> bool:
    """True if a consumer built for ``consumer_major`` must accept ``schema_version``."""
    major = SchemaVersion.parse(schema_version).major
    return major in (consumer_major, consumer_major - 1)
