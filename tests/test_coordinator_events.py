"""The coordinator publishes typed events without changing its results."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

import pytest

from accordant_agents.agents import Message
from accordant_agents.conflicts import Conflict
from accordant_agents.coordinator import Coordinator, Mode, Rule, RunResult
from accordant_agents.cost import CostTracker, Price, PriceTable
from accordant_agents.events import (
    Event,
    EventBus,
    EventKind,
    MemorySink,
    observe_costs,
)
from accordant_agents.models import ChatMessage
from tests.fakes import FakeAgent, FakeModel, gap_rule, location_rule, take_when_messaged


def _owner_a() -> FakeAgent:
    return FakeAgent(
        "agent_a",
        owns=["location"],
        respond=take_when_messaged("location_a", lambda s: s["location_b"]),
    )


def _owner_b() -> FakeAgent:
    return FakeAgent(
        "agent_b",
        owns=["timing"],
        respond=take_when_messaged("gap", lambda s: 30),
    )


LOCATION_STATE: dict[str, Any] = {"location_a": "north", "location_b": "south"}


def _run(coordinator: Coordinator, state: Mapping[str, Any], **kwargs: Any) -> RunResult:
    return asyncio.run(coordinator.run(state, **kwargs))


def _with_sink(
    agents: Sequence[FakeAgent],
    rules: Mapping[str, Sequence[Rule]],
    **kwargs: Any,
) -> tuple[Coordinator, MemorySink]:
    sink = MemorySink()
    coordinator = Coordinator(list(agents), rules, bus=EventBus([sink]), **kwargs)
    return coordinator, sink


def _flag_rule(kind: str, key: str, owner: str) -> Rule:
    def rule(state: Mapping[str, Any]) -> Sequence[Conflict]:
        if state.get(key):
            return [Conflict(type=kind, agents=(owner,), evidence={"key": key})]
        return []

    return rule


# ── Targeted run: exact sequence and fields ───────────────────────────────────


def test_targeted_run_emits_the_expected_event_sequence() -> None:
    coordinator, sink = _with_sink(
        [_owner_a(), FakeAgent("agent_c")], {"location": [location_rule]}
    )
    _run(coordinator, LOCATION_STATE, run_id="run-42")

    kinds = [event.kind for event in sink.events]
    assert kinds == [
        EventKind.RUN_STARTED,
        EventKind.ROUND_STARTED,
        EventKind.AGENT_RUN,
        EventKind.AGENT_RUN,
        EventKind.RULE_CHECK,
        EventKind.CONFLICT_DETECTED,
        EventKind.LIFECYCLE_CHANGE,
        EventKind.ROUND_FINISHED,
        EventKind.MESSAGE_ROUTED,
        EventKind.RERUN,
        EventKind.ROUND_STARTED,
        EventKind.AGENT_RUN,
        EventKind.RULE_CHECK,
        EventKind.LIFECYCLE_CHANGE,
        EventKind.ROUND_FINISHED,
        EventKind.RUN_FINISHED,
    ]
    assert {event.run_id for event in sink.events} == {"run-42"}


def test_events_carry_round_agent_constraint_fingerprint_and_duration() -> None:
    coordinator, sink = _with_sink(
        [_owner_a(), FakeAgent("agent_c")], {"location": [location_rule]}
    )
    result = _run(coordinator, LOCATION_STATE, run_id="run-7")
    fingerprint = result.conflicts_per_round[0][0].fingerprint

    rule_check, _ = sink.of_kind(EventKind.RULE_CHECK)
    assert rule_check.round == 1
    assert rule_check.constraint_type == "location"
    assert rule_check.duration_s is not None and rule_check.duration_s >= 0
    assert rule_check.attributes == {"conflicts": 1}

    (detected,) = sink.of_kind(EventKind.CONFLICT_DETECTED)
    assert detected.agent == "agent_a"
    assert detected.fingerprint == fingerprint
    assert detected.attributes["agents"] == ["agent_a", "agent_c"]

    (routed,) = sink.of_kind(EventKind.MESSAGE_ROUTED)
    assert routed.agent == "agent_a"
    assert routed.fingerprint == fingerprint
    assert routed.attributes == {"message_type": "conflict"}

    (rerun,) = sink.of_kind(EventKind.RERUN)
    assert (rerun.agent, rerun.round) == ("agent_a", 2)
    assert rerun.attributes == {"reason": "targeted"}

    agent_runs = sink.of_kind(EventKind.AGENT_RUN)
    assert {(e.round, e.agent) for e in agent_runs} == {
        (1, "agent_a"),
        (1, "agent_c"),
        (2, "agent_a"),
    }
    assert all(e.attributes == {"status": "ok"} for e in agent_runs)
    assert all(e.duration_s is not None for e in agent_runs)


def test_lifecycle_changes_report_new_then_resolved() -> None:
    coordinator, sink = _with_sink([_owner_a()], {"location": [location_rule]})
    result = _run(coordinator, LOCATION_STATE)
    fingerprint = result.conflicts_per_round[0][0].fingerprint

    changes = sink.of_kind(EventKind.LIFECYCLE_CHANGE)
    assert [(e.attributes["status"], e.round) for e in changes] == [("new", 1), ("resolved", 2)]
    assert all(e.fingerprint == fingerprint for e in changes)
    assert all(e.constraint_type == "location" for e in changes)


def test_round_and_run_finish_events_carry_outcome() -> None:
    coordinator, sink = _with_sink([_owner_a()], {"location": [location_rule]})
    _run(coordinator, LOCATION_STATE)

    finished_rounds = sink.of_kind(EventKind.ROUND_FINISHED)
    assert [e.attributes["conflicts"] for e in finished_rounds] == [1, 0]
    (run_finished,) = sink.of_kind(EventKind.RUN_FINISHED)
    assert run_finished.round == 2
    assert run_finished.attributes == {"converged": True}
    assert run_finished.duration_s is not None


def test_run_started_records_mode_and_budget() -> None:
    coordinator, sink = _with_sink(
        [_owner_a()], {"location": [location_rule]}, mode=Mode.BROADCAST, max_rounds=2
    )
    _run(coordinator, LOCATION_STATE)
    (started,) = sink.of_kind(EventKind.RUN_STARTED)
    assert started.attributes == {"mode": "broadcast", "max_rounds": 2}


# ── Run identity ──────────────────────────────────────────────────────────────


def test_run_id_is_random_hex_when_not_supplied() -> None:
    coordinator, sink = _with_sink([_owner_a()], {"location": [location_rule]})
    _run(coordinator, LOCATION_STATE)
    run_ids = {event.run_id for event in sink.events}
    assert len(run_ids) == 1
    (run_id,) = run_ids
    assert run_id is not None and re.fullmatch(r"[0-9a-f]{32}", run_id)


def test_each_run_gets_its_own_run_id() -> None:
    coordinator, sink = _with_sink([_owner_a()], {"location": [location_rule]})
    _run(coordinator, LOCATION_STATE)
    _run(coordinator, LOCATION_STATE)
    run_ids = {event.run_id for event in sink.events}
    assert len(run_ids) == 2


# ── Modes, escape hatch, and rerun reasons ────────────────────────────────────


def test_escape_hatch_event_and_rerun_reason() -> None:
    agents = [
        FakeAgent(f"a{i}", owns=[f"t{i}"], respond=take_when_messaged(f"k{i}", lambda s: False))
        for i in (1, 2, 3)
    ]
    bystander = FakeAgent("bystander")
    rules: dict[str, Sequence[Rule]] = {
        f"t{i}": [_flag_rule(f"t{i}", f"k{i}", f"a{i}")] for i in (1, 2, 3)
    }
    coordinator, sink = _with_sink([*agents, bystander], rules)
    _run(coordinator, {"k1": True, "k2": True, "k3": True})

    (hatch,) = sink.of_kind(EventKind.ESCAPE_HATCH)
    assert hatch.round == 2
    assert hatch.attributes == {"flagged_agents": 3, "threshold": 3}

    reruns = sink.of_kind(EventKind.RERUN)
    assert {e.agent for e in reruns} == {"a1", "a2", "a3", "bystander"}
    assert {e.attributes["reason"] for e in reruns} == {"escape_hatch"}


def test_targeted_run_below_threshold_emits_no_escape_hatch() -> None:
    coordinator, sink = _with_sink([_owner_a()], {"location": [location_rule]})
    _run(coordinator, LOCATION_STATE)
    assert sink.of_kind(EventKind.ESCAPE_HATCH) == ()


def test_full_rerun_routes_to_all_and_reports_full_rerun() -> None:
    coordinator, sink = _with_sink(
        [_owner_a(), _owner_b(), FakeAgent("agent_c")],
        {"location": [location_rule], "timing": [gap_rule]},
        mode=Mode.FULL_RERUN,
    )
    _run(coordinator, {**LOCATION_STATE, "gap": 90})

    routed = sink.of_kind(EventKind.MESSAGE_ROUTED)
    assert [e.agent for e in routed] == ["all", "all"]
    assert {e.constraint_type for e in routed} == {"location", "timing"}

    reruns = sink.of_kind(EventKind.RERUN)
    assert {e.agent for e in reruns} == {"agent_a", "agent_b", "agent_c"}
    assert {e.attributes["reason"] for e in reruns} == {"full_rerun"}


def test_broadcast_routes_one_critique_and_reports_broadcast() -> None:
    coordinator, sink = _with_sink(
        [_owner_a(), _owner_b()],
        {"location": [location_rule], "timing": [gap_rule]},
        mode=Mode.BROADCAST,
    )
    _run(coordinator, {**LOCATION_STATE, "gap": 90})

    (routed,) = sink.of_kind(EventKind.MESSAGE_ROUTED)
    assert routed.agent == "all"
    assert routed.attributes == {"message_type": "critique", "conflicts": 2}
    assert {e.attributes["reason"] for e in sink.of_kind(EventKind.RERUN)} == {"broadcast"}


# ── Agent failures ────────────────────────────────────────────────────────────


def test_failing_agent_is_reported_as_error_and_the_error_propagates() -> None:
    def explode(state: Mapping[str, Any], inbox: Sequence[Message]) -> Any:
        raise RuntimeError("agent failed")

    coordinator, sink = _with_sink([FakeAgent("broken", respond=explode)], {})
    with pytest.raises(RuntimeError, match="agent failed"):
        _run(coordinator, {})

    (agent_run,) = sink.of_kind(EventKind.AGENT_RUN)
    assert agent_run.agent == "broken"
    assert agent_run.attributes == {"status": "error"}
    (run_finished,) = sink.of_kind(EventKind.RUN_FINISHED)
    assert run_finished.attributes == {"status": "error"}
    assert run_finished.run_id == agent_run.run_id


# ── Observability never changes results ───────────────────────────────────────


class _BrokenSink:
    def handle(self, event: Event) -> None:
        raise RuntimeError("sink down")


def test_results_are_identical_with_and_without_observation() -> None:
    def build(bus: EventBus | None) -> Coordinator:
        return Coordinator(
            [_owner_a(), _owner_b(), FakeAgent("agent_c")],
            {"location": [location_rule], "timing": [gap_rule]},
            bus=bus,
        )

    state = {**LOCATION_STATE, "gap": 90}
    silent = _run(build(EventBus([MemorySink()])), state, run_id="same")
    noisy = _run(
        build(EventBus([_BrokenSink(), MemorySink()], capture_content=True)), state, run_id="same"
    )
    assert silent == noisy


def test_default_bus_is_json_logging_and_exposed() -> None:
    coordinator = Coordinator([_owner_a()], {"location": [location_rule]})
    assert len(coordinator.bus.sinks) == 1


# ── Model calls inside a coordinated run ──────────────────────────────────────


class _ModelAgent:
    """An agent that calls a tracked model during its run."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self.name = "writer"
        self.owns: set[str] = set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        await self._client.complete([ChatMessage(role="user", content="draft")])
        return {"drafted": True}


def test_model_call_inside_a_run_is_attributed_to_run_round_and_agent() -> None:
    sink = MemorySink()
    bus = EventBus([sink])
    free = Price(input_per_million=Decimal("0"), output_per_million=Decimal("0"))
    prices = PriceTable({"fake": free})
    tracker = CostTracker(prices)
    observe_costs(bus, tracker)
    client = tracker.track("writer", FakeModel("fake"))

    coordinator = Coordinator([_ModelAgent(client)], {}, bus=bus)
    _run(coordinator, {}, run_id="run-model")

    (call,) = sink.of_kind(EventKind.MODEL_CALL)
    assert call.run_id == "run-model"
    assert call.round == 1
    assert call.agent == "writer"
    assert call.model == "fake"
    assert (call.input_tokens, call.output_tokens) == (1, 1)
    assert call.prompt is None
    assert call.output is None
