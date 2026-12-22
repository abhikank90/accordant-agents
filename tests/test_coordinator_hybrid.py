"""The coordinator accepts an optional hybrid detector without changing rule-only runs."""

from __future__ import annotations

import asyncio
import functools
import json
from collections.abc import Callable, Coroutine, Mapping
from typing import Any

import pytest

from accordant_agents.coordinator import Coordinator, Mode
from accordant_agents.errors import OwnershipError
from accordant_agents.events import EventBus, EventKind, MemorySink
from accordant_agents.hybrid import HybridDetector, RuleBackedValidator, SumLimitValidator
from tests.fakes import FakeAgent, FakeModel, location_rule, take_when_messaged

BUDGET = "budget_breach"


def _sync(test: Callable[[], Coroutine[Any, Any, None]]) -> Callable[[], None]:
    @functools.wraps(test)
    def run() -> None:
        asyncio.run(test())

    return run


OVER_BUDGET: dict[str, Any] = {"cost_a": 60, "cost_b": 50, "budget": 100}


def _budget_validator() -> SumLimitValidator:
    return SumLimitValidator(BUDGET, terms=["cost_a", "cost_b"], limit="budget", agents=["writer"])


def _proposal(conflict_type: str, hypothesis: str = "over budget") -> str:
    item = {
        "conflict_type": conflict_type,
        "agents": ["writer"],
        "hypothesis": hypothesis,
        "evidence": [],
        "suggested_rule": None,
        "confidence": 0.9,
    }
    return json.dumps({"candidates": [item]})


def _writer(*, owns: tuple[str, ...] = (BUDGET,)) -> FakeAgent:
    # Lowers cost_a only after a routed conflict arrives in its inbox.
    return FakeAgent("writer", owns, respond=take_when_messaged("cost_a", lambda _: 40))


def _detector(reply: str, validators: list[Any] | None = None) -> HybridDetector:
    return HybridDetector(
        FakeModel(reply=reply),
        validators if validators is not None else [_budget_validator()],
    )


def test_hybrid_type_without_an_owner_is_rejected_at_construction() -> None:
    detector = _detector(_proposal(BUDGET))
    with pytest.raises(OwnershipError, match="budget_breach"):
        Coordinator([FakeAgent("writer")], {}, hybrid=detector)


def test_hybrid_type_owned_by_another_rule_owner_is_accepted() -> None:
    detector = _detector(_proposal(BUDGET))
    writer = FakeAgent("writer", [BUDGET])
    Coordinator([writer], {}, hybrid=detector)


@_sync
async def test_confirmed_hybrid_conflict_routes_to_owner_and_triggers_rerun() -> None:
    writer = _writer()
    coordinator = Coordinator([writer], {}, hybrid=_detector(_proposal(BUDGET)))

    result = await coordinator.run(OVER_BUDGET)

    assert result.rounds == 2
    (first_round, second_round) = result.conflicts_per_round
    assert [c.type for c in first_round] == [BUDGET]
    assert second_round == ()
    assert result.reruns_per_round == (("writer",), ("writer",))
    assert result.final_state["cost_a"] == 40
    assert result.lifecycle.converged is True

    # The owner received the routed conflict, carrying the validated fingerprint.
    routed = writer.inboxes[1][0]
    assert routed.data["fingerprint"] == first_round[0].fingerprint
    assert routed.data["evidence"] == {"limit": 100, "total": 110}


@_sync
async def test_rejected_proposals_leave_a_rule_only_run_unchanged() -> None:
    rules = {"location": [location_rule]}
    state = {"location_a": "north", "location_b": "north", "cost_a": 1, "budget": 100}

    def build(hybrid: HybridDetector | None) -> Coordinator:
        agents = [FakeAgent("planner", ["location"]), FakeAgent("writer", [BUDGET])]
        return Coordinator(agents, rules, hybrid=hybrid)

    baseline = await build(None).run(state)
    # The model proposes a budget breach, but the validator finds no breach.
    with_hybrid = await build(_detector(_proposal(BUDGET))).run(state)

    assert with_hybrid.final_state == baseline.final_state
    assert with_hybrid.conflicts_per_round == baseline.conflicts_per_round
    assert with_hybrid.reruns_per_round == baseline.reruns_per_round
    assert with_hybrid.rounds == baseline.rounds


@_sync
async def test_hybrid_confirmation_matching_a_rule_is_deduplicated() -> None:
    state = {"location_a": "north", "location_b": "south"}
    rules = {"location": [location_rule]}
    validator = RuleBackedValidator({"location": [location_rule]})
    hybrid = _detector(_proposal("location"), validators=[validator])
    planner = FakeAgent("planner", ["location"])

    result = await Coordinator([planner], rules, hybrid=hybrid).run(state)

    round_one = result.conflicts_per_round[0]
    assert len(round_one) == 1
    assert round_one[0].fingerprint == location_rule(state)[0].fingerprint


@_sync
async def test_hybrid_conflicts_are_published_with_their_source() -> None:
    sink = MemorySink()
    bus = EventBus([sink])
    coordinator = Coordinator([_writer()], {}, hybrid=_detector(_proposal(BUDGET)), bus=bus)

    await coordinator.run(OVER_BUDGET, run_id="run-1")

    detected = sink.of_kind(EventKind.CONFLICT_DETECTED)
    assert len(detected) == 1
    assert detected[0].attributes["source"] == "hybrid"
    assert detected[0].agent == "writer"
    assert detected[0].run_id == "run-1"
    assert detected[0].round == 1
    assert detected[0].constraint_type == BUDGET

    # The detector's own events share the run's id and round.
    confirmed = sink.of_kind(EventKind.CONFLICT_CONFIRMED)
    assert [e.run_id for e in confirmed] == ["run-1"]
    assert [e.round for e in confirmed] == [1]


@_sync
async def test_rule_detections_are_tagged_as_rule_sourced() -> None:
    sink = MemorySink()
    planner = FakeAgent("planner", ["location"])
    coordinator = Coordinator([planner], {"location": [location_rule]}, bus=EventBus([sink]))

    await coordinator.run({"location_a": "north", "location_b": "south"})

    detected = sink.of_kind(EventKind.CONFLICT_DETECTED)
    assert detected
    assert {e.attributes["source"] for e in detected} == {"rule"}


@_sync
async def test_no_hybrid_means_no_model_calls_and_no_hybrid_events() -> None:
    model = FakeModel(reply=_proposal(BUDGET))
    sink = MemorySink()
    coordinator = Coordinator([_writer()], {}, bus=EventBus([sink]))

    result = await coordinator.run(OVER_BUDGET)

    assert model.calls == []
    assert sink.of_kind(EventKind.CONFLICT_PROPOSED) == ()
    assert result.conflicts_per_round == ((),)


@_sync
async def test_hybrid_detection_runs_each_round_against_the_current_snapshot() -> None:
    seen: list[Mapping[str, Any]] = []
    validator = SumLimitValidator(BUDGET, terms=["cost_a"], limit="budget", agents=["writer"])

    class Recording(FakeModel):
        async def complete(self, messages: Any, **kwargs: Any) -> Any:
            seen.append(json.loads(messages[-1].content.split("\n", 1)[1]))
            return await super().complete(messages, **kwargs)

    hybrid = HybridDetector(Recording(reply=_proposal(BUDGET)), [validator])
    coordinator = Coordinator([_writer()], {}, hybrid=hybrid, mode=Mode.TARGETED)

    await coordinator.run({"cost_a": 150, "budget": 100})

    assert [state["cost_a"] for state in seen] == [150, 40]
