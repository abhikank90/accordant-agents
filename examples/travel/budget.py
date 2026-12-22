"""Budget rule ported from Voyager-TPF's budget guardrail.

Reference: ``src/agents/budget_guardrail.py`` on Voyager-TPF's ``submission-prep``
branch. The fixed shares for activities, food and miscellany, and the total
``flights + hotel + activities + food + misc`` compared with the budget, are the
same. Voyager's retry loop is not reproduced here; the rule only reports the breach.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from accordant_agents import Conflict

ACTIVITY_RATIO = 0.10
FOOD_RATIO = 0.15
MISC_RATIO = 0.05
BUDGET_BREACH = "budget_breach"


@dataclass(frozen=True)
class BudgetBreakdown:
    flights_usd: float
    hotel_usd: float
    activities_usd: float
    food_usd: float
    misc_usd: float
    total_usd: float
    budget_usd: float
    within_budget: bool
    overage_usd: float


def budget_breakdown(state: Mapping[str, Any]) -> BudgetBreakdown:
    """Costs for the current state. ``budget_usd`` must be present."""
    budget = float(state["budget_usd"])
    flights = float(state.get("flight_cost_usd", 0.0))
    hotel = float(state.get("hotel_cost_usd", 0.0))
    activities = budget * ACTIVITY_RATIO
    food = budget * FOOD_RATIO
    misc = budget * MISC_RATIO
    total = flights + hotel + activities + food + misc
    return BudgetBreakdown(
        flights_usd=flights,
        hotel_usd=hotel,
        activities_usd=activities,
        food_usd=food,
        misc_usd=misc,
        total_usd=round(total, 2),
        budget_usd=budget,
        within_budget=total <= budget,
        overage_usd=round(max(0.0, total - budget), 2),
    )


def budget_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """One ``budget_breach`` conflict while the total exceeds the budget."""
    breakdown = budget_breakdown(state)
    if breakdown.within_budget:
        return []
    return [
        Conflict(
            type=BUDGET_BREACH,
            agents=("flights", "hotels"),
            evidence={"limit_usd": breakdown.budget_usd, "total_usd": breakdown.total_usd},
        )
    ]
