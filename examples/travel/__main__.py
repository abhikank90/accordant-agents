"""Plan a trip with live models: ``python -m examples.travel "Lisbon, 2000 USD, 5 days"``.

Needs the ``anthropic`` extra, ``ANTHROPIC_API_KEY``, and ``TRAVEL_MODEL`` set to a
model name your account can use. Inventory comes from the bundled synthetic
``sample_inventory.json``, not from a travel provider.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from accordant_agents import ModelRegistry
from examples.travel.inventory import parse_flights_payload, parse_hotels_payload
from examples.travel.planner import plan_trip


async def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print('usage: python -m examples.travel "<trip request with a budget>"', file=sys.stderr)
        return 2
    from accordant_agents.adapters.anthropic_adapter import AnthropicClient

    model = os.environ.get("TRAVEL_MODEL", "").strip()
    if not model:
        print("set TRAVEL_MODEL to a model name your account can use", file=sys.stderr)
        return 2
    registry = ModelRegistry()
    registry.register(AnthropicClient(model), name="intent")
    registry.register(AnthropicClient(model), name="narrator")

    payload = json.loads((Path(__file__).parent / "sample_inventory.json").read_text())
    plan = await plan_trip(
        argv[0],
        registry=registry,
        flights=parse_flights_payload(payload),
        hotels=parse_hotels_payload(payload),
    )
    b = plan.breakdown
    print(f"destination: {plan.intent.destination}")
    print(f"flights ${b.flights_usd:,.2f}  hotel ${b.hotel_usd:,.2f}  total ${b.total_usd:,.2f}")
    print(f"budget ${b.budget_usd:,.2f}  within budget: {b.within_budget}")
    print(f"rounds: {plan.rounds}  converged: {plan.converged}")
    print(plan.summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
