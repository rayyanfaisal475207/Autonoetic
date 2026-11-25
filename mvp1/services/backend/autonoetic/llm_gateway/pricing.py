"""Hosted model prices, for cost accounting (E28) and the spend cap.

Prices are US dollars per million tokens, standard (non-batch, uncached) rates, recorded on
2026-11-25. A hosted model with no price here is refused: without a price the spend cap
cannot be enforced. Stub and local models cost nothing per token.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Price:
    input_per_mtok: float
    output_per_mtok: float
    # Some models charge more once a prompt passes a size threshold.
    long_prompt_threshold: int | None = None
    long_input_per_mtok: float | None = None
    long_output_per_mtok: float | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        long = self.long_prompt_threshold is not None and input_tokens > self.long_prompt_threshold
        rate_in = self.long_input_per_mtok if long and self.long_input_per_mtok else None
        rate_out = self.long_output_per_mtok if long and self.long_output_per_mtok else None
        return (
            input_tokens * (rate_in or self.input_per_mtok)
            + output_tokens * (rate_out or self.output_per_mtok)
        ) / 1_000_000


HOSTED_PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.0, 20.0),
    "claude-sonnet-5-5": Price(2.0, 10.0),
    "claude-haiku-5-5": Price(
        0.10,
        0.50,
        long_prompt_threshold=100_000,
        long_input_per_mtok=0.50,
        long_output_per_mtok=2.50,
    ),
}


def estimate_prompt_tokens(characters: int) -> int:
    """A deliberately high estimate (three characters per token) for the spend-cap check."""
    return (characters + 2) // 3
