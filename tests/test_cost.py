"""Tests for price tables and per-agent / per-model cost tracking."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

import pytest

from accordant_agents.cost import CostTracker, Price, PriceTable, Totals, UsageRecord
from accordant_agents.models import ChatMessage, ModelResponse, TokenUsage
from tests.fakes import FakeModel

CHEAP = Price(input_per_million=Decimal("1"), output_per_million=Decimal("4"))
PRICEY = Price(input_per_million=Decimal("10"), output_per_million=Decimal("20"))


# ── Price and PriceTable ──────────────────────────────────────────────────────


def test_price_rejects_negative_amounts() -> None:
    with pytest.raises(ValueError, match="negative"):
        Price(input_per_million=Decimal("-1"), output_per_million=Decimal("1"))
    with pytest.raises(ValueError, match="negative"):
        Price(input_per_million=Decimal("1"), output_per_million=Decimal("-0.01"))


def test_price_rejects_blank_currency() -> None:
    with pytest.raises(ValueError, match="currency"):
        Price(input_per_million=Decimal("1"), output_per_million=Decimal("1"), currency=" ")


def test_default_price_table_is_empty() -> None:
    table = PriceTable()
    assert len(table) == 0
    assert table.currency is None
    assert table.get("anything") is None


def test_price_table_accepts_initial_mapping_and_lookup() -> None:
    table = PriceTable({"cheap": CHEAP})
    assert "cheap" in table
    assert table.get("cheap") == CHEAP
    assert len(table) == 1
    assert table.currency == "USD"


def test_price_table_replaces_existing_price() -> None:
    table = PriceTable({"m": CHEAP})
    table.set("m", PRICEY)
    assert table.get("m") == PRICEY
    assert len(table) == 1


def test_price_table_rejects_mixed_currencies() -> None:
    table = PriceTable({"m": CHEAP})
    eur = Price(input_per_million=Decimal("1"), output_per_million=Decimal("1"), currency="EUR")
    with pytest.raises(ValueError, match="cannot add a price in EUR"):
        table.set("other", eur)


def test_price_table_rejects_blank_model_name() -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        PriceTable().set(" ", CHEAP)


# ── CostTracker: cost computation ─────────────────────────────────────────────


def test_cost_of_applies_per_million_rates() -> None:
    tracker = CostTracker(PriceTable({"m": CHEAP}))
    cost = tracker.cost_of("m", TokenUsage(input_tokens=2_000_000, output_tokens=500_000))
    assert cost == Decimal("2") * Decimal("1") + Decimal("0.5") * Decimal("4")


def test_cost_of_unpriced_model_is_none() -> None:
    assert CostTracker().cost_of("unknown", TokenUsage(input_tokens=5)) is None


def test_prices_property_exposes_table() -> None:
    table = PriceTable({"m": CHEAP})
    assert CostTracker(table).prices is table


def test_tracker_without_prices_gets_an_empty_table() -> None:
    tracker = CostTracker(None)
    assert len(tracker.prices) == 0


def test_tracker_keeps_an_explicitly_empty_table() -> None:
    table = PriceTable()
    tracker = CostTracker(table)
    assert tracker.prices is table


# ── CostTracker: aggregation ──────────────────────────────────────────────────


def test_summary_of_nothing_is_zero() -> None:
    summary = CostTracker().summary()
    assert summary.currency is None
    assert summary.total == Totals()
    assert summary.by_agent == {}
    assert summary.by_model == {}
    assert summary.by_agent_and_model == {}


def test_summary_aggregates_by_agent_model_and_pair() -> None:
    tracker = CostTracker(PriceTable({"cheap": CHEAP, "pricey": PRICEY}))
    tracker.record("hotel", "cheap", TokenUsage(input_tokens=1_000_000, output_tokens=0))
    tracker.record("hotel", "pricey", TokenUsage(input_tokens=0, output_tokens=1_000_000))
    tracker.record("flight", "cheap", TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000))

    summary = tracker.summary()
    assert summary.currency == "USD"
    assert summary.total.calls == 3
    assert summary.total.input_tokens == 2_000_000
    assert summary.total.output_tokens == 2_000_000
    assert summary.total.cost == Decimal("1") + Decimal("20") + Decimal("5")

    assert summary.by_agent["hotel"].calls == 2
    assert summary.by_agent["hotel"].cost == Decimal("21")
    assert summary.by_agent["flight"].cost == Decimal("5")

    assert summary.by_model["cheap"].calls == 2
    assert summary.by_model["cheap"].cost == Decimal("6")
    assert summary.by_model["pricey"].cost == Decimal("20")

    pair = summary.by_agent_and_model[("hotel", "pricey")]
    assert pair.calls == 1
    assert pair.cost == Decimal("20")


def test_unpriced_calls_are_counted_not_costed() -> None:
    tracker = CostTracker(PriceTable({"cheap": CHEAP}))
    tracker.record("hotel", "cheap", TokenUsage(input_tokens=1_000_000))
    tracker.record("hotel", "local-model", TokenUsage(input_tokens=999, output_tokens=1))

    summary = tracker.summary()
    assert summary.total.calls == 2
    assert summary.total.unpriced_calls == 1
    assert summary.total.input_tokens == 1_000_999
    assert summary.total.cost == Decimal("1")
    assert summary.by_model["local-model"].cost == Decimal(0)
    assert summary.by_model["local-model"].unpriced_calls == 1


def test_records_are_returned_in_order_as_a_copy() -> None:
    tracker = CostTracker()
    tracker.record("a", "m", TokenUsage(input_tokens=1))
    records = tracker.records
    assert len(records) == 1
    assert records[0].agent == "a"
    assert records[0].model == "m"
    assert isinstance(records, tuple)


def test_totals_add_accumulates_both_priced_and_unpriced() -> None:
    totals = Totals()
    totals.add(TokenUsage(input_tokens=1, output_tokens=2), Decimal("0.5"))
    totals.add(TokenUsage(input_tokens=3), None)
    assert totals.calls == 2
    assert totals.input_tokens == 4
    assert totals.output_tokens == 2
    assert totals.cost == Decimal("0.5")
    assert totals.unpriced_calls == 1


# ── CostTracker: tracking a live client ───────────────────────────────────────


def test_tracked_client_records_usage_under_agent_and_model() -> None:
    tracker = CostTracker(PriceTable({"fake": CHEAP}))
    inner = FakeModel("fake", usage=TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000))
    client = tracker.track("hotel", inner)

    assert client.name == "fake"
    messages = [ChatMessage(role="user", content="hello")]
    response = asyncio.run(client.complete(messages, max_tokens=50, temperature=0.2))

    assert response.text == "ok"
    assert inner.calls == [{"messages": tuple(messages), "max_tokens": 50, "temperature": 0.2}]
    (record,) = tracker.records
    assert (record.agent, record.model) == ("hotel", "fake")
    assert tracker.summary().by_agent["hotel"].cost == Decimal("5")


def test_tracked_client_forwards_default_arguments() -> None:
    tracker = CostTracker()
    inner = FakeModel("fake")
    client = tracker.track("flight", inner)
    asyncio.run(client.complete([ChatMessage(role="user", content="x")]))
    assert inner.calls[0]["max_tokens"] is None
    assert inner.calls[0]["temperature"] is None
    assert tracker.summary().by_model["fake"].unpriced_calls == 1


def test_tracked_clients_keep_separate_agent_attribution() -> None:
    tracker = CostTracker(PriceTable({"fake": CHEAP}))
    shared = FakeModel("fake")
    first = tracker.track("first", shared)
    second = tracker.track("second", shared)
    message = [ChatMessage(role="user", content="x")]
    asyncio.run(first.complete(message))
    asyncio.run(second.complete(message))
    summary = tracker.summary()
    assert set(summary.by_agent) == {"first", "second"}
    assert summary.by_agent["first"].calls == 1
    assert summary.by_agent["second"].calls == 1


def test_observers_receive_each_tracked_call() -> None:
    tracker = CostTracker(PriceTable({"fake": CHEAP}))
    seen: list[tuple[str, str, str, float]] = []

    def observer(
        record: UsageRecord, messages: Any, response: ModelResponse, duration: float
    ) -> None:
        seen.append((record.agent, record.model, response.text, duration))

    tracker.add_observer(observer)
    client = tracker.track("hotel", FakeModel("fake", reply="pong"))
    asyncio.run(client.complete([ChatMessage(role="user", content="ping")]))

    ((agent, model, text, duration),) = seen
    assert (agent, model, text) == ("hotel", "fake", "pong")
    assert duration >= 0.0
    assert tracker.records[0].usage == TokenUsage(input_tokens=1, output_tokens=1)


def test_record_call_records_and_notifies_without_a_client() -> None:
    tracker = CostTracker()
    calls: list[UsageRecord] = []
    tracker.add_observer(lambda record, messages, response, duration: calls.append(record))
    response = ModelResponse(text="x", usage=TokenUsage(input_tokens=2), model="m")
    tracker.record_call("planner", "m", [], response, 0.25)
    assert calls == [UsageRecord(agent="planner", model="m", usage=TokenUsage(input_tokens=2))]
    assert tracker.summary().by_agent["planner"].input_tokens == 2
