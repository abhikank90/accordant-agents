"""Scripted model replies for an offline travel run. The same fakes back the tests."""

from __future__ import annotations

import json
from typing import Any

from accordant_agents import ModelRegistry
from examples._shared import scripted_registry

DEMO_QUERY = "Lisbon, 2000 USD, 5 days in May 2027"
DEMO_INTENT = {
    "destination": "Lisbon",
    "budget_usd": 2000,
    "duration_days": 5,
    "travel_month": "May",
    "travel_year": 2027,
    "interests": ["food"],
    "raw_query": DEMO_QUERY,
}
DEMO_NARRATIVE = "The plan fits the budget with the cheapest flight and a rated hotel."


def _scripted_intent(system: str, payload: dict[str, Any]) -> str:
    return json.dumps(DEMO_INTENT)


def _scripted_narrator(system: str, payload: dict[str, Any]) -> str:
    return DEMO_NARRATIVE


def offline_registry() -> ModelRegistry:
    """Scripted intent and narrator models, for a run with no API key."""
    return scripted_registry({"intent": _scripted_intent, "narrator": _scripted_narrator})
