"""The identity score and the per-source merge policy (MVP2 1; REQ-4.8-02, REQ-4.8-03).

Loaded from ``config/identity/policy-v1.yaml`` (path overridable with
``AUTONOETIC_IDENTITY_POLICY``). The file is YAML in its JSON-compatible flow style: comment
lines are dropped and the rest is parsed as JSON, so no YAML library is needed at runtime.

``decide`` turns a pair's features into a band (auto-merge, ask the user, keep separate) with a
reason code. The hard rules of REQ-4.8-03 are checked here before any number: a shared mailbox
never auto-merges, a display name alone never merges for header sources, and a model-extracted
name never auto-merges without an exact address. Identity is never decided by a model.
"""

import json
import math
import os
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.identity.features import Features
from autonoetic.identity.mentions import SourceType
from autonoetic.paths import config_path

DEFAULT_PATH = config_path("identity", "policy-v1.yaml")
ENV_PATH = "AUTONOETIC_IDENTITY_POLICY"


# Sources whose mentions carry an address from provider metadata (REQ-4.8-03's header sources).
HEADER_SOURCES = frozenset({"gmail", "calendar", "eml", "drive"})


class Band(StrEnum):
    AUTO_MERGE = "auto_merge"
    ASK_USER = "ask_user"
    KEEP_SEPARATE = "keep_separate"


class PolicyError(ValueError):
    """The policy file is missing a value or has one out of range."""


@dataclass(frozen=True)
class SourceRule:
    auto_merge: frozenset[str]
    auto_merge_min: float | None
    ask_min: float | None
    ask_max: float | None
    ask_requires_context: bool


@dataclass(frozen=True)
class Decision:
    band: Band
    reason_code: str


@dataclass(frozen=True)
class Policy:
    version: str
    weights: dict[str, float]
    name_jw_threshold: float
    context_window_days: int
    not_sure_suppression_days: int
    sources: dict[str, SourceRule]
    source_policy: dict[str, str]

    def rule_for(self, source_type: SourceType | str) -> tuple[str, SourceRule]:
        name = self.source_policy[str(source_type)]
        return name, self.sources[name]

    def score(self, f: Features) -> float:
        w = self.weights
        total = (
            w["email_exact"] * f.email_exact
            + w["name_jw_high"] * (f.name_jw >= self.name_jw_threshold)
            + w["context_overlap"] * f.context_overlap
            + w["email_domain_match"] * f.email_domain_match
            + w["conflicting_attribute"] * f.conflicting_attribute
            + w["role_account"] * f.role_account
            + w["bias"]
        )
        return 1.0 / (1.0 + math.exp(-total))

    def decide(
        self,
        f: Features,
        score: float,
        *,
        verified_email: bool = False,
        known_namesakes: bool = False,
    ) -> Decision:
        """The band for one (mention, entity) pair under the mention source's row.

        ``known_namesakes``: two people with the mention's full name are already known to be
        different (the user said so, or the evidence kept them apart), so the name alone does
        not point at one of them and the same-full-name question is not asked."""
        name, rule = self.rule_for(f.source_type)
        if f.role_account:
            # Shared and automated mailboxes never auto-merge (REQ-4.8-03). The same mailbox
            # address seen again is handled before scoring, as the same mailbox.
            return Decision(Band.KEEP_SEPARATE, "ROLE_ACCOUNT")
        if f.email_exact and not f.conflicting_attribute:
            if "exact_email" in rule.auto_merge or "authoritative" in rule.auto_merge:
                return Decision(Band.AUTO_MERGE, "EMAIL_EXACT")
            if "verified_email" in rule.auto_merge and verified_email:
                return Decision(Band.AUTO_MERGE, "EMAIL_VERIFIED")
        if (
            "score_and_context" in rule.auto_merge
            and rule.auto_merge_min is not None
            and score > rule.auto_merge_min
            and f.context_overlap
        ):
            return Decision(Band.AUTO_MERGE, "SCORE_AND_CONTEXT")
        # Anything else is at most a question for the user: a display name alone never
        # merges for header sources, and an extracted name never merges on its own.
        if rule.ask_min is None or rule.ask_max is None:
            return Decision(Band.KEEP_SEPARATE, "NO_REVIEW_BAND")
        if f.conflicting_attribute:
            return Decision(Band.KEEP_SEPARATE, "CONFLICTING_ATTRIBUTE")
        name_only = not f.email_exact
        # A header that gives a known person's full name with a new address is a question even
        # without shared context: it is how a second address (a personal one) first appears,
        # and the user, not the name, decides (REQ-4.8-03 lets it reach an ask, never a merge).
        new_address = f.same_name_new_address and f.source_type in HEADER_SOURCES
        # The same full name on both sides, from any source with a review band, is a question
        # without shared context too (M3-26): "Zara Hussain" in a document and in an email
        # header. Never when that name is already known to belong to two different people.
        full_name = name_only and f.same_full_name and not known_namesakes
        if name_only and rule.ask_requires_context and not f.context_overlap and not new_address:
            if full_name:
                return Decision(Band.ASK_USER, "REVIEW_SAME_FULL_NAME")
            return Decision(Band.KEEP_SEPARATE, "NAME_ONLY_NO_CONTEXT")
        if rule.ask_min <= score <= rule.ask_max:
            return Decision(Band.ASK_USER, f"REVIEW_{name.upper()}")
        if score > rule.ask_max:
            return Decision(Band.ASK_USER, "REVIEW_ABOVE_BAND")  # never auto without a rule
        if name_only and f.short_name and f.context_overlap:
            # A first name or initials beside a known full name, seen in the same context: the
            # score has no word for it, but the user can say (M3-22b). Only ever a question.
            return Decision(Band.ASK_USER, "REVIEW_SHORT_NAME")
        if full_name:
            return Decision(Band.ASK_USER, "REVIEW_SAME_FULL_NAME")  # below the score's band
        return Decision(Band.KEEP_SEPARATE, "BELOW_REVIEW_BAND")


def _number(value: Any, where: str, low: float, high: float) -> float:
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise PolicyError(f"{where}: expected a number")
    if not low <= float(value) <= high:
        raise PolicyError(f"{where}: {value} is outside [{low}, {high}]")
    return float(value)


def parse_policy(raw: str) -> Policy:
    """Parse the policy file: drop full-line comments, read the rest as JSON, check it."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    weights_in = data["weights"]
    weights = {
        key: _number(weights_in[key], f"weights.{key}", -10, 10)
        for key in (
            "email_exact",
            "name_jw_high",
            "context_overlap",
            "email_domain_match",
            "conflicting_attribute",
            "role_account",
            "bias",
        )
    }
    if weights["role_account"] >= 0 or weights["conflicting_attribute"] >= 0:
        raise PolicyError("role_account and conflicting_attribute must count against a merge")
    known = {"exact_email", "verified_email", "score_and_context", "authoritative", "none"}
    sources: dict[str, SourceRule] = {}
    for name, rule in data["sources"].items():
        modes = frozenset(rule["auto_merge"])
        if modes - known:
            raise PolicyError(f"sources.{name}.auto_merge: unknown {sorted(modes - known)}")
        bounds = [rule.get(k) for k in ("auto_merge_min", "ask_min", "ask_max")]
        for key, value in zip(("auto_merge_min", "ask_min", "ask_max"), bounds, strict=True):
            if value is not None:
                _number(value, f"sources.{name}.{key}", 0, 1)
        if (bounds[1] is None) != (bounds[2] is None) or (
            bounds[1] is not None and bounds[1] > bounds[2]
        ):
            raise PolicyError(f"sources.{name}: ask_min and ask_max must form a band")
        sources[name] = SourceRule(
            auto_merge=modes,
            auto_merge_min=bounds[0],
            ask_min=bounds[1],
            ask_max=bounds[2],
            ask_requires_context=bool(rule["ask_requires_context"]),
        )
    mapping = {str(k): str(v) for k, v in data["source_policy"].items()}
    missing = {s.value for s in SourceType} - set(mapping)
    if missing or set(mapping.values()) - set(sources):
        raise PolicyError(f"source_policy: unmapped {sorted(missing)} or unknown rows")
    # The hard rules: header sources and extraction never merge on a name.
    for header in ("gmail", "calendar", "eml", "drive", "extraction"):
        if "score_and_context" in sources[mapping[header]].auto_merge:
            raise PolicyError(f"{header}: a name-based auto-merge is not allowed (REQ-4.8-03)")
    return Policy(
        version=str(data["policy_version"]),
        weights=weights,
        name_jw_threshold=_number(data["name_jw_threshold"], "name_jw_threshold", 0, 1),
        context_window_days=int(_number(data["context_window_days"], "window", 1, 3650)),
        not_sure_suppression_days=int(
            _number(data["not_sure_suppression_days"], "not_sure_suppression_days", 1, 3650)
        ),
        sources=sources,
        source_policy=mapping,
    )


@lru_cache(maxsize=4)
def _load(path: str) -> Policy:
    return parse_policy(Path(path).read_text(encoding="utf-8"))


def load_policy() -> Policy:
    return _load(os.environ.get(ENV_PATH) or str(DEFAULT_PATH))
