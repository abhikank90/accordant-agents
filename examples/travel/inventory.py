"""Inventory records and parsers for SerpAPI-style flight and Nuitee-style hotel payloads."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field


class FlightOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    price_usd: float = Field(ge=0)
    airline: str | None = None
    departure: str | None = None


class HotelOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    name: str = Field(min_length=1)
    total_usd: float = Field(ge=0)
    rating: float | None = None


def parse_flights_payload(payload: Mapping[str, object]) -> list[FlightOption]:
    """Read ``{"flights": [{"price_usd": ...}, ...]}``."""
    flights = payload.get("flights", [])
    return [FlightOption.model_validate(item) for item in _items(flights)]


def parse_hotels_payload(payload: Mapping[str, object]) -> list[HotelOption]:
    """Read ``{"hotels": [{"name": ..., "total_usd": ...}, ...]}``."""
    hotels = payload.get("hotels", [])
    return [HotelOption.model_validate(item) for item in _items(hotels)]


def _items(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("inventory payload must hold a list")
    return list(value)
