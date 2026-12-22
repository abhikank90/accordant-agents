"""Model-driven agents for incident response. Each one asks its own model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Message, ModelRegistry
from examples._shared import ask, render_inbox
from examples.incident_response.domain import (
    CHANGE_FREEZE,
    ROLLOUT_WIDTH,
    STATUS_TIMING,
    FixPlan,
    StatusUpdate,
    Triage,
)

TRIAGE_SYSTEM = (
    "You triage production incidents. Reply with one JSON object: severity (sev1, sev2 or "
    "sev3), service (the affected service), customer_facing (boolean)."
)
PLANNER_SYSTEM = (
    "You plan the fix for an incident. Reply with one JSON object: action (deploy, rollback "
    "or config_change), service, rollout_percent (0 to 100, the first stage), summary. "
    "Revise the plan when the inbox lists conflicts."
)
WRITER_SYSTEM = (
    "You write the customer status update. Reply with one JSON object: message, and "
    "next_update_minutes (when the next update will be posted). Revise it when the inbox "
    "lists a timing conflict."
)


class TriageAgent:
    """Reads the incident report once, before the coordinated agents run. Owns nothing."""

    name = "triage"
    model = "triage"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "triage" in state:
            return {}
        triage = await ask(
            self._registry,
            self,
            TRIAGE_SYSTEM,
            {"report": state["incident"]["report"]},
            Triage,
        )
        return {"triage": triage.model_dump()}


class PlannerAgent:
    """Plans the fix. Owns the change-freeze and rollout-width rules."""

    name = "planner"
    model = "planner"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {CHANGE_FREEZE, ROLLOUT_WIDTH}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "triage" not in state or (state.get("fix") and not inbox):
            return {}
        plan = await ask(
            self._registry,
            self,
            PLANNER_SYSTEM,
            {
                "triage": state["triage"],
                "frozen_services": list(state.get("frozen_services", [])),
                "max_rollout_percent": state.get("max_rollout_percent", 10),
                "current_fix": state.get("fix"),
                "inbox": render_inbox(inbox),
            },
            FixPlan,
        )
        return {"fix": plan.model_dump()}


class WriterAgent:
    """Writes the status update. Owns the status-timing rule."""

    name = "writer"
    model = "writer"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {STATUS_TIMING}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "triage" not in state or (state.get("status") and not inbox):
            return {}
        status = await ask(
            self._registry,
            self,
            WRITER_SYSTEM,
            {
                "triage": state["triage"],
                "promised_minutes": state["incident"]["update_promise_minutes"],
                "current_status": state.get("status"),
                "inbox": render_inbox(inbox),
            },
            StatusUpdate,
        )
        return {"status": status.model_dump()}
