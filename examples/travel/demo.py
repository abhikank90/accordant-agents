"""Demo run of the travel example, used by the module entry point and the CLI."""

from __future__ import annotations

import json
from pathlib import Path

from accordant_agents import EventBus
from examples._shared import live_registry
from examples.travel.inventory import parse_flights_payload, parse_hotels_payload
from examples.travel.offline import DEMO_QUERY, offline_registry
from examples.travel.planner import TripPlan, plan_trip

MODEL_NAMES = ("intent", "narrator")
SAMPLE_INVENTORY = Path(__file__).parent / "sample_inventory.json"


async def run_demo(
    *, offline: bool, query: str = DEMO_QUERY, bus: EventBus | None = None
) -> TripPlan:
    """Plan ``query`` against the bundled synthetic inventory."""
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    payload = json.loads(SAMPLE_INVENTORY.read_text(encoding="utf-8"))
    return await plan_trip(
        query,
        registry=registry,
        flights=parse_flights_payload(payload),
        hotels=parse_hotels_payload(payload),
        bus=bus,
    )


def summarize(plan: TripPlan) -> str:
    b = plan.breakdown
    return "\n".join(
        [
            f"destination: {plan.intent.destination}",
            f"flights ${b.flights_usd:,.2f}  hotel ${b.hotel_usd:,.2f}  total ${b.total_usd:,.2f}",
            f"budget ${b.budget_usd:,.2f}  within budget: {b.within_budget}",
            f"rounds: {plan.rounds}  converged: {plan.converged}",
            plan.summary,
        ]
    )
