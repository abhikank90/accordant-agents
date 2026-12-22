"""Parity with Voyager-TPF's budget guardrail on recorded inventory fixtures.

Set ``VOYAGER_TPF_FIXTURES`` to a Voyager-TPF ``fixtures/live_inventory`` directory.
Without it the module is skipped, so no fixture data is needed to run the suite.

For each recorded query, the trip is planned by the library with the recorded
intent as the model's reply and the recorded flights and hotels as inventory. The
expected budget numbers are then computed with an independent restatement of
Voyager-TPF's guardrail arithmetic (``src/agents/budget_guardrail.py``) and compared
with the library's. Only derived numbers are compared. No study output is read or
stored here.

Voyager's retry loop (tighter budgets on a breach) is not part of this comparison.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from examples.travel import parse_flights_payload, parse_hotels_payload, plan_trip

from accordant_agents import ModelRegistry
from tests.fakes import FakeModel

FIXTURE_DIR = os.environ.get("VOYAGER_TPF_FIXTURES", "")

pytestmark = pytest.mark.skipif(
    not FIXTURE_DIR,
    reason="set VOYAGER_TPF_FIXTURES to a Voyager-TPF fixtures/live_inventory directory",
)


def _cases() -> list[tuple[str, str, str]]:
    """(intent file, flights file, hotels file) triples, paired by sorted order.

    Recorded intents and inventory do not share query ids, so no true pairing exists.
    The check is arithmetic on realistic cost and budget values, so each intent is
    paired with the next flights and hotels file in turn, wrapping around.
    """
    if not FIXTURE_DIR:
        return []
    root = Path(FIXTURE_DIR)
    intents = sorted(p.name for p in root.glob("*_intent.json"))
    flights = sorted(p.name for p in root.glob("*_serpapi.json"))
    hotels = sorted(p.name for p in root.glob("*_nuitee.json"))
    if not (intents and flights and hotels):
        return []
    return [
        (intent, flights[i % len(flights)], hotels[i % len(hotels)])
        for i, intent in enumerate(intents)
    ]


def _read(root: Path, name: str) -> Any:
    return json.loads((root / name).read_text(encoding="utf-8"))


def voyager_guardrail(budget: float, flight_cost: float, hotel_cost: float) -> dict[str, Any]:
    """Independent restatement of Voyager-TPF's budget guardrail arithmetic."""
    activities = budget * 0.10
    food = budget * 0.15
    misc = budget * 0.05
    total = flight_cost + hotel_cost + activities + food + misc
    return {
        "total_usd": round(total, 2),
        "within_budget": total <= budget,
        "overage_usd": round(max(0.0, total - budget), 2),
    }


def test_fixture_directory_yields_cases() -> None:
    if not FIXTURE_DIR:
        pytest.skip("VOYAGER_TPF_FIXTURES not set")
    assert _cases(), f"no intent, flights and hotels files found in {FIXTURE_DIR}"


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c[0])
def test_budget_numbers_match_voyager_guardrail(case: tuple[str, str, str]) -> None:
    root = Path(FIXTURE_DIR)
    intent_name, flights_name, hotels_name = case
    intent_payload: dict[str, Any] = _read(root, intent_name)["intent"]
    if intent_payload.get("budget_usd") is None:
        pytest.skip("recorded query states no budget")
    budget = float(intent_payload["budget_usd"])
    flights = parse_flights_payload(_read(root, flights_name))
    hotels = parse_hotels_payload(_read(root, hotels_name))

    registry = ModelRegistry()
    registry.register(FakeModel("intent", reply=json.dumps(intent_payload)), name="intent")
    registry.register(FakeModel("narrator", reply="parity"), name="narrator")
    plan = asyncio.run(
        plan_trip(
            intent_payload.get("raw_query") or intent_payload["destination"],
            registry=registry,
            flights=flights,
            hotels=hotels,
        )
    )

    # Inputs: the flight rule takes the cheapest recorded flight; the hotel is a recorded stay.
    expected_flight = min((f.price_usd for f in flights), default=0.0)
    assert plan.state["flight_cost_usd"] == expected_flight
    recorded_hotels = {h.total_usd for h in hotels}
    hotel_cost = plan.state["hotel_cost_usd"]
    assert hotel_cost == 0.0 or hotel_cost in recorded_hotels

    # Outputs: the library's budget arithmetic must equal the guardrail's on the same costs.
    expected = voyager_guardrail(budget, expected_flight, hotel_cost)
    assert plan.breakdown.total_usd == expected["total_usd"]
    assert plan.breakdown.within_budget is expected["within_budget"]
    assert plan.breakdown.overage_usd == expected["overage_usd"]
    assert plan.converged is expected["within_budget"]
