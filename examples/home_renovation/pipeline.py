"""Plans one renovation: the design, then the coordinated bookings and costs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from accordant_agents import Coordinator, EventBus, ModelRegistry, Rule
from examples.home_renovation.agents import CostAgent, DesignAgent, SchedulerAgent
from examples.home_renovation.domain import (
    BUILDING_CODE,
    MATERIALS_BUDGET,
    TRADE_SEQUENCE,
    code_rule,
    materials_rule,
    materials_total,
    sequence_rule,
)


@dataclass(frozen=True)
class RenovationResult:
    design: dict[str, Any]
    bookings: dict[str, int]
    material_choices: dict[str, str]
    materials_total_usd: float
    rounds: int
    converged: bool
    conflict_types_per_round: tuple[tuple[str, ...], ...]
    state: dict[str, Any]


def build_coordinator(
    registry: ModelRegistry, *, bus: EventBus | None = None, max_rounds: int = 5
) -> Coordinator:
    rules: dict[str, Sequence[Rule]] = {
        BUILDING_CODE: [code_rule],
        TRADE_SEQUENCE: [sequence_rule],
        MATERIALS_BUDGET: [materials_rule],
    }
    return Coordinator(
        [DesignAgent(registry), SchedulerAgent(registry), CostAgent(registry)],
        rules,
        max_rounds=max_rounds,
        bus=bus,
    )


async def plan_renovation(
    brief: str,
    *,
    registry: ModelRegistry,
    materials_budget_usd: float,
    bus: EventBus | None = None,
) -> RenovationResult:
    """Draft the design, then fix code, sequencing and budget conflicts until the rules pass."""
    state: dict[str, Any] = {"brief": brief, "materials_budget_usd": materials_budget_usd}
    state.update(await DesignAgent(registry).run(state, []))
    result = await build_coordinator(registry, bus=bus).run(state)
    final = result.final_state
    return RenovationResult(
        design=final["design"],
        bookings=final.get("bookings", {}),
        material_choices=final.get("material_choices", {}),
        materials_total_usd=materials_total(final),
        rounds=result.rounds,
        converged=result.lifecycle.converged,
        conflict_types_per_round=tuple(
            tuple(sorted(c.type for c in round_conflicts))
            for round_conflicts in result.conflicts_per_round
        ),
        state=final,
    )
