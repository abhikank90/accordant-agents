"""Demo run of the video production example, used by the module entry point and the CLI."""

from __future__ import annotations

from accordant_agents import EventBus
from examples._shared import live_registry
from examples.video_production.offline import (
    DEMO_ALLOWANCE_USD,
    DEMO_BRIEF,
    DEMO_FEES_USD,
    offline_registry,
)
from examples.video_production.pipeline import ProductionResult, plan_production

MODEL_NAMES = ("script", "budget", "shots")


async def run_demo(*, offline: bool, bus: EventBus | None = None) -> ProductionResult:
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    return await plan_production(
        DEMO_BRIEF,
        registry=registry,
        location_fees_usd=DEMO_FEES_USD,
        location_allowance_usd=DEMO_ALLOWANCE_USD,
        bus=bus,
    )


def summarize(result: ProductionResult) -> str:
    lines = [
        f"scenes: {[scene['id'] for scene in result.script['scenes']]}",
        f"location overrides: {result.location_overrides}",
    ]
    for shot in result.shots:
        lines.append(
            f"  {shot['scene_id']:<8} day {shot['day']}  {shot['minutes']} min  "
            f"script revision {shot['based_on_revision']}"
        )
    lines.append(f"rounds: {result.rounds}  converged: {result.converged}")
    return "\n".join(lines)
