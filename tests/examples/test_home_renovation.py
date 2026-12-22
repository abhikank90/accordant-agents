"""Home renovation example: rules, model-driven agents, and an end-to-end run with fakes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from examples._shared import ModelReplyError, ScriptedModel, scripted_registry
from examples.home_renovation import (
    BUILDING_CODE,
    MATERIALS_BUDGET,
    MIN_CLEARANCE_M,
    TRADE_SEQUENCE,
    plan_renovation,
)
from examples.home_renovation.agents import CostAgent, DesignAgent, SchedulerAgent
from examples.home_renovation.domain import (
    DesignOut,
    code_rule,
    materials_rule,
    materials_total,
    sequence_rule,
)
from examples.home_renovation.offline import DEMO_BRIEF, DEMO_BUDGET_USD, offline_registry

from accordant_agents import CoordinationError, Message, ModelRegistry, UnknownModelError

T = TypeVar("T")

DESIGN = {
    "elements": [{"name": "island", "clearance_m": 0.95}],
    "tasks": [
        {"id": "plumbing", "trade": "plumber", "depends_on": [], "duration_days": 2},
        {"id": "tiling", "trade": "tiler", "depends_on": ["plumbing"], "duration_days": 3},
    ],
    "materials": [
        {"item": "tiles", "cost_usd": 2400, "budget_option_usd": 1200},
        {"item": "fixtures", "cost_usd": 900, "budget_option_usd": None},
    ],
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
    base: dict[str, Any] = {"design": DESIGN, "materials_budget_usd": 5000.0}
    base.update(extra)
    return base


# ── Rules ─────────────────────────────────────────────────────────────────────


def test_code_rule_flags_a_passage_below_the_minimum() -> None:
    state = _state(design={**DESIGN, "elements": [{"name": "island", "clearance_m": 0.75}]})
    (conflict,) = code_rule(state)
    assert conflict.type == BUILDING_CODE
    assert conflict.evidence == {"clearance_m": 0.75, "minimum_m": MIN_CLEARANCE_M}


def test_code_rule_accepts_a_passage_at_the_minimum() -> None:
    state = _state(design={**DESIGN, "elements": [{"name": "island", "clearance_m": 0.9}]})
    assert code_rule(state) == []


def test_sequence_rule_flags_the_tiler_booked_before_the_plumber_is_done() -> None:
    (conflict,) = sequence_rule(_state(bookings={"plumbing": 3, "tiling": 1}))
    assert conflict.type == TRADE_SEQUENCE
    assert conflict.agents == ("tiling", "plumbing")
    assert conflict.evidence == {"starts_day": 1, "earliest_day": 5}


def test_sequence_rule_accepts_a_tiler_starting_when_the_plumber_finishes() -> None:
    assert sequence_rule(_state(bookings={"plumbing": 0, "tiling": 2})) == []


def test_sequence_rule_waits_for_both_bookings() -> None:
    assert sequence_rule(_state(bookings={"tiling": 0})) == []
    assert sequence_rule(_state()) == []


def test_materials_total_uses_budget_options_where_chosen() -> None:
    state = _state(material_choices={"tiles": "budget"})
    assert materials_total(state) == 2100.0
    assert materials_total(_state(material_choices={"fixtures": "budget"})) == 3300.0


def test_materials_rule_flags_a_total_over_budget() -> None:
    (conflict,) = materials_rule(_state(materials_budget_usd=2000.0))
    assert conflict.type == MATERIALS_BUDGET
    assert conflict.evidence == {"total_usd": 3300.0, "budget_usd": 2000.0}


def test_materials_rule_accepts_a_total_at_budget() -> None:
    assert materials_rule(_state(materials_budget_usd=3300.0)) == []


def test_materials_rule_waits_for_a_design() -> None:
    assert materials_rule({"materials_budget_usd": 1.0}) == []


def test_design_check_rejects_unknown_and_self_dependencies() -> None:
    from examples.home_renovation.domain import check_design
    from pydantic import ValidationError

    unknown = DesignOut.model_validate(
        {**DESIGN, "tasks": [{"id": "a", "trade": "t", "depends_on": ["zzz"], "duration_days": 1}]}
    )
    with pytest.raises(ValueError, match="zzz"):
        check_design(unknown)

    selfish = DesignOut.model_validate(
        {**DESIGN, "tasks": [{"id": "a", "trade": "t", "depends_on": ["a"], "duration_days": 1}]}
    )
    with pytest.raises(ValueError, match="itself"):
        check_design(selfish)

    with pytest.raises(ValidationError):
        DesignOut.model_validate({**DESIGN, "tasks": []})


# ── Agents and model calls through the registry ──────────────────────────────


def test_design_agent_drafts_once_and_revises_only_when_routed() -> None:
    reply = json.dumps(DESIGN)
    registry = scripted_registry({"design": lambda s, p: reply})
    agent = DesignAgent(registry)
    state = {"brief": DEMO_BRIEF, "materials_budget_usd": 5000.0}

    drafted = _run(agent.run(state, []))
    assert drafted["design"]["tasks"][1]["id"] == "tiling"
    assert _run(agent.run({**state, **drafted}, [])) == {}
    revised = _run(agent.run({**state, **drafted}, [_msg(BUILDING_CODE, ["island"])]))
    assert revised["design"] == drafted["design"]
    assert agent.owns == {BUILDING_CODE}


def test_design_agent_rejects_a_design_with_a_bad_dependency() -> None:
    bad = json.dumps(
        {**DESIGN, "tasks": [{"id": "a", "trade": "t", "depends_on": ["nope"], "duration_days": 1}]}
    )
    agent = DesignAgent(scripted_registry({"design": lambda s, p: bad}))
    with pytest.raises(ValueError, match="nope"):
        _run(agent.run({"brief": "b", "materials_budget_usd": 1.0}, []))


def test_scheduler_must_book_every_task() -> None:
    reply = json.dumps({"bookings": {"plumbing": 0}})
    agent = SchedulerAgent(scripted_registry({"scheduler": lambda s, p: reply}))
    with pytest.raises(ModelReplyError, match="every task"):
        _run(agent.run(_state(), []))


def test_scheduler_books_and_is_idle_until_routed() -> None:
    reply = json.dumps({"bookings": {"plumbing": 0, "tiling": 2}})
    registry = scripted_registry({"scheduler": lambda s, p: reply})
    agent = SchedulerAgent(registry)

    assert _run(agent.run(_state(), [])) == {"bookings": {"plumbing": 0, "tiling": 2}}
    assert _run(agent.run(_state(bookings={"plumbing": 0, "tiling": 2}), [])) == {}
    assert agent.owns == {TRADE_SEQUENCE}


def test_scheduler_waits_for_a_design() -> None:
    agent = SchedulerAgent(scripted_registry({}))
    assert _run(agent.run({"materials_budget_usd": 1.0}, [])) == {}


def test_cost_agent_rejects_budget_choice_with_no_option() -> None:
    reply = json.dumps({"choices": {"fixtures": "budget"}})
    agent = CostAgent(scripted_registry({"cost": lambda s, p: reply}))
    with pytest.raises(ModelReplyError, match="no budget option"):
        _run(agent.run(_state(), []))


def test_cost_agent_rejects_an_unknown_material() -> None:
    reply = json.dumps({"choices": {"marble": "standard"}})
    agent = CostAgent(scripted_registry({"cost": lambda s, p: reply}))
    with pytest.raises(ModelReplyError, match="unknown material"):
        _run(agent.run(_state(), []))


def test_cost_agent_revises_only_when_routed() -> None:
    reply = json.dumps({"choices": {"tiles": "budget", "fixtures": "standard"}})
    registry = scripted_registry({"cost": lambda s, p: reply})
    agent = CostAgent(registry)

    assert _run(agent.run(_state(), [])) == {
        "material_choices": {"tiles": "budget", "fixtures": "standard"}
    }
    assert _run(agent.run(_state(material_choices={"tiles": "budget"}), [])) == {}
    assert agent.owns == {MATERIALS_BUDGET}


def test_unregistered_model_is_rejected() -> None:
    with pytest.raises(UnknownModelError):
        _run(CostAgent(ModelRegistry()).run(_state(), []))


def test_missing_model_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = scripted_registry({})
    monkeypatch.setattr(registry, "for_agent", lambda agent: None)
    with pytest.raises(CoordinationError, match="no model"):
        _run(DesignAgent(registry).run({"brief": "b", "materials_budget_usd": 1.0}, []))


# ── End to end with fake models ───────────────────────────────────────────────


def test_end_to_end_fixes_code_sequence_and_budget() -> None:
    result = _run(
        plan_renovation(
            DEMO_BRIEF, registry=offline_registry(), materials_budget_usd=DEMO_BUDGET_USD
        )
    )

    assert result.converged is True
    assert result.rounds == 2
    assert result.bookings == {"plumbing": 0, "tiling": 2, "painting": 5}
    assert result.material_choices == {
        "tiles": "budget",
        "cabinets": "budget",
        "fixtures": "standard",
    }
    assert result.materials_total_usd == 4500.0
    assert result.design["elements"][0]["clearance_m"] == 0.95
    assert result.conflict_types_per_round == (
        tuple(sorted([BUILDING_CODE, TRADE_SEQUENCE, MATERIALS_BUDGET])),
        (),
    )


def test_end_to_end_calls_every_agent_model_through_the_registry() -> None:
    registry = offline_registry()
    _run(plan_renovation(DEMO_BRIEF, registry=registry, materials_budget_usd=DEMO_BUDGET_USD))
    for name in ("design", "scheduler", "cost"):
        model = registry.get(name)
        assert isinstance(model, ScriptedModel)
        assert model.calls, f"{name} was never called"
