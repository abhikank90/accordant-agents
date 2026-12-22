"""Travel planner rebuilt on accordant-agents.

The budget rule follows Voyager-TPF's budget guardrail. Intent parsing and the
summary call models through the ``ModelRegistry``. Inventory is supplied by the
caller; this example makes no network calls to travel providers.
"""

from examples.travel.agents import FlightAgent, HotelAgent
from examples.travel.budget import BUDGET_BREACH, BudgetBreakdown, budget_breakdown, budget_rule
from examples.travel.intent import IntentAgent, IntentError, TripIntent
from examples.travel.inventory import (
    FlightOption,
    HotelOption,
    parse_flights_payload,
    parse_hotels_payload,
)
from examples.travel.narrator import NarratorAgent
from examples.travel.planner import TripPlan, build_planner, plan_trip

__all__ = [
    "BUDGET_BREACH",
    "BudgetBreakdown",
    "FlightAgent",
    "FlightOption",
    "HotelAgent",
    "HotelOption",
    "IntentAgent",
    "IntentError",
    "NarratorAgent",
    "TripIntent",
    "TripPlan",
    "budget_breakdown",
    "budget_rule",
    "build_planner",
    "parse_flights_payload",
    "parse_hotels_payload",
    "plan_trip",
]
