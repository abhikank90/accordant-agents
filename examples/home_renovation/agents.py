"""Model-driven agents for a home renovation. Each one asks its own model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Message, ModelRegistry
from examples._shared import ModelReplyError, ask, render_inbox
from examples.home_renovation.domain import (
    BUILDING_CODE,
    MATERIALS_BUDGET,
    TRADE_SEQUENCE,
    BookingsOut,
    ChoicesOut,
    DesignOut,
    check_design,
)

DESIGN_SYSTEM = (
    "You design a home renovation. Reply with one JSON object: elements (name and "
    "clearance_m, the clear passage width in metres), tasks (id, trade, depends_on as a list "
    "of task ids, duration_days), materials (item, cost_usd, budget_option_usd or null). "
    "Revise when the inbox lists conflicts."
)
SCHEDULER_SYSTEM = (
    "You book the trades. Reply with one JSON object: bookings, a map from every task id to a "
    "start day. A task must start only after every task it depends on is finished. Revise "
    "when the inbox lists conflicts."
)
COST_SYSTEM = (
    "You keep materials within budget. Reply with one JSON object: choices, a map from each "
    "material item to standard or budget. Choose budget only where budget_option_usd is set. "
    "Revise when the inbox lists conflicts."
)


class DesignAgent:
    """Drafts the design before the coordinated agents run, then revises it. Owns building code."""

    name = "design"
    model = "design"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {BUILDING_CODE}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "design" in state and not inbox:
            return {}
        design = await ask(
            self._registry,
            self,
            DESIGN_SYSTEM,
            {
                "brief": state["brief"],
                "current_design": state.get("design"),
                "inbox": render_inbox(inbox),
            },
            DesignOut,
        )
        check_design(design)
        return {"design": design.model_dump()}


class SchedulerAgent:
    """Books the trades. Owns the trade-sequence rule."""

    name = "scheduler"
    model = "scheduler"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {TRADE_SEQUENCE}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "design" not in state or ("bookings" in state and not inbox):
            return {}
        tasks = state["design"]["tasks"]
        reply = await ask(
            self._registry,
            self,
            SCHEDULER_SYSTEM,
            {
                "tasks": tasks,
                "current_bookings": state.get("bookings", {}),
                "inbox": render_inbox(inbox),
            },
            BookingsOut,
        )
        expected = {task["id"] for task in tasks}
        if set(reply.bookings) != expected:
            raise ModelReplyError("bookings must cover every task exactly once")
        return {"bookings": reply.bookings}


class CostAgent:
    """Chooses standard or budget materials. Owns the materials-budget rule."""

    name = "cost"
    model = "cost"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {MATERIALS_BUDGET}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "design" not in state or ("material_choices" in state and not inbox):
            return {}
        materials: list[dict[str, Any]] = state["design"]["materials"]
        reply = await ask(
            self._registry,
            self,
            COST_SYSTEM,
            {
                "materials": materials,
                "materials_budget_usd": state["materials_budget_usd"],
                "current_choices": state.get("material_choices", {}),
                "inbox": render_inbox(inbox),
            },
            ChoicesOut,
        )
        known = {material["item"]: material for material in materials}
        for item, choice in reply.choices.items():
            if item not in known:
                raise ModelReplyError(f"choice for unknown material {item!r}")
            if choice == "budget" and known[item]["budget_option_usd"] is None:
                raise ModelReplyError(f"{item!r} has no budget option")
        return {"material_choices": reply.choices}
