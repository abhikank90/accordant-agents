"""OpenTelemetry sink tests, using the SDK's in-memory exporter (no network)."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

import pytest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from accordant_agents import MissingDependencyError
from accordant_agents.agents import Message
from accordant_agents.coordinator import Coordinator
from accordant_agents.cost import CostTracker, Price, PriceTable
from accordant_agents.events import Event, EventBus, EventKind, observe_costs
from accordant_agents.models import ChatMessage
from accordant_agents.otel import OpenTelemetrySink
from tests.fakes import FakeAgent, FakeModel, location_rule, take_when_messaged


@pytest.fixture
def exporter() -> InMemorySpanExporter:
    return InMemorySpanExporter()


@pytest.fixture
def tracer(exporter: InMemorySpanExporter) -> Any:
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider.get_tracer("tests")


def _spans(exporter: InMemorySpanExporter) -> dict[str, list[ReadableSpan]]:
    grouped: dict[str, list[ReadableSpan]] = {}
    for span in exporter.get_finished_spans():
        grouped.setdefault(span.name, []).append(span)
    return grouped


def _run_location_scenario(tracer: Any, *, capture_content: bool = False) -> None:
    owner = FakeAgent(
        "agent_a",
        owns=["location"],
        respond=take_when_messaged("location_a", lambda s: s["location_b"]),
    )
    bus = EventBus([OpenTelemetrySink(tracer)], capture_content=capture_content)
    coordinator = Coordinator([owner, FakeAgent("agent_c")], {"location": [location_rule]}, bus=bus)
    asyncio.run(coordinator.run({"location_a": "north", "location_b": "south"}, run_id="run-otel"))


# ── Spans for a run ───────────────────────────────────────────────────────────


def test_run_becomes_a_root_span_with_timed_children(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    _run_location_scenario(tracer)
    spans = _spans(exporter)

    (root,) = spans["accordant.run"]
    assert root.parent is None
    assert root.attributes is not None
    assert root.attributes["accordant.run_id"] == "run-otel"
    assert root.attributes["accordant.converged"] is True
    assert root.attributes["accordant.round"] == 2

    agent_runs = spans["accordant.agent_run"]
    assert len(agent_runs) == 3  # two agents in round 1, one re-run in round 2
    for span in agent_runs:
        assert span.parent is not None
        assert span.parent.span_id == root.context.span_id
        assert span.end_time is not None and span.start_time is not None
        assert span.end_time >= span.start_time

    assert {s.attributes["accordant.agent"] for s in agent_runs if s.attributes} == {
        "agent_a",
        "agent_c",
    }


def test_rule_checks_and_rounds_are_timed_child_spans(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    _run_location_scenario(tracer)
    spans = _spans(exporter)
    assert len(spans["accordant.rule_check"]) == 2
    assert len(spans["accordant.round_finished"]) == 2
    (rule_check, _) = spans["accordant.rule_check"]
    assert rule_check.attributes is not None
    assert rule_check.attributes["accordant.constraint_type"] == "location"
    assert rule_check.attributes["accordant.conflicts"] == 1


def test_untimed_events_are_span_events_on_the_run(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    _run_location_scenario(tracer)
    (root,) = _spans(exporter)["accordant.run"]
    names = [event.name for event in root.events]
    assert names.count("accordant.conflict_detected") == 1
    assert names.count("accordant.message_routed") == 1
    assert names.count("accordant.rerun") == 1
    assert names.count("accordant.lifecycle_change") == 2
    routed = next(e for e in root.events if e.name == "accordant.message_routed")
    assert routed.attributes is not None
    assert routed.attributes["accordant.agent"] == "agent_a"


def test_content_is_absent_from_spans_by_default(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    _run_location_scenario(tracer)
    for span in exporter.get_finished_spans():
        assert span.attributes is not None
        assert "accordant.prompt" not in span.attributes
        assert "accordant.output" not in span.attributes


# ── Model calls and cost ──────────────────────────────────────────────────────


class _Writer:
    def __init__(self, client: Any) -> None:
        self._client = client
        self.name = "writer"
        self.owns: set[str] = set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        await self._client.complete([ChatMessage(role="user", content="draft")])
        return {}


def test_model_call_span_carries_tokens_cost_and_content_only_on_opt_in(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    price = Price(input_per_million=Decimal("2"), output_per_million=Decimal("8"))
    tracker = CostTracker(PriceTable({"fake": price}))
    client = tracker.track("writer", FakeModel("fake", reply="answer"))

    bus = EventBus([OpenTelemetrySink(tracer)])
    observe_costs(bus, tracker)
    asyncio.run(Coordinator([_Writer(client)], {}, bus=bus).run({}, run_id="run-m"))

    (call,) = _spans(exporter)["accordant.model_call"]
    assert call.attributes is not None
    assert call.attributes["accordant.model"] == "fake"
    assert call.attributes["accordant.input_tokens"] == 1
    assert Decimal(str(call.attributes["accordant.cost"])) == Decimal("0.00001")
    assert call.attributes["accordant.run_id"] == "run-m"
    assert "accordant.output" not in call.attributes

    exporter.clear()
    open_tracker = CostTracker(PriceTable({"fake": price}))
    open_client = open_tracker.track("writer", FakeModel("fake", reply="answer"))
    bus_open = EventBus([OpenTelemetrySink(tracer)], capture_content=True)
    observe_costs(bus_open, open_tracker)
    asyncio.run(Coordinator([_Writer(open_client)], {}, bus=bus_open).run({}, run_id="run-n"))
    (open_call,) = _spans(exporter)["accordant.model_call"]
    assert open_call.attributes is not None
    assert open_call.attributes["accordant.output"] == "answer"
    assert open_call.attributes["accordant.prompt"] == "user: draft"


def test_model_call_outside_a_run_is_a_root_level_timed_span(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    tracker = CostTracker()
    bus = EventBus([OpenTelemetrySink(tracer)])
    observe_costs(bus, tracker)
    asyncio.run(tracker.track("solo", FakeModel("m")).complete([]))

    (call,) = _spans(exporter)["accordant.model_call"]
    assert call.parent is None
    assert call.start_time is not None and call.end_time is not None
    assert call.end_time >= call.start_time


# ── Failed runs and direct event handling ─────────────────────────────────────


def test_failed_run_still_ends_its_root_span(exporter: InMemorySpanExporter, tracer: Any) -> None:
    def explode(state: Mapping[str, Any], inbox: Sequence[Message]) -> Any:
        raise RuntimeError("boom")

    bus = EventBus([OpenTelemetrySink(tracer)])
    coordinator = Coordinator([FakeAgent("broken", respond=explode)], {}, bus=bus)
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(coordinator.run({}, run_id="run-bad"))

    (root,) = _spans(exporter)["accordant.run"]
    assert root.attributes is not None
    assert root.attributes["accordant.status"] == "error"


def test_run_finished_for_unknown_run_is_ignored(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    sink = OpenTelemetrySink(tracer)
    sink.handle(Event(kind=EventKind.RUN_FINISHED, run_id="never-started"))
    sink.handle(Event(kind=EventKind.RUN_FINISHED))
    assert exporter.get_finished_spans() == ()


def test_timed_event_without_run_id_is_a_root_span(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    OpenTelemetrySink(tracer).handle(Event(kind=EventKind.RULE_CHECK, duration_s=0.5))
    (span,) = _spans(exporter)["accordant.rule_check"]
    assert span.parent is None
    assert span.end_time is not None and span.start_time is not None
    assert span.end_time - span.start_time == 500_000_000


def test_attribute_values_are_encoded_for_otel(exporter: InMemorySpanExporter, tracer: Any) -> None:
    event = Event(
        kind=EventKind.CONFLICT_DETECTED,
        run_id="r",
        attributes={"agents": ["a", "b"], "count": 2, "severe": False, "nothing": None},
    )
    sink = OpenTelemetrySink(tracer)
    sink.handle(Event(kind=EventKind.RUN_STARTED, run_id="r"))
    sink.handle(event)
    sink.handle(Event(kind=EventKind.RUN_FINISHED, run_id="r"))
    (root,) = _spans(exporter)["accordant.run"]
    (detected,) = root.events
    assert detected.attributes is not None
    assert json.loads(str(detected.attributes["accordant.agents"])) == ["a", "b"]
    assert detected.attributes["accordant.count"] == 2
    assert detected.attributes["accordant.severe"] is False
    assert detected.attributes["accordant.nothing"] == "null"


def test_default_tracer_is_used_when_none_is_given() -> None:
    sink = OpenTelemetrySink()
    sink.handle(Event(kind=EventKind.RUN_STARTED))
    sink.handle(Event(kind=EventKind.RUN_FINISHED))


def test_missing_sdk_raises_with_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", None)
    with pytest.raises(MissingDependencyError, match=r"accordant-agents\[otel\]"):
        OpenTelemetrySink()


def test_untimed_event_outside_a_run_is_a_zero_length_span(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    OpenTelemetrySink(tracer).handle(Event(kind=EventKind.CONFLICT_DETECTED, run_id=None))
    (span,) = _spans(exporter)["accordant.conflict_detected"]
    assert span.parent is None
    assert span.start_time == span.end_time


def test_timed_event_for_an_unknown_run_has_no_parent(
    exporter: InMemorySpanExporter, tracer: Any
) -> None:
    OpenTelemetrySink(tracer).handle(
        Event(kind=EventKind.AGENT_RUN, run_id="never-started", duration_s=0.1)
    )
    (span,) = _spans(exporter)["accordant.agent_run"]
    assert span.parent is None
