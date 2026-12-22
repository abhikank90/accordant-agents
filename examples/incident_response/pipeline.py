"""Handles one incident: triage, then the coordinated planner and writer."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from accordant_agents import Coordinator, EventBus, ModelRegistry, Rule
from examples.incident_response.agents import PlannerAgent, TriageAgent, WriterAgent
from examples.incident_response.domain import (
    CHANGE_FREEZE,
    ROLLOUT_WIDTH,
    STATUS_TIMING,
    freeze_rule,
    rollout_rule,
    status_timing_rule,
)


@dataclass(frozen=True)
class IncidentResult:
    triage: dict[str, Any]
    fix: dict[str, Any] | None
    status: dict[str, Any] | None
    rounds: int
    converged: bool
    conflict_types_per_round: tuple[tuple[str, ...], ...]
    state: dict[str, Any]


def build_coordinator(registry: ModelRegistry, *, bus: EventBus | None = None) -> Coordinator:
    rules: dict[str, Sequence[Rule]] = {
        CHANGE_FREEZE: [freeze_rule],
        ROLLOUT_WIDTH: [rollout_rule],
        STATUS_TIMING: [status_timing_rule],
    }
    return Coordinator(
        [PlannerAgent(registry), WriterAgent(registry)],
        rules,
        max_rounds=4,
        bus=bus,
    )


async def handle_incident(
    report: str,
    *,
    registry: ModelRegistry,
    update_promise_minutes: int,
    frozen_services: Sequence[str] = (),
    max_rollout_percent: int = 10,
    bus: EventBus | None = None,
) -> IncidentResult:
    """Triage the report, then plan the fix and draft the status update until rules pass."""
    state: dict[str, Any] = {
        "incident": {"report": report, "update_promise_minutes": update_promise_minutes},
        "frozen_services": list(frozen_services),
        "max_rollout_percent": max_rollout_percent,
    }
    state.update(await TriageAgent(registry).run(state, []))
    result = await build_coordinator(registry, bus=bus).run(state)
    final = result.final_state
    return IncidentResult(
        triage=final["triage"],
        fix=final.get("fix"),
        status=final.get("status"),
        rounds=result.rounds,
        converged=result.lifecycle.converged,
        conflict_types_per_round=tuple(
            tuple(sorted(c.type for c in round_conflicts))
            for round_conflicts in result.conflicts_per_round
        ),
        state=final,
    )
