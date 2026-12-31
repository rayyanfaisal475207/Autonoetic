"""The product system the MVP 3 run scores: every product stage that is on ``main``.

Each stage's module replaces one part of condition D's reference records on gold upstream:
the Timing Engine (``product_timing``), the notification service's delivery policy
(``product_notifications``), the planning engine (``product_planning``), the drift
check-ins and goal competitions (``product_drift``) and the suggestion generator and ranker
(``product_suggestions``). This class combines them, so one
replay measures them all; a stage that is not built stays the reference's and its measure
``not_available`` (``mvp3.stages``).
"""

from __future__ import annotations

from autonoetic_eval.mvp3.product_drift import ProductDriftSystem
from autonoetic_eval.mvp3.product_notifications import ProductNotificationSystem
from autonoetic_eval.mvp3.product_suggestions import ProductSuggestionSystem
from autonoetic_eval.mvp3.world import Mvp3World


class ProductSystem(ProductNotificationSystem, ProductSuggestionSystem, ProductDriftSystem):
    """Suggestions (M3-11), planning (M3-06), drift (M3-09), timing (M3-12) and the
    notification service's delivery policy (M3-13) from the product."""

    def __init__(self, world: Mvp3World) -> None:
        super().__init__(world)
        self.name = (
            f"product:{self.generator.name}+timing-v1+{self.notifications.name}"
            f"+{self.planning.name}+{self.drift.name}"
        )
