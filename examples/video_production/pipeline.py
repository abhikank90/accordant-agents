"""Plans one production: the script, then the coordinated budget and shot list."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from accordant_agents import Coordinator, EventBus, ModelRegistry, Rule
from examples.video_production.agents import BudgetAgent, ScriptAgent, ShotListAgent
from examples.video_production.domain import (
    LOCATION_BUDGET,
    SCRIPT_DRIFT,
    SHOOT_DAY,
    location_budget_rule,
    script_drift_rule,
    shoot_day_rule,
)


@dataclass(frozen=True)
class ProductionResult:
    script: dict[str, Any]
    shots: list[dict[str, Any]]
    location_overrides: dict[str, str]
    rounds: int
    converged: bool
    conflict_types_per_round: tuple[tuple[str, ...], ...]
    state: dict[str, Any]


def build_coordinator(
    registry: ModelRegistry, *, bus: EventBus | None = None, max_rounds: int = 5
) -> Coordinator:
    rules: dict[str, Sequence[Rule]] = {
        LOCATION_BUDGET: [location_budget_rule],
        SCRIPT_DRIFT: [script_drift_rule],
        SHOOT_DAY: [shoot_day_rule],
    }
    return Coordinator(
        [BudgetAgent(registry), ShotListAgent(registry)],
        rules,
        max_rounds=max_rounds,
        bus=bus,
    )


async def plan_production(
    brief: str,
    *,
    registry: ModelRegistry,
    location_fees_usd: Mapping[str, float],
    location_allowance_usd: float,
    max_day_minutes: int = 600,
    bus: EventBus | None = None,
) -> ProductionResult:
    """Draft the script, then fix budget and shoot-day conflicts until the rules pass."""
    state: dict[str, Any] = {
        "brief": brief,
        "location_fees_usd": dict(location_fees_usd),
        "location_allowance_usd": location_allowance_usd,
        "max_day_minutes": max_day_minutes,
    }
    state.update(await ScriptAgent(registry).run(state, []))
    result = await build_coordinator(registry, bus=bus).run(state)
    final = result.final_state
    return ProductionResult(
        script=final["script"],
        shots=final.get("shots", []),
        location_overrides=final.get("location_overrides", {}),
        rounds=result.rounds,
        converged=result.lifecycle.converged,
        conflict_types_per_round=tuple(
            tuple(sorted(c.type for c in round_conflicts))
            for round_conflicts in result.conflicts_per_round
        ),
        state=final,
    )
