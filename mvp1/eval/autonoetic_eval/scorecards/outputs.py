"""Structured output types the scorecard suites ask for.

These are small, fixed shapes for comparing models. The MVP1 4 extraction schemas will be
added here when they exist, so extraction is scored on the exact shape the product uses.
"""

from pydantic import BaseModel, ConfigDict, Field


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeadlineOutput(_Output):
    subject: str = Field(description="What is due or happening")
    date: str = Field(description="ISO date, YYYY-MM-DD")
    time: str | None = Field(default=None, description="24-hour HH:MM, or null if none is given")


class CommitmentOutput(_Output):
    owner: str = Field(description="Who promised to do it, as written in the text")
    action: str = Field(description="What they promised, briefly")
    due: str | None = Field(default=None, description="ISO date if a due date is given")


class LocationOutput(_Output):
    event: str
    location: str


class AnswerOrAbstain(_Output):
    answerable: bool = Field(description="False if the text does not contain the answer")
    answer: str | None = None


OUTPUT_TYPES: dict[str, type[BaseModel]] = {
    "deadline": DeadlineOutput,
    "commitment": CommitmentOutput,
    "location": LocationOutput,
    "answer_or_abstain": AnswerOrAbstain,
}
