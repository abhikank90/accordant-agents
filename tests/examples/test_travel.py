"""Travel example: budget rule, agents, model calls through the registry, and planning."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from examples.travel import (
    BUDGET_BREACH,
    FlightAgent,
    HotelAgent,
    HotelOption,
    IntentAgent,
    IntentError,
    NarratorAgent,
    budget_breakdown,
    budget_rule,
    parse_flights_payload,
    parse_hotels_payload,
    plan_trip,
)
from examples.travel.budget import ACTIVITY_RATIO, FOOD_RATIO, MISC_RATIO
from pydantic import ValidationError

from accordant_agents import CoordinationError, Message, ModelRegistry, UnknownModelError
from tests.fakes import FakeModel

HOTELS = [
    HotelOption(name="Harbour", total_usd=420.0, rating=8.2),
    HotelOption(name="Lodge", total_usd=510.0, rating=9.0),
    HotelOption(name="Station", total_usd=265.0, rating=7.1),
]
INTENT_JSON = json.dumps(
    {
        "destination": "Lisbon",
        "budget_usd": 2000,
        "duration_days": 5,
        "interests": ["food"],
        "raw_query": "Lisbon, 2000 USD, 5 days",
    }
)


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _registry(
    intent_reply: str = INTENT_JSON, narrator_reply: str = "Fits the budget."
) -> ModelRegistry:
    registry = ModelRegistry()
    registry.register(FakeModel("intent", reply=intent_reply), name="intent")
    registry.register(FakeModel("narrator", reply=narrator_reply), name="narrator")
    return registry


def _model(registry: ModelRegistry, name: str) -> FakeModel:
    client = registry.get(name)
    assert isinstance(client, FakeModel)
    return client


def _conflict_message(kind: str, agents: list[str]) -> Message:
    return Message(
        from_agent="coordinator",
        to_agent="hotels",
        message_type="conflict",
        data={"type": kind, "agents": agents},
        round=2,
    )


# ── Budget rule ───────────────────────────────────────────────────────────────


def test_budget_uses_voyager_shares_and_total() -> None:
    breakdown = budget_breakdown(
        {"budget_usd": 2000, "flight_cost_usd": 540, "hotel_cost_usd": 510}
    )

    assert ACTIVITY_RATIO == 0.10 and FOOD_RATIO == 0.15 and MISC_RATIO == 0.05
    assert breakdown.activities_usd == pytest.approx(200.0)
    assert breakdown.food_usd == pytest.approx(300.0)
    assert breakdown.misc_usd == pytest.approx(100.0)
    assert breakdown.total_usd == 1650.0
    assert breakdown.within_budget is True
    assert breakdown.overage_usd == 0.0


def test_over_budget_reports_the_overage() -> None:
    breakdown = budget_breakdown(
        {"budget_usd": 1000, "flight_cost_usd": 540, "hotel_cost_usd": 265}
    )

    assert breakdown.total_usd == 1105.0
    assert breakdown.within_budget is False
    assert breakdown.overage_usd == 105.0


def test_total_exactly_at_budget_is_within() -> None:
    breakdown = budget_breakdown(
        {"budget_usd": 1000, "flight_cost_usd": 400, "hotel_cost_usd": 300}
    )
    assert breakdown.total_usd == 1000.0
    assert breakdown.within_budget is True
    assert budget_rule({"budget_usd": 1000, "flight_cost_usd": 400, "hotel_cost_usd": 300}) == []


def test_budget_rule_emits_one_breach_with_evidence() -> None:
    (conflict,) = budget_rule({"budget_usd": 1000, "flight_cost_usd": 540, "hotel_cost_usd": 265})

    assert conflict.type == BUDGET_BREACH
    assert conflict.agents == ("flights", "hotels")
    assert conflict.evidence == {"limit_usd": 1000.0, "total_usd": 1105.0}


# ── Inventory parsing ─────────────────────────────────────────────────────────


def test_payload_parsers_read_recorded_shapes() -> None:
    flights = parse_flights_payload({"flights": [{"price_usd": 570.0, "airline": "A", "stops": 0}]})
    hotels = parse_hotels_payload({"hotels": [{"name": "H", "total_usd": 329.08, "rating": 8.1}]})

    assert flights[0].price_usd == 570.0
    assert hotels[0].total_usd == 329.08
    assert parse_flights_payload({}) == []


@pytest.mark.parametrize(
    "payload",
    [{"flights": "oops"}, {"flights": [{"airline": "no price"}]}, {"flights": [{"price_usd": -1}]}],
)
def test_flight_payloads_are_validated(payload: dict[str, Any]) -> None:
    with pytest.raises((ValidationError, ValueError)):
        parse_flights_payload(payload)


# ── Agents ────────────────────────────────────────────────────────────────────


def test_flight_agent_takes_the_cheapest_option() -> None:
    update = _run(FlightAgent().run({"flights": [{"price_usd": 700.0}, {"price_usd": 540.0}]}, []))
    assert update["flight_cost_usd"] == 540.0


def test_flight_agent_with_no_flights_costs_nothing() -> None:
    assert _run(FlightAgent().run({"flights": []}, [])) == {"flight_cost_usd": 0.0}
    assert FlightAgent().owns == set()


def test_hotel_agent_starts_with_best_rated_stay_under_half_budget() -> None:
    state = {"budget_usd": 2000, "hotels": [h.model_dump() for h in HOTELS]}
    update = _run(HotelAgent().run(state, []))

    assert update["hotel_cost_usd"] == 510.0
    assert update["hotel_choice"]["name"] == "Lodge"


def test_hotel_agent_falls_back_to_cheapest_when_nothing_is_affordable() -> None:
    state = {"budget_usd": 400, "hotels": [h.model_dump() for h in HOTELS]}
    assert _run(HotelAgent().run(state, []))["hotel_cost_usd"] == 265.0


def test_hotel_agent_takes_the_cheapest_stay_after_a_breach_is_routed() -> None:
    state = {"budget_usd": 2000, "hotels": [h.model_dump() for h in HOTELS]}
    update = _run(
        HotelAgent().run(state, [_conflict_message(BUDGET_BREACH, ["flights", "hotels"])])
    )

    assert update["hotel_cost_usd"] == 265.0


def test_hotel_agent_owns_the_budget_constraint() -> None:
    assert HotelAgent().owns == {BUDGET_BREACH}


def test_hotel_agent_with_no_hotels_costs_nothing() -> None:
    assert _run(HotelAgent().run({"hotels": []}, [])) == {
        "hotel_cost_usd": 0.0,
        "hotel_choice": None,
    }


# ── Intent parsing through the registry ───────────────────────────────────────


def test_intent_agent_parses_the_model_reply() -> None:
    registry = _registry()
    intent = _run(IntentAgent(registry).parse("Lisbon, 2000 USD, 5 days"))

    assert intent.destination == "Lisbon"
    assert intent.budget_usd == 2000.0
    assert intent.interests == ("food",)
    calls = _model(registry, "intent").calls
    assert len(calls) == 1
    assert [m.role for m in calls[0]["messages"]] == ["system", "user"]


def test_intent_agent_accepts_a_fenced_reply() -> None:
    registry = _registry(intent_reply=f"```json\n{INTENT_JSON}\n```")
    assert _run(IntentAgent(registry).parse("x")).destination == "Lisbon"


@pytest.mark.parametrize(
    "reply",
    ["not json at all", json.dumps({"destination": ""}), json.dumps({"budget_usd": 5})],
)
def test_intent_agent_rejects_malformed_replies(reply: str) -> None:
    with pytest.raises(IntentError):
        _run(IntentAgent(_registry(intent_reply=reply)).parse("x"))


def test_intent_agent_needs_a_registered_model() -> None:
    with pytest.raises(UnknownModelError):
        _run(IntentAgent(ModelRegistry()).parse("x"))


def test_intent_agent_reports_when_the_registry_gives_no_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _registry()
    monkeypatch.setattr(registry, "for_agent", lambda agent: None)
    with pytest.raises(CoordinationError, match="no model"):
        _run(IntentAgent(registry).parse("x"))


def test_narrator_sends_only_the_figures() -> None:
    registry = _registry(narrator_reply="  Lisbon fits.  ")
    plan = _run(
        plan_trip(
            "Lisbon, 2000 USD, 5 days",
            registry=registry,
            flights=parse_flights_payload({"flights": [{"price_usd": 540.0}]}),
            hotels=HOTELS,
        )
    )
    assert plan.summary == "Lisbon fits."
    narrator_calls = _model(registry, "narrator").calls
    facts = json.loads(narrator_calls[0]["messages"][1].content)
    assert facts["destination"] == "Lisbon"
    assert facts["within_budget"] is True


def test_narrator_needs_a_model(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = _registry()
    monkeypatch.setattr(registry, "for_agent", lambda agent: None)
    breakdown = budget_breakdown({"budget_usd": 1000})
    with pytest.raises(CoordinationError):
        _run(NarratorAgent(registry).narrate({"intent": {}}, breakdown))


# ── Planning ──────────────────────────────────────────────────────────────────


def test_plan_trip_stays_within_budget_and_converges() -> None:
    registry = _registry()
    plan = _run(
        plan_trip(
            "Lisbon, 2000 USD, 5 days",
            registry=registry,
            flights=parse_flights_payload(
                {"flights": [{"price_usd": 540.0}, {"price_usd": 615.0}]}
            ),
            hotels=HOTELS,
        )
    )

    assert plan.converged is True
    assert plan.rounds == 1
    assert plan.breakdown.total_usd == 1650.0
    assert plan.state["flight_cost_usd"] == 540.0
    assert plan.state["hotel_cost_usd"] == 510.0
    assert len(_model(registry, "intent").calls) == 1
    assert len(_model(registry, "narrator").calls) == 1


def test_plan_trip_reports_an_unresolvable_breach() -> None:
    intent = json.dumps({"destination": "Porto", "budget_usd": 1000, "raw_query": "x"})
    plan = _run(
        plan_trip(
            "Porto",
            registry=_registry(intent_reply=intent),
            flights=parse_flights_payload({"flights": [{"price_usd": 540.0}]}),
            hotels=HOTELS,
        )
    )

    assert plan.converged is False
    assert plan.breakdown.within_budget is False
    assert plan.breakdown.overage_usd == 105.0
    assert plan.state["hotel_cost_usd"] == 265.0  # the hotel agent did switch to the cheapest


def test_plan_trip_requires_a_budget() -> None:
    intent = json.dumps({"destination": "Porto", "raw_query": "x"})
    with pytest.raises(IntentError, match="budget"):
        _run(
            plan_trip(
                "Porto",
                registry=_registry(intent_reply=intent),
                flights=[],
                hotels=[],
            )
        )
