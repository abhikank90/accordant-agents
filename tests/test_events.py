"""Tests for events, scopes, sinks, the event bus, and cost-to-event wiring."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from accordant_agents.cost import CostTracker, Price, PriceTable
from accordant_agents.events import (
    Event,
    EventBus,
    EventKind,
    JsonLogSink,
    MemorySink,
    current_scope,
    observe_costs,
    run_scope,
)
from accordant_agents.models import ChatMessage, TokenUsage
from tests.fakes import FakeModel


class _RaisingSink:
    def handle(self, event: Event) -> None:
        raise RuntimeError("sink is broken")


# ── Event model ───────────────────────────────────────────────────────────────


def test_event_kinds_cover_the_required_set() -> None:
    assert {kind.value for kind in EventKind} == {
        "run_started",
        "run_finished",
        "round_started",
        "round_finished",
        "agent_run",
        "rule_check",
        "conflict_detected",
        "message_routed",
        "rerun",
        "lifecycle_change",
        "escape_hatch",
        "model_call",
        "conflict_proposed",
        "conflict_confirmed",
        "conflict_rejected",
    }


def test_event_defaults_and_timestamp() -> None:
    event = Event(kind=EventKind.RUN_STARTED)
    assert event.run_id is None
    assert event.attributes == {}
    assert event.timestamp.tzinfo is not None
    assert event.timestamp.utcoffset() == timezone.utc.utcoffset(None)


def test_event_is_frozen() -> None:
    event = Event(kind=EventKind.RUN_STARTED)
    with pytest.raises(ValidationError):
        event.run_id = "x"


# ── Run scope ─────────────────────────────────────────────────────────────────


def test_scope_is_set_inside_and_cleared_after() -> None:
    assert current_scope() is None
    with run_scope("run-1", 2, "hotel") as scope:
        assert current_scope() == scope
        assert (scope.run_id, scope.round, scope.agent) == ("run-1", 2, "hotel")
    assert current_scope() is None


def test_nested_scopes_restore_the_outer_scope() -> None:
    with run_scope("run-1", 1, "outer"):
        with run_scope("run-1", 2, "inner"):
            assert current_scope() is not None
            assert current_scope().agent == "inner"  # type: ignore[union-attr]
        assert current_scope().agent == "outer"  # type: ignore[union-attr]


def test_scopes_are_isolated_between_concurrent_tasks() -> None:
    async def work(name: str, seen: list[str]) -> None:
        with run_scope("run-1", 1, name):
            await asyncio.sleep(0)
            scope = current_scope()
            assert scope is not None
            seen.append(scope.agent or "")

    seen: list[str] = []

    async def main() -> None:
        await asyncio.gather(work("alpha", seen), work("beta", seen))

    asyncio.run(main())
    assert sorted(seen) == ["alpha", "beta"]


# ── Sinks ─────────────────────────────────────────────────────────────────────


def test_json_log_sink_writes_one_json_line_at_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="accordant_agents.events")
    event = Event(kind=EventKind.RULE_CHECK, run_id="r1", round=1, constraint_type="location")
    JsonLogSink().handle(event)

    (record,) = caplog.records
    payload = json.loads(record.getMessage())
    assert payload["kind"] == "rule_check"
    assert payload["run_id"] == "r1"
    assert payload["constraint_type"] == "location"
    assert "model" not in payload  # unset fields are omitted


def test_json_log_sink_is_silent_when_level_is_disabled(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="accordant_agents.events")
    JsonLogSink().handle(Event(kind=EventKind.RUN_STARTED))
    assert caplog.records == []


def test_json_log_sink_accepts_its_own_logger_and_level(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("tests.custom_events")
    caplog.set_level(logging.DEBUG, logger="tests.custom_events")
    JsonLogSink(logger, level=logging.DEBUG).handle(Event(kind=EventKind.RUN_STARTED))
    (record,) = caplog.records
    assert record.name == "tests.custom_events"
    assert record.levelno == logging.DEBUG


def test_memory_sink_collects_and_filters_events() -> None:
    sink = MemorySink()
    sink.handle(Event(kind=EventKind.RUN_STARTED))
    sink.handle(Event(kind=EventKind.RERUN, agent="hotel"))
    assert len(sink.events) == 2
    assert [e.agent for e in sink.of_kind(EventKind.RERUN)] == ["hotel"]


# ── Bus: defaults, registration, redaction, isolation ─────────────────────────


def test_bus_defaults_to_json_logging_and_no_content() -> None:
    bus = EventBus()
    assert len(bus.sinks) == 1
    assert isinstance(bus.sinks[0], JsonLogSink)
    assert bus.capture_content is False


def test_passing_sinks_replaces_the_default() -> None:
    memory = MemorySink()
    bus = EventBus([memory])
    assert bus.sinks == (memory,)


def test_add_sink_registers_additional_sinks() -> None:
    first, second = MemorySink(), MemorySink()
    bus = EventBus([first])
    bus.add_sink(second)
    bus.emit(Event(kind=EventKind.RUN_STARTED))
    assert len(first.events) == 1
    assert len(second.events) == 1


def test_prompt_and_output_are_redacted_by_default() -> None:
    sink = MemorySink()
    bus = EventBus([sink])
    original = Event(kind=EventKind.MODEL_CALL, prompt="secret prompt", output="secret output")
    bus.emit(original)

    (delivered,) = sink.events
    assert delivered.prompt is None
    assert delivered.output is None
    assert original.prompt == "secret prompt"  # the caller's event is not mutated


def test_redaction_default_keeps_the_default_json_log_free_of_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="accordant_agents.events")
    EventBus().emit(Event(kind=EventKind.MODEL_CALL, prompt="private", output="also private"))
    (record,) = caplog.records
    assert "private" not in record.getMessage()
    assert "prompt" not in record.getMessage()


def test_capture_content_true_keeps_prompt_and_output() -> None:
    sink = MemorySink()
    bus = EventBus([sink], capture_content=True)
    bus.emit(Event(kind=EventKind.MODEL_CALL, prompt="p", output="o"))
    (delivered,) = sink.events
    assert (delivered.prompt, delivered.output) == ("p", "o")


def test_events_without_content_pass_through_unchanged() -> None:
    sink = MemorySink()
    event = Event(kind=EventKind.ROUND_STARTED, round=1)
    EventBus([sink]).emit(event)
    assert sink.events[0] is event


def test_failing_sink_does_not_stop_other_sinks(caplog: pytest.LogCaptureFixture) -> None:
    survivor = MemorySink()
    bus = EventBus([_RaisingSink(), survivor])
    with caplog.at_level(logging.ERROR, logger="accordant_agents.events"):
        bus.emit(Event(kind=EventKind.RUN_STARTED))
    assert len(survivor.events) == 1
    assert any("failed; continuing" in r.getMessage() for r in caplog.records)


# ── Cost tracking publishes model-call events ─────────────────────────────────

PRICE = Price(input_per_million=Decimal("1"), output_per_million=Decimal("4"))


def test_model_call_event_carries_tokens_cost_and_scope() -> None:
    sink = MemorySink()
    bus = EventBus([sink])
    tracker = CostTracker(PriceTable({"fake": PRICE}))
    observe_costs(bus, tracker)
    client = tracker.track(
        "hotel",
        FakeModel("fake", usage=TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000)),
    )

    with run_scope("run-9", 2, "hotel"):
        asyncio.run(client.complete([ChatMessage(role="user", content="hi")]))

    (event,) = sink.of_kind(EventKind.MODEL_CALL)
    assert event.run_id == "run-9"
    assert event.round == 2
    assert event.agent == "hotel"
    assert event.model == "fake"
    assert (event.input_tokens, event.output_tokens) == (1_000_000, 1_000_000)
    assert event.cost == Decimal("5")
    assert event.currency == "USD"
    assert event.duration_s is not None and event.duration_s >= 0
    assert event.prompt is None  # redacted by default
    assert event.output is None


def test_model_call_outside_a_run_has_no_run_id() -> None:
    sink = MemorySink()
    tracker = CostTracker()
    observe_costs(EventBus([sink]), tracker)
    asyncio.run(tracker.track("solo", FakeModel("m")).complete([]))
    (event,) = sink.events
    assert event.run_id is None
    assert event.round is None
    assert event.cost is None  # unpriced model


def test_model_call_content_is_captured_only_on_opt_in() -> None:
    sink = MemorySink()
    tracker = CostTracker()
    observe_costs(EventBus([sink], capture_content=True), tracker)
    client = tracker.track("solo", FakeModel("m", reply="answer"))
    asyncio.run(client.complete([ChatMessage(role="user", content="question")]))
    (event,) = sink.events
    assert event.prompt == "user: question"
    assert event.output == "answer"
