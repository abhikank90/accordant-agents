"""Demo run of the incident response example, used by the module entry point and the CLI."""

from __future__ import annotations

from accordant_agents import EventBus
from examples._shared import live_registry
from examples.incident_response.offline import (
    DEMO_FROZEN,
    DEMO_PROMISE_MINUTES,
    DEMO_REPORT,
    offline_registry,
)
from examples.incident_response.pipeline import IncidentResult, handle_incident

MODEL_NAMES = ("triage", "planner", "writer")


async def run_demo(*, offline: bool, bus: EventBus | None = None) -> IncidentResult:
    """Run the demo report. ``offline`` uses scripted replies; otherwise live models."""
    registry = offline_registry() if offline else live_registry(MODEL_NAMES)
    return await handle_incident(
        DEMO_REPORT,
        registry=registry,
        frozen_services=DEMO_FROZEN,
        update_promise_minutes=DEMO_PROMISE_MINUTES,
        bus=bus,
    )


def summarize(result: IncidentResult) -> str:
    return "\n".join(
        [
            f"triage: {result.triage}",
            f"fix: {result.fix}",
            f"status: {result.status}",
            f"rounds: {result.rounds}  converged: {result.converged}",
        ]
    )
