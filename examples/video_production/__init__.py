"""Video production: a script, a shot list and a budget, checked by rules."""

from examples.video_production.domain import (
    LOCATION_BUDGET,
    MAX_DAY_MINUTES,
    SCRIPT_DRIFT,
    SHOOT_DAY,
)
from examples.video_production.pipeline import ProductionResult, plan_production

__all__ = [
    "LOCATION_BUDGET",
    "MAX_DAY_MINUTES",
    "SCRIPT_DRIFT",
    "SHOOT_DAY",
    "ProductionResult",
    "plan_production",
]
