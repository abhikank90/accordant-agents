"""Video production example: rules, model-driven agents, and an end-to-end run with fakes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from examples._shared import ModelReplyError, ScriptedModel, scripted_registry
from examples.video_production import (
    LOCATION_BUDGET,
    SCRIPT_DRIFT,
    SHOOT_DAY,
    plan_production,
)
from examples.video_production.agents import BudgetAgent, ScriptAgent, ShotListAgent
from examples.video_production.domain import (
    effective_scenes,
    location_budget_rule,
    script_drift_rule,
    shoot_day_rule,
)
from examples.video_production.offline import (
    DEMO_ALLOWANCE_USD,
    DEMO_BRIEF,
    DEMO_FEES_USD,
    offline_registry,
)

from accordant_agents import CoordinationError, Message, ModelRegistry, UnknownModelError

T = TypeVar("T")

SCRIPT = {
    "scenes": [
        {"id": "a", "location": "harbour", "shoot_minutes": 320},
        {"id": "b", "location": "studio", "shoot_minutes": 240},
    ]
}


def _run(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def _msg(kind: str, agents: list[str]) -> Message:
    return Message(
        from_agent="coordinator",
        to_agent="x",
        message_type="conflict",
        data={"type": kind, "agents": agents},
        round=2,
    )


def _state(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "script": SCRIPT,
        "location_fees_usd": DEMO_FEES_USD,
        "location_allowance_usd": 500.0,
        "max_day_minutes": 600,
    }
    base.update(extra)
    return base


def _shots(*planned: tuple[str, int, int, int]) -> list[dict[str, Any]]:
    """(scene id, day, minutes, revision) tuples as shot dicts."""
    return [
        {"scene_id": s, "day": d, "minutes": m, "based_on_revision": r} for s, d, m, r in planned
    ]


# ── Rules ─────────────────────────────────────────────────────────────────────


def test_location_rule_flags_a_fee_above_the_allowance() -> None:
    conflicts = location_budget_rule(_state())
    assert [c.agents for c in conflicts] == [("a",)]
    assert conflicts[0].type == LOCATION_BUDGET
    assert conflicts[0].evidence == {
        "location": "harbour",
        "fee_usd": 1200.0,
        "allowance_usd": 500.0,
    }


def test_location_rule_uses_the_override_location() -> None:
    assert location_budget_rule(_state(location_overrides={"a": "rooftop"})) == []


def test_location_rule_ignores_locations_without_a_fee() -> None:
    assert location_budget_rule(_state(location_fees_usd={})) == []


def test_day_rule_flags_a_day_over_the_limit() -> None:
    shots = _shots(("a", 1, 400, 0), ("b", 1, 300, 0), ("c", 2, 200, 0))
    (conflict,) = shoot_day_rule(_state(shots=shots))
    assert conflict.type == SHOOT_DAY
    assert conflict.evidence == {"day": 1, "minutes": 700, "limit_minutes": 600}


def test_day_rule_accepts_a_day_at_the_limit() -> None:
    assert shoot_day_rule(_state(shots=_shots(("a", 1, 300, 0), ("b", 1, 300, 0)))) == []


def test_day_rule_uses_the_limit_from_state() -> None:
    shots = _shots(("a", 1, 300, 0), ("b", 1, 300, 0))
    assert (
        shoot_day_rule(_state(shots=shots, max_day_minutes=500))[0].evidence["limit_minutes"] == 500
    )


def test_drift_rule_flags_shots_planned_before_a_script_change() -> None:
    state = _state(
        location_overrides={"a": "rooftop"}, shots=_shots(("a", 1, 320, 0), ("b", 1, 240, 0))
    )
    conflicts = script_drift_rule(state)
    assert [c.agents for c in conflicts] == [("a",)]
    assert conflicts[0].type == SCRIPT_DRIFT


def test_drift_rule_flags_a_scene_with_no_shots() -> None:
    conflicts = script_drift_rule(_state(shots=_shots(("a", 1, 320, 0))))
    assert [c.agents for c in conflicts] == [("b",)]


def test_drift_rule_is_quiet_when_shots_match_the_script() -> None:
    state = _state(
        location_overrides={"a": "rooftop"}, shots=_shots(("a", 1, 320, 1), ("b", 1, 240, 0))
    )
    assert script_drift_rule(state) == []


def test_effective_scenes_carry_revisions() -> None:
    scenes = effective_scenes(_state(location_overrides={"a": "rooftop"}))
    assert [(s["id"], s["location"], s["revision"]) for s in scenes] == [
        ("a", "rooftop", 1),
        ("b", "studio", 0),
    ]


# ── Agents and model calls through the registry ──────────────────────────────


def test_script_agent_drafts_once() -> None:
    reply = json.dumps(SCRIPT)
    registry = scripted_registry({"script": lambda s, p: reply})
    agent = ScriptAgent(registry)
    state = {"brief": "b", "location_fees_usd": DEMO_FEES_USD}

    update = _run(agent.run(state, []))
    assert update == {"script": SCRIPT}
    assert _run(agent.run({**state, **update}, [])) == {}


def test_script_agent_rejects_a_scene_without_a_location() -> None:
    bad = json.dumps({"scenes": [{"id": "a", "shoot_minutes": 10}]})
    agent = ScriptAgent(scripted_registry({"script": lambda s, p: bad}))
    with pytest.raises(ModelReplyError):
        _run(agent.run({"brief": "b", "location_fees_usd": {}}, []))


def test_budget_agent_applies_overrides_only_when_routed() -> None:
    reply = json.dumps({"overrides": {"a": "rooftop"}})
    registry = scripted_registry({"budget": lambda s, p: reply})
    agent = BudgetAgent(registry)

    assert _run(agent.run(_state(), [])) == {}
    update = _run(agent.run(_state(), [_msg(LOCATION_BUDGET, ["a"])]))
    assert update == {"location_overrides": {"a": "rooftop"}}
    assert agent.owns == {LOCATION_BUDGET}


def test_budget_agent_rejects_a_location_with_no_fee() -> None:
    reply = json.dumps({"overrides": {"a": "helipad"}})
    agent = BudgetAgent(scripted_registry({"budget": lambda s, p: reply}))
    with pytest.raises(ModelReplyError, match="helipad"):
        _run(agent.run(_state(), [_msg(LOCATION_BUDGET, ["a"])]))


def test_shot_agent_stamps_the_script_revision_it_planned_from() -> None:
    reply = json.dumps({"days": {"a": 1, "b": 2}})
    agent = ShotListAgent(scripted_registry({"shots": lambda s, p: reply}))
    state = _state(location_overrides={"a": "rooftop"})

    update = _run(agent.run(state, []))
    assert update["shots"] == [
        {"scene_id": "a", "day": 1, "minutes": 320, "based_on_revision": 1},
        {"scene_id": "b", "day": 2, "minutes": 240, "based_on_revision": 0},
    ]


def test_shot_agent_rejects_a_plan_that_leaves_a_scene_out() -> None:
    agent = ShotListAgent(scripted_registry({"shots": lambda s, p: json.dumps({"days": {"a": 1}})}))
    with pytest.raises(ModelReplyError, match="unscheduled"):
        _run(agent.run(_state(), []))


def test_shot_agent_is_idle_without_a_routed_conflict_once_planned() -> None:
    agent = ShotListAgent(scripted_registry({}))
    assert _run(agent.run(_state(shots=_shots(("a", 1, 1, 0))), [])) == {}
    assert agent.owns == {SCRIPT_DRIFT, SHOOT_DAY}


def test_unregistered_model_is_rejected() -> None:
    with pytest.raises(UnknownModelError):
        _run(ShotListAgent(ModelRegistry()).run(_state(), []))


def test_missing_model_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = scripted_registry({})
    monkeypatch.setattr(registry, "for_agent", lambda agent: None)
    with pytest.raises(CoordinationError, match="no model"):
        _run(ScriptAgent(registry).run({"brief": "b", "location_fees_usd": {}}, []))


# ── End to end with fake models ───────────────────────────────────────────────


def test_end_to_end_converges_through_budget_and_shot_revisions() -> None:
    registry = offline_registry()
    result = _run(
        plan_production(
            DEMO_BRIEF,
            registry=registry,
            location_fees_usd=DEMO_FEES_USD,
            location_allowance_usd=DEMO_ALLOWANCE_USD,
        )
    )

    assert result.converged is True
    assert result.rounds == 3
    assert result.location_overrides == {"opening": "rooftop", "finale": "rooftop"}
    days = {shot["scene_id"]: shot["day"] for shot in result.shots}
    assert days == {"opening": 1, "chase": 1, "finale": 2}
    assert all(
        shot["based_on_revision"] == (1 if shot["scene_id"] != "chase" else 0)
        for shot in result.shots
    )
    assert result.conflict_types_per_round == (
        tuple(sorted([LOCATION_BUDGET, LOCATION_BUDGET, SHOOT_DAY])),
        tuple(sorted([SCRIPT_DRIFT, SCRIPT_DRIFT])),
        (),
    )


def test_end_to_end_calls_every_agent_model_through_the_registry() -> None:
    registry = offline_registry()
    _run(
        plan_production(
            DEMO_BRIEF,
            registry=registry,
            location_fees_usd=DEMO_FEES_USD,
            location_allowance_usd=DEMO_ALLOWANCE_USD,
        )
    )
    for name in ("script", "budget", "shots"):
        model = registry.get(name)
        assert isinstance(model, ScriptedModel)
        assert model.calls, f"{name} was never called"
