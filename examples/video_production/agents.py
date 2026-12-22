"""Model-driven agents for video production. Each one asks its own model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Message, ModelRegistry
from examples._shared import ModelReplyError, ask, render_inbox
from examples.video_production.domain import (
    LOCATION_BUDGET,
    MAX_DAY_MINUTES,
    SCRIPT_DRIFT,
    SHOOT_DAY,
    DaysOut,
    OverridesOut,
    ScriptOut,
    effective_scenes,
)

SCRIPT_SYSTEM = (
    "You write a short film script as scenes. Reply with one JSON object: scenes, a list of "
    "objects with id, location (a name from the given fee table) and shoot_minutes."
)
BUDGET_SYSTEM = (
    "You keep scenes within the location allowance. Reply with one JSON object: overrides, a "
    "map from scene id to a cheaper location from the fee table. Only the scenes listed in "
    "the inbox need changes."
)
SHOTS_SYSTEM = (
    "You plan the shoot days. Reply with one JSON object: days, a map from every scene id to "
    "a shoot day number starting at 1. Keep each day within the limit. Revise when the inbox "
    "lists conflicts."
)


class ScriptAgent:
    """Drafts the scenes once, before the coordinated agents run. Owns nothing."""

    name = "script"
    model = "script"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return set()

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "script" in state:
            return {}
        script = await ask(
            self._registry,
            self,
            SCRIPT_SYSTEM,
            {"brief": state["brief"], "location_fees_usd": state["location_fees_usd"]},
            ScriptOut,
        )
        return {"script": script.model_dump()}


class BudgetAgent:
    """Moves scenes to affordable locations. Owns the location-budget rule."""

    name = "budget"
    model = "budget"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {LOCATION_BUDGET}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if not inbox:
            return {}
        fees: Mapping[str, float] = state["location_fees_usd"]
        reply = await ask(
            self._registry,
            self,
            BUDGET_SYSTEM,
            {
                "scenes": effective_scenes(state),
                "location_fees_usd": fees,
                "location_allowance_usd": state["location_allowance_usd"],
                "inbox": render_inbox(inbox),
            },
            OverridesOut,
        )
        unknown = sorted(set(reply.overrides.values()) - set(fees))
        if unknown:
            raise ModelReplyError(f"budget agent chose locations with no fee: {unknown}")
        overrides = {**state.get("location_overrides", {}), **reply.overrides}
        return {"location_overrides": overrides}


class ShotListAgent:
    """Plans the shots and their days. Owns the script-drift and shoot-day rules."""

    name = "shots"
    model = "shots"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    @property
    def owns(self) -> set[str]:
        return {SCRIPT_DRIFT, SHOOT_DAY}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        if "script" not in state or ("shots" in state and not inbox):
            return {}
        scenes = effective_scenes(state)
        plan = await ask(
            self._registry,
            self,
            SHOTS_SYSTEM,
            {
                "scenes": scenes,
                "day_limit_minutes": state.get("max_day_minutes", MAX_DAY_MINUTES),
                "current_days": {s["scene_id"]: s["day"] for s in state.get("shots", [])},
                "inbox": render_inbox(inbox),
            },
            DaysOut,
        )
        missing = [s["id"] for s in scenes if s["id"] not in plan.days]
        if missing:
            raise ModelReplyError(f"shot plan leaves scenes unscheduled: {missing}")
        shots = [
            {
                "scene_id": scene["id"],
                "day": plan.days[scene["id"]],
                "minutes": scene["shoot_minutes"],
                "based_on_revision": scene["revision"],
            }
            for scene in scenes
        ]
        return {"shots": shots}
