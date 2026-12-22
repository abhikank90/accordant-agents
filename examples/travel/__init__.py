"""Travel planning: a trip request becomes a budgeted plan, checked by a budget rule.

The problem: a traveller asks for a trip with a budget, and the flight and the hotel
together can push the total past it once the daily costs (activities, food, extras) are
added. This example was rebuilt from Voyager-TPF, the travel planner this library grew
out of, and keeps its budget arithmetic.

Agents.

- ``IntentAgent`` asks its model (registered as ``intent``) to turn the request into a
  structured trip: destination, budget, duration and interests. It owns no rule.
- ``FlightAgent`` takes the cheapest flight from the inventory. It calls no model and owns
  no rule.
- ``HotelAgent`` owns ``budget_breach``. It starts with the best-rated stay that costs at
  most half the budget. When a breach is routed to it, it switches to the cheapest stay.
  It calls no model.
- ``NarratorAgent`` asks its model (registered as ``narrator``) to summarise the final plan
  from the figures alone. It owns no rule.

Rule. ``budget_rule`` adds the flight and the hotel to fixed shares of the budget for
activities (10%), food (15%) and miscellany (5%). It raises ``budget_breach`` when the total
is more than the budget. Voyager-TPF's retry loop, which tightened the budget and planned
again, is not reproduced. The rule only reports the breach.

Inventory is supplied by the caller. This example makes no calls to travel providers. The
bundled inventory is synthetic. Live runs need the ``anthropic`` extra, ``ANTHROPIC_API_KEY``
and ``TRAVEL_MODEL``.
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
