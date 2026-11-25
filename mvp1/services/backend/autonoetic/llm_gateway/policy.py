"""Which data may reach which provider, the hosted opt-in, and the spend cap.

Rules (D-04 and the synthetic-first rule):

* **Real user data never leaves our machines**: it may go to the stub or a local model only.
  No setting changes this.
* **Hosted models are off by default.** They run only when ``hosted_enabled`` is set, and then
  only on synthetic data.
* **Hosted spending is capped** per gateway: a call whose worst-case cost could pass the cap
  is not sent. A hosted model with no known price is refused.

Every refusal is audited by the gateway.
"""

import threading
from dataclasses import dataclass

from autonoetic_contracts.enums import DataClass

from autonoetic.llm_gateway.errors import BudgetExceededError, PolicyBlockedError
from autonoetic.llm_gateway.pricing import HOSTED_PRICES, Price
from autonoetic.llm_gateway.types import CallContext, ProviderKind

REAL_DATA_KINDS = frozenset({ProviderKind.STUB, ProviderKind.LOCAL})


@dataclass(frozen=True, slots=True)
class ProviderPolicy:
    hosted_enabled: bool = False

    def check(self, ctx: CallContext, kind: ProviderKind) -> None:
        if ctx.data_class is DataClass.REAL and kind not in REAL_DATA_KINDS:
            raise PolicyBlockedError(
                "real_data_to_unapproved_provider",
                f"real user data may not be sent to a {kind.value} provider",
            )
        if kind is ProviderKind.HOSTED and not self.hosted_enabled:
            raise PolicyBlockedError(
                "hosted_disabled",
                "hosted models are off; set AUTONOETIC_LLM_HOSTED_ENABLED=true to use them",
            )


class SpendCap:
    """Hosted spending for one gateway (one process or one evaluation run), in US dollars."""

    def __init__(self, limit_usd: float, prices: dict[str, Price] | None = None) -> None:
        if limit_usd < 0:
            raise ValueError("the spend cap cannot be negative")
        self.limit_usd = limit_usd
        self._prices = prices if prices is not None else HOSTED_PRICES
        self._spent = 0.0
        self._lock = threading.Lock()

    @property
    def spent_usd(self) -> float:
        return self._spent

    def price(self, model: str) -> Price:
        price = self._prices.get(model)
        if price is None:
            raise BudgetExceededError(
                f"no price is recorded for hosted model {model!r}, so the cap cannot apply"
            )
        return price

    def check(self, model: str, input_tokens: int, max_output_tokens: int) -> None:
        worst_case = self.price(model).cost(input_tokens, max_output_tokens)
        with self._lock:
            if self._spent + worst_case > self.limit_usd:
                raise BudgetExceededError(
                    f"this call could cost up to ${worst_case:.4f}; ${self._spent:.4f} of the "
                    f"${self.limit_usd:.2f} cap is already spent"
                )

    def charge(self, model: str, input_tokens: int, output_tokens: int) -> float:
        cost = self.price(model).cost(input_tokens, output_tokens)
        with self._lock:
            self._spent += cost
        return cost
