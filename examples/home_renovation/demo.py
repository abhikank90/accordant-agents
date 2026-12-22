"""Demo run of the home renovation example, used by the module entry point and the CLI."""

from __future__ import annotations

from accordant_agents import EventBus
from examples._shared import live_registry
from examples.home_renovation.offline import DEMO_BRIEF, DEMO_BUDGET_USD, offline_registry
from examples.home_renovation.pipeline import RenovationResult, plan_renovation

MODEL_NAMES = ("design", "scheduler", "cost")


async def run_demo(*, offline: bool, bus: EventBus | None = None) -> RenovationResult:
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    return await plan_renovation(
        DEMO_BRIEF, registry=registry, materials_budget_usd=DEMO_BUDGET_USD, bus=bus
    )


def summarize(result: RenovationResult) -> str:
    return "\n".join(
        [
            f"bookings: {result.bookings}",
            f"material choices: {result.material_choices}  "
            f"total ${result.materials_total_usd:,.2f}",
            f"rounds: {result.rounds}  converged: {result.converged}",
        ]
    )
