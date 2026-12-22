"""Travel planning: a trip request becomes a budgeted plan, checked by a budget rule.

The scenario. A traveller writes a request in plain language, for example "Lisbon, 2000
USD, five days in May". Planning a trip means finding a flight and a hotel, then checking
that the trip fits the budget once daily costs are added. The request is often vague, so the
first step is to turn it into structured fields.

The problem this example solves. A flight and a hotel can each look affordable, and still
push the trip over the budget once activities, food and extras are added. The planner has to
add up the whole trip, not just the two bookings. This example was rebuilt from Voyager-TPF,
the travel planner this library grew out of, and keeps its budget arithmetic.

The agents.

- ``IntentAgent`` asks its model (registered as ``intent``) to turn the request into a
  structured trip: destination, budget, duration, interests. It owns no rule. If the model's
  reply is not valid, the planner refuses it instead of guessing.
- ``FlightAgent`` takes the cheapest flight in the inventory. It calls no model and owns no
  rule.
- ``HotelAgent`` owns ``budget_breach``. It starts with the best-rated stay that costs at most
  half the budget, or the cheapest stay if none does. When a breach is routed to it, it
  switches to the cheapest stay. It calls no model.
- ``NarratorAgent`` asks its model (registered as ``narrator``) to summarise the finished plan.
  It gets the figures only, not the full state, and owns no rule.

The rule. ``budget_rule`` adds the flight and the hotel to fixed shares of the budget for
activities (10%), food (15%) and miscellany (5%). It fires ``budget_breach`` when the total
is more than the budget. For example, a 540 flight and a 510 hotel against a 2000 budget give
540 + 510 + 200 + 300 + 100 = 1650, which is within budget. The same flight and a 265 hotel
against a 1000 budget give 1105, which is 105 over.

What is not reproduced. Voyager-TPF's retry loop, which tightened the budget and planned
again, is not part of this example. The rule only reports the breach, and the hotel agent
does the one thing it can: switch to the cheapest stay. If that is still over budget, the
plan reports the breach rather than hiding it.

The demo inventory. The bundled ``sample_inventory.json`` is synthetic. This example makes no
calls to travel providers, and the caller supplies the flights and hotels. Live model runs
need the ``anthropic`` extra, ``ANTHROPIC_API_KEY``, and ``TRAVEL_MODEL``.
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
