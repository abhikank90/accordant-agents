"""Coordinated travel agents: flights are chosen once, the hotel owns the budget conflict."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Message
from examples.travel.budget import BUDGET_BREACH
from examples.travel.inventory import FlightOption, HotelOption

HOTEL_BUDGET_SHARE = 0.5


class FlightAgent:
    """Takes the cheapest flight. Owns no constraint."""

    name = "flights"

    @property
    def owns(self) -> set[str]:
        return set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        flights = [FlightOption.model_validate(item) for item in state.get("flights", [])]
        if not flights:
            return {"flight_cost_usd": 0.0}
        cheapest = min(flights, key=lambda option: option.price_usd)
        return {"flight_cost_usd": cheapest.price_usd, "flight_choice": cheapest.model_dump()}


class HotelAgent:
    """Starts with the best-rated stay under half the budget. Owns ``budget_breach``.

    When a breach is routed to it, it switches to the cheapest stay.
    """

    name = "hotels"

    @property
    def owns(self) -> set[str]:
        return {BUDGET_BREACH}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        hotels = [HotelOption.model_validate(item) for item in state.get("hotels", [])]
        if not hotels:
            return {"hotel_cost_usd": 0.0, "hotel_choice": None}
        cheapest = min(hotels, key=lambda option: option.total_usd)
        if inbox:
            choice = cheapest
        else:
            limit = HOTEL_BUDGET_SHARE * float(state.get("budget_usd", 0.0))
            affordable = [option for option in hotels if option.total_usd <= limit]
            choice = (
                max(affordable, key=lambda option: (option.rating or 0.0, -option.total_usd))
                if affordable
                else cheapest
            )
        return {"hotel_cost_usd": choice.total_usd, "hotel_choice": choice.model_dump()}
