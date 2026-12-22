"""Summary of the final plan, written by a model registered under ``narrator``."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from accordant_agents import ChatMessage, CoordinationError, ModelRegistry
from examples.travel.budget import BudgetBreakdown

SYSTEM_PROMPT = (
    "Summarise the trip plan in three sentences. Use only the figures you are given. "
    "Say clearly whether the plan is within budget."
)


class NarratorAgent:
    name = "narrator"
    model = "narrator"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    async def narrate(self, state: Mapping[str, Any], breakdown: BudgetBreakdown) -> str:
        client = self._registry.for_agent(self)
        if client is None:
            raise CoordinationError("the narrator agent has no model")
        facts = {
            "destination": state.get("intent", {}).get("destination"),
            "budget_usd": breakdown.budget_usd,
            "flights_usd": breakdown.flights_usd,
            "hotel_usd": breakdown.hotel_usd,
            "total_usd": breakdown.total_usd,
            "within_budget": breakdown.within_budget,
        }
        reply = await client.complete(
            [
                ChatMessage(role="system", content=SYSTEM_PROMPT),
                ChatMessage(role="user", content=json.dumps(facts, sort_keys=True)),
            ],
            max_tokens=300,
            temperature=0.0,
        )
        return reply.text.strip()
