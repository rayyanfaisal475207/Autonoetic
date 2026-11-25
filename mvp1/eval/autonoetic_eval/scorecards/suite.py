"""Scorecard suites: fixed tasks, run unchanged against every candidate model.

A suite is a YAML file (see ``eval/scorecards/suites/``). Tasks are synthetic only. Each task
names the gateway route it runs on, the prompt ID and version it uses, its messages, and the
expected result with the scorer that compares them.
"""

import hashlib
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from autonoetic_eval.scorecards.outputs import OUTPUT_TYPES

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)]


class SuiteMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: Slug
    kind: Literal["generate", "structured"]
    route: str
    prompt_id: Slug
    prompt_version: str
    messages: list[SuiteMessage] = Field(min_length=1)
    scorer: Literal["exact", "contains", "fields"]
    expected: Any
    output_type: str | None = None  # required for structured tasks, a key of OUTPUT_TYPES
    max_tokens: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _consistent(self) -> "Task":
        if self.kind == "structured":
            if self.output_type not in OUTPUT_TYPES:
                raise ValueError(
                    f"{self.task_id}: output_type must be one of {sorted(OUTPUT_TYPES)}"
                )
            if self.scorer != "fields" or not isinstance(self.expected, dict):
                raise ValueError(f"{self.task_id}: structured tasks use the fields scorer")
        else:
            if self.output_type is not None or self.scorer == "fields":
                raise ValueError(f"{self.task_id}: generate tasks use exact or contains")
            if self.scorer == "contains" and not isinstance(self.expected, list):
                raise ValueError(f"{self.task_id}: contains expects a list of strings")
            if self.scorer == "exact" and not isinstance(self.expected, str):
                raise ValueError(f"{self.task_id}: exact expects a string")
        return self


class Suite(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    suite_id: Slug
    version: str
    description: str
    data_class: Literal["synthetic"] = "synthetic"  # scorecards never use real data
    tasks: list[Task] = Field(min_length=1)
    sha256: str = ""  # of the file, set by load_suite

    @model_validator(mode="after")
    def _unique(self) -> "Suite":
        ids = [t.task_id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("task IDs must be unique")
        return self


def load_suite(path: Path) -> Suite:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    raw = yaml.safe_load(data.decode("utf-8"))
    raw["sha256"] = hashlib.sha256(data).hexdigest()
    return Suite.model_validate(raw)
