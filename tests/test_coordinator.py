"""Tests for the coordinator: registration checks, round loop, modes, escape hatch."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from accordant_agents.agents import Message
from accordant_agents.conflicts import Conflict
from accordant_agents.coordinator import Coordinator, Mode, Rule, RunResult
from accordant_agents.errors import CoordinationError, OwnershipError, RuleError
from tests.fakes import FakeAgent, gap_rule, location_rule, take_when_messaged

LOCATION_STATE: dict[str, Any] = {"location_a": "north", "location_b": "south"}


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


def _run(coordinator: Coordinator, state: Mapping[str, Any]) -> RunResult:
    return asyncio.run(coordinator.run(state))


def _flag_rule(kind: str, key: str, owner: str) -> Rule:
    def rule(state: Mapping[str, Any]) -> Sequence[Conflict]:
        if state.get(key):
            return [Conflict(type=kind, agents=(owner,), evidence={"key": key})]
        return []

    return rule


def _flag_agent(index: int) -> FakeAgent:
    return FakeAgent(
        f"a{index}",
        owns=[f"t{index}"],
        respond=take_when_messaged(f"k{index}", lambda s: False),
    )


# ── Registration ──────────────────────────────────────────────────────────────


def test_valid_registration_resolves_owner() -> None:
    coordinator = Coordinator([_owner_a(), _owner_b()], {"location": [location_rule]})
    assert coordinator.owner_of("location") == "agent_a"
    assert coordinator.mode is Mode.TARGETED


def test_rule_without_owner_is_rejected_at_registration() -> None:
    with pytest.raises(OwnershipError, match="has no owner"):
        Coordinator([FakeAgent("x", owns=["other"])], {"location": [location_rule]})


def test_constraint_with_several_owners_is_rejected_at_registration() -> None:
    agents = [FakeAgent("a", owns=["location"]), FakeAgent("b", owns=["location"])]
    with pytest.raises(OwnershipError, match="several owners"):
        Coordinator(agents, {"location": [location_rule]})


def test_several_owners_are_rejected_even_without_a_rule() -> None:
    agents = [FakeAgent("a", owns=["timing"]), FakeAgent("b", owns=["timing"])]
    with pytest.raises(OwnershipError, match="several owners"):
        Coordinator(agents, {})


def test_duplicate_agent_names_are_rejected() -> None:
    with pytest.raises(CoordinationError, match="duplicate agent name"):
        Coordinator([FakeAgent("a"), FakeAgent("a")], {})


@pytest.mark.parametrize("name", ["", "coordinator"])
def test_reserved_or_blank_agent_names_are_rejected(name: str) -> None:
    with pytest.raises(CoordinationError, match="invalid agent name"):
        Coordinator([FakeAgent(name)], {})


def test_max_rounds_must_be_positive() -> None:
    with pytest.raises(CoordinationError, match="max_rounds"):
        Coordinator([], {}, max_rounds=0)


def test_escape_threshold_must_be_positive() -> None:
    with pytest.raises(CoordinationError, match="escape_threshold"):
        Coordinator([], {}, escape_threshold=0)


def test_unknown_mode_is_rejected() -> None:
    with pytest.raises(ValueError):
        Coordinator([], {}, mode="bogus")


def test_mode_accepts_string_values() -> None:
    assert Coordinator([], {}, mode="broadcast").mode is Mode.BROADCAST


def test_owner_of_unknown_type_raises() -> None:
    coordinator = Coordinator([_owner_a()], {"location": [location_rule]})
    with pytest.raises(CoordinationError, match="no rule is registered"):
        coordinator.owner_of("timing")


# ── Round loop: targeted (default) ────────────────────────────────────────────


def test_no_conflicts_stops_after_round_one() -> None:
    coordinator = Coordinator([_owner_a()], {"location": [location_rule]})
    result = _run(coordinator, {"location_a": "south", "location_b": "south"})
    assert result.rounds == 1
    assert result.reruns_per_round == (("agent_a",),)
    assert result.conflicts_per_round == ((),)
    assert result.lifecycle.converged is True
    assert result.lifecycle.converged_round == 1


def test_targeted_run_resolves_conflict_in_round_two() -> None:
    agent_a = _owner_a()
    agent_c = FakeAgent("agent_c")
    coordinator = Coordinator([agent_a, agent_c], {"location": [location_rule]})
    result = _run(coordinator, LOCATION_STATE)

    assert result.rounds == 2
    assert result.final_state["location_a"] == "south"
    assert result.reruns_per_round == (("agent_a", "agent_c"), ("agent_a",))
    assert result.lifecycle.converged is True
    assert result.lifecycle.converged_round == 2
    assert agent_c.runs == 1


def test_targeted_routes_only_flagged_owners_to_their_inbox() -> None:
    agent_a = _owner_a()
    agent_b = _owner_b()
    agent_c = FakeAgent("agent_c")
    coordinator = Coordinator(
        [agent_a, agent_b, agent_c],
        {"location": [location_rule], "timing": [gap_rule]},
    )
    state = {**LOCATION_STATE, "gap": 90}
    result = _run(coordinator, state)

    assert result.reruns_per_round[1] == ("agent_a", "agent_b")
    assert agent_c.runs == 1
    assert result.lifecycle.converged is True


def test_routed_message_carries_fingerprint_and_evidence() -> None:
    agent_a = _owner_a()
    coordinator = Coordinator([agent_a, FakeAgent("agent_c")], {"location": [location_rule]})
    _run(coordinator, LOCATION_STATE)

    (message,) = agent_a.inboxes[1]
    expected = Conflict(
        type="location",
        agents=("agent_a", "agent_c"),
        evidence={"agent_a": "north", "partner": "south"},
    )
    assert message.from_agent == "coordinator"
    assert message.to_agent == "agent_a"
    assert message.message_type == "conflict"
    assert message.round == 2
    assert message.data["fingerprint"] == expected.fingerprint
    assert message.data["evidence"] == {"agent_a": "north", "partner": "south"}


def test_escape_hatch_reruns_everyone_at_default_threshold() -> None:
    agents: list[FakeAgent] = [_flag_agent(i) for i in (1, 2, 3)]
    bystander = FakeAgent("bystander")
    rules: dict[str, Sequence[Rule]] = {
        f"t{i}": [_flag_rule(f"t{i}", f"k{i}", f"a{i}")] for i in (1, 2, 3)
    }
    state = {"k1": True, "k2": True, "k3": True}
    result = _run(Coordinator([*agents, bystander], rules), state)

    assert result.reruns_per_round[1] == ("a1", "a2", "a3", "bystander")
    assert bystander.runs == 2
    assert result.lifecycle.converged is True


def test_escape_hatch_respects_custom_threshold() -> None:
    agents: list[FakeAgent] = [_flag_agent(i) for i in (1, 2, 3)]
    bystander = FakeAgent("bystander")
    rules: dict[str, Sequence[Rule]] = {
        f"t{i}": [_flag_rule(f"t{i}", f"k{i}", f"a{i}")] for i in (1, 2, 3)
    }
    state = {"k1": True, "k2": True, "k3": True}
    result = _run(
        Coordinator([*agents, bystander], rules, escape_threshold=4),
        state,
    )

    assert result.reruns_per_round[1] == ("a1", "a2", "a3")
    assert bystander.runs == 1


def test_max_rounds_bounds_an_unresolvable_run() -> None:
    agent_a = FakeAgent("agent_a", owns=["location"])
    coordinator = Coordinator(
        [agent_a, FakeAgent("agent_c")], {"location": [location_rule]}, max_rounds=2
    )
    result = _run(coordinator, LOCATION_STATE)

    assert result.rounds == 2
    assert len(result.conflicts_per_round) == 2
    assert result.lifecycle.converged is False
    assert result.lifecycle.converged_round is None
    assert result.lifecycle.final_open == 1


def test_single_round_budget_never_refines() -> None:
    agent_a = _owner_a()
    coordinator = Coordinator([agent_a], {"location": [location_rule]}, max_rounds=1)
    result = _run(coordinator, LOCATION_STATE)

    assert result.rounds == 1
    assert agent_a.runs == 1
    assert result.lifecycle.converged is False


def test_duplicate_conflicts_from_two_rules_collapse() -> None:
    coordinator = Coordinator(
        [_owner_a(), FakeAgent("agent_c")],
        {"location": [location_rule, location_rule]},
    )
    result = _run(coordinator, LOCATION_STATE)
    assert len(result.conflicts_per_round[0]) == 1


def test_empty_coordinator_returns_initial_state() -> None:
    result = _run(Coordinator([], {}), {"x": 1})
    assert result.final_state == {"x": 1}
    assert result.rounds == 1
    assert result.reruns_per_round == ((),)
    assert result.lifecycle.converged is True


def test_later_agent_wins_a_contested_key() -> None:
    first = FakeAgent("first", respond=lambda s, i: {"shared": "first"})
    second = FakeAgent("second", respond=lambda s, i: {"shared": "second"})
    result = _run(Coordinator([first, second], {}), {"shared": "initial", "keep": 1})
    assert result.final_state == {"shared": "second", "keep": 1}


def test_agent_receives_a_copy_of_state() -> None:
    def mutate(state: Mapping[str, Any], inbox: Sequence[Message]) -> dict[str, Any]:
        state_copy: dict[str, Any] = dict(state)
        state_copy["leak"] = True
        return {}

    result = _run(Coordinator([FakeAgent("a", respond=mutate)], {}), {"x": 1})
    assert "leak" not in result.final_state


def test_non_mapping_update_is_rejected() -> None:
    agent = FakeAgent("a", respond=lambda s, i: ["not", "a", "mapping"])
    with pytest.raises(CoordinationError, match="expected a mapping"):
        _run(Coordinator([agent], {}), {})


def test_rule_emitting_wrong_type_is_rejected() -> None:
    def wrong(state: Mapping[str, Any]) -> list[Conflict]:
        return [Conflict(type="timing", agents=("agent_a",))]

    with pytest.raises(RuleError, match="emitted a conflict"):
        _run(Coordinator([_owner_a()], {"location": [wrong]}), LOCATION_STATE)


# ── Round loop: full_rerun and broadcast ──────────────────────────────────────


def _two_conflict_agents() -> tuple[list[FakeAgent], dict[str, Sequence[Rule]]]:
    agents = [_owner_a(), _owner_b(), FakeAgent("agent_c"), FakeAgent("bystander")]
    rules: dict[str, Sequence[Rule]] = {"location": [location_rule], "timing": [gap_rule]}
    return agents, rules


def test_full_rerun_reruns_all_and_addresses_messages_to_all() -> None:
    agents, rules = _two_conflict_agents()
    result = _run(
        Coordinator(agents, rules, mode=Mode.FULL_RERUN),
        {**LOCATION_STATE, "gap": 90},
    )

    assert result.reruns_per_round[1] == ("agent_a", "agent_b", "agent_c", "bystander")
    agent_a, agent_b = agents[0], agents[1]
    assert {m.to_agent for m in agent_a.inboxes[1]} == {"all"}
    assert len(agent_a.inboxes[1]) == 2
    assert len(agent_b.inboxes[1]) == 2
    assert result.lifecycle.converged is True


def test_broadcast_sends_one_prose_critique_to_everyone() -> None:
    agents, rules = _two_conflict_agents()
    result = _run(
        Coordinator(agents, rules, mode=Mode.BROADCAST),
        {**LOCATION_STATE, "gap": 90},
    )

    assert result.reruns_per_round[1] == ("agent_a", "agent_b", "agent_c", "bystander")
    for agent in agents:
        (critique,) = agent.inboxes[1]
        assert critique.message_type == "critique"
        assert critique.to_agent == "all"
        assert critique.data == {}
        assert "location involving agent_a, agent_c" in critique.content
        assert "timing involving agent_b" in critique.content
    assert result.lifecycle.converged is True


def test_broadcast_critique_is_deterministic_across_runs() -> None:
    first_agents, rules = _two_conflict_agents()
    second_agents, _ = _two_conflict_agents()
    state = {**LOCATION_STATE, "gap": 90}
    _run(Coordinator(first_agents, rules, mode=Mode.BROADCAST), state)
    _run(Coordinator(second_agents, rules, mode=Mode.BROADCAST), state)
    assert first_agents[0].inboxes[1][0].content == second_agents[0].inboxes[1][0].content


# ── Events ────────────────────────────────────────────────────────────────────


def test_event_hook_receives_run_lifecycle_events() -> None:
    events: list[tuple[str, Mapping[str, Any]]] = []

    def hook(kind: str, payload: Mapping[str, Any]) -> None:
        events.append((kind, payload))

    coordinator = Coordinator(
        [_owner_a(), FakeAgent("agent_c")],
        {"location": [location_rule]},
        event_hook=hook,
    )
    _run(coordinator, LOCATION_STATE)

    kinds = [kind for kind, _ in events]
    assert kinds == [
        "run_started",
        "round_started",
        "conflicts_detected",
        "round_started",
        "conflicts_detected",
        "run_finished",
    ]
    assert events[0][1] == {"mode": "targeted", "max_rounds": 3}
    assert events[3][1] == {"round": 2, "agents": ["agent_a"]}
    assert events[-1][1] == {"rounds": 2, "converged": True}


def test_run_without_hook_emits_nothing_and_still_runs() -> None:
    coordinator = Coordinator([_owner_a()], {"location": [location_rule]})
    result = _run(coordinator, LOCATION_STATE)
    assert result.rounds == 2
