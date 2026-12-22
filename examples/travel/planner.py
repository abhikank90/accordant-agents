"""Plans a trip: parse the request, coordinate flights and hotel, then summarise."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from accordant_agents import Coordinator, EventBus, ModelRegistry
from examples.travel.agents import FlightAgent, HotelAgent
from examples.travel.budget import BUDGET_BREACH, BudgetBreakdown, budget_breakdown, budget_rule
from examples.travel.intent import IntentAgent, IntentError, TripIntent
from examples.travel.inventory import FlightOption, HotelOption
from examples.travel.narrator import NarratorAgent


@dataclass(frozen=True)
class TripPlan:
    intent: TripIntent
    state: dict[str, Any]
    breakdown: BudgetBreakdown
    rounds: int
    converged: bool
    summary: str


def build_planner(*, bus: EventBus | None = None) -> Coordinator:
    """Coordinator over the flight and hotel agents with the budget rule."""
    return Coordinator(
        [FlightAgent(), HotelAgent()],
        {BUDGET_BREACH: [budget_rule]},
        bus=bus,
    )


async def plan_trip(
    query: str,
    *,
    registry: ModelRegistry,
    flights: Sequence[FlightOption],
    hotels: Sequence[HotelOption],
    bus: EventBus | None = None,
) -> TripPlan:
    """Plan one trip. The registry must hold the ``intent`` and ``narrator`` models."""
    intent = await IntentAgent(registry).parse(query)
    if intent.budget_usd is None:
        raise IntentError("the request must state a budget")
    state: dict[str, Any] = {
        "intent": intent.model_dump(),
        "budget_usd": intent.budget_usd,
        "flights": [option.model_dump() for option in flights],
        "hotels": [option.model_dump() for option in hotels],
    }
    result = await build_planner(bus=bus).run(state)
    breakdown = budget_breakdown(result.final_state)
    summary = await NarratorAgent(registry).narrate(result.final_state, breakdown)
    return TripPlan(
        intent=intent,
        state=result.final_state,
        breakdown=breakdown,
        rounds=result.rounds,
        converged=result.lifecycle.converged,
        summary=summary,
    )
