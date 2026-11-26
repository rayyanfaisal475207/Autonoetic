"""Scoring context, configuration, privacy-rule sync and commands
(``GET /scoring-context``, ``GET /config``, ``PUT /privacy-rules``, ``GET /commands``)."""

import math
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from autonoetic_contracts.enums import PrivacyLevel
from autonoetic_contracts.ext.common import (
    MAX_BATCH_EVENTS,
    MAX_READABLE_TEXT_BYTES,
    Label,
    NormalizedUrl,
    ShortText,
    VersionTag,
)

_FROZEN = ConfigDict(extra="forbid", frozen=True)

Keyword = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class ScoringTopic(BaseModel):
    """A goal, project or interest reduced to a label and keywords: the minimum the extension
    needs for relevance (extension spec §20, "minimum authorized representations")."""

    model_config = _FROZEN

    topic_id: UUID
    label: Label
    keywords: Annotated[list[Keyword], Field(max_length=50)]


class ScoringContext(BaseModel):
    model_config = _FROZEN

    context_version: VersionTag
    generated_at: AwareDatetime
    goals: Annotated[list[ScoringTopic], Field(max_length=100)] = Field(default_factory=list)
    projects: Annotated[list[ScoringTopic], Field(max_length=100)] = Field(default_factory=list)
    interests: Annotated[list[ScoringTopic], Field(max_length=100)] = Field(default_factory=list)


class ScoreWeights(BaseModel):
    """Weights of the importance formula. The initial values are the extension spec's."""

    model_config = _FROZEN

    G: Annotated[float, Field(ge=0, le=1)] = 0.30
    P: Annotated[float, Field(ge=0, le=1)] = 0.20
    I: Annotated[float, Field(ge=0, le=1)] = 0.15  # noqa: E741 - spec component name
    V: Annotated[float, Field(ge=0, le=1)] = 0.10
    E: Annotated[float, Field(ge=0, le=1)] = 0.10
    F: Annotated[float, Field(ge=0, le=1)] = 0.15

    @model_validator(mode="after")
    def _sum_to_one(self) -> "ScoreWeights":
        total = self.G + self.P + self.I + self.V + self.E + self.F
        if not math.isclose(total, 1.0, abs_tol=1e-9):
            raise ValueError(f"weights must sum to 1.0, got {total}")
        return self


class ScoreBands(BaseModel):
    """Upper bounds of the low, medium and important bands; very important is the rest.
    Pages above ``medium_max`` are eligible for content processing."""

    model_config = _FROZEN

    low_max: Annotated[int, Field(ge=0, le=100)] = 30
    medium_max: Annotated[int, Field(ge=0, le=100)] = 60
    important_max: Annotated[int, Field(ge=0, le=100)] = 80

    @model_validator(mode="after")
    def _ascending(self) -> "ScoreBands":
        if not self.low_max < self.medium_max < self.important_max < 100:
            raise ValueError("bands must satisfy low_max < medium_max < important_max < 100")
        return self


class ExtLimits(BaseModel):
    model_config = _FROZEN

    max_batch_events: Annotated[int, Field(ge=1, le=MAX_BATCH_EVENTS)] = MAX_BATCH_EVENTS
    max_readable_text_bytes: Annotated[int, Field(ge=1, le=MAX_READABLE_TEXT_BYTES)] = (
        MAX_READABLE_TEXT_BYTES
    )


class ExtConfig(BaseModel):
    """``GET /ext/v1/config``. Central, versioned values so they can be tuned and frozen."""

    model_config = _FROZEN

    config_version: VersionTag
    weights_version: VersionTag
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    bands: ScoreBands = Field(default_factory=ScoreBands)
    limits: ExtLimits = Field(default_factory=ExtLimits)


class PrivacyRuleScope(StrEnum):
    SITE = "site"
    PAGE = "page"


class PrivacyRuleOrigin(StrEnum):
    """Why a rule exists (canonical ``privacy_rules.origin``)."""

    USER = "user"
    SENSITIVE_DEFAULT = "sensitive_default"


class PrivacyRuleAuthor(StrEnum):
    """Where a rule was written."""

    EXTENSION = "extension"
    WEB_APP = "web_app"


class PrivacyRule(BaseModel):
    """A user privacy rule. Rules may be ``private``: they are settings, not activity."""

    model_config = _FROZEN

    rule_id: UUID
    scope: PrivacyRuleScope
    pattern_normalized: NormalizedUrl
    level: PrivacyLevel
    origin: PrivacyRuleOrigin
    author: PrivacyRuleAuthor
    updated_at: AwareDatetime


class PrivacyRuleSet(BaseModel):
    """``PUT /ext/v1/privacy-rules`` body and the payload of an ``update_rules`` command.

    The extension stays the enforcement point: a rule set received from the backend may only
    add restriction automatically; anything looser waits for the user's confirmation.
    """

    model_config = _FROZEN

    rule_version: Annotated[int, Field(ge=0)]
    rules: Annotated[list[PrivacyRule], Field(max_length=5000)]

    @model_validator(mode="after")
    def _unique(self) -> "PrivacyRuleSet":
        keys = [(rule.scope, rule.pattern_normalized) for rule in self.rules]
        if len(keys) != len(set(keys)):
            raise ValueError("at most one rule per (scope, pattern_normalized)")
        if len({rule.rule_id for rule in self.rules}) != len(self.rules):
            raise ValueError("rule_id values must be unique")
        return self


class DisconnectChoice(StrEnum):
    """The three approved disconnect choices (extension spec §17). ``stop_collection`` is the
    least destructive default."""

    STOP_COLLECTION = "stop_collection"
    STOP_AND_EXCLUDE = "stop_and_exclude"
    STOP_AND_DELETE = "stop_and_delete"


class CommandType(StrEnum):
    PAUSE_COLLECTION = "pause_collection"
    PURGE_QUEUE = "purge_queue"
    UPDATE_RULES = "update_rules"
    REVOKE = "revoke"
    DISCONNECT = "disconnect"


class Command(BaseModel):
    """A command from the web app or backend, pulled with ``GET /ext/v1/commands``.
    Commands are idempotent and acknowledged once."""

    model_config = _FROZEN

    command_id: UUID
    type: CommandType
    issued_at: AwareDatetime
    rules: PrivacyRuleSet | None = None
    choice: DisconnectChoice | None = None

    @model_validator(mode="after")
    def _payload(self) -> "Command":
        if (self.type is CommandType.UPDATE_RULES) != (self.rules is not None):
            raise ValueError("rules are required for update_rules and allowed only there")
        if (self.type is CommandType.DISCONNECT) != (self.choice is not None):
            raise ValueError("choice is required for disconnect and allowed only there")
        return self


class CommandList(BaseModel):
    model_config = _FROZEN

    commands: Annotated[list[Command], Field(max_length=100)]


class CommandAck(BaseModel):
    """``POST /ext/v1/commands/{id}/ack``."""

    model_config = _FROZEN

    command_id: UUID
    status: Literal["applied", "rejected"]
    detail: ShortText | None = None
