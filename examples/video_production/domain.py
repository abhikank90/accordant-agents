"""Video production: the script, shot list and budget, and the rules that check them.

Rules:

- ``location_budget``: a scene's location costs more than the location allowance.
- ``shoot_day``: the shots scheduled for one day run longer than a working day.
- ``script_drift``: a scene changed in the script after its shots were planned.

A scene's ``revision`` goes up when the budget agent moves it to another location.
Shots record the revision they were planned from. A mismatch means the shot list
never picked up the change.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from accordant_agents import Conflict

LOCATION_BUDGET = "location_budget"
SHOOT_DAY = "shoot_day"
SCRIPT_DRIFT = "script_drift"
MAX_DAY_MINUTES = 600


class _Output(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Scene(_Output):
    id: str = Field(min_length=1)
    location: str = Field(min_length=1)
    shoot_minutes: int = Field(ge=1)


class ScriptOut(_Output):
    scenes: list[Scene] = Field(min_length=1)


class DaysOut(_Output):
    """Shoot day for each scene id."""

    days: dict[str, int]


class OverridesOut(_Output):
    """New location for scene ids the budget agent moves."""

    overrides: dict[str, str]


def effective_scenes(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Scenes with the budget overrides applied and their current revision."""
    overrides: Mapping[str, str] = state.get("location_overrides", {})
    scenes: list[dict[str, Any]] = []
    for scene in state.get("script", {}).get("scenes", []):
        moved = scene["id"] in overrides
        scenes.append(
            {
                **scene,
                "location": overrides.get(scene["id"], scene["location"]),
                "revision": 1 if moved else 0,
            }
        )
    return scenes


def location_budget_rule(state: Mapping[str, Any]) -> list[Conflict]:
    fees: Mapping[str, float] = state.get("location_fees_usd", {})
    allowance = float(state.get("location_allowance_usd", 0.0))
    conflicts: list[Conflict] = []
    for scene in effective_scenes(state):
        fee = fees.get(scene["location"])
        if fee is None or fee <= allowance:
            continue
        conflicts.append(
            Conflict(
                type=LOCATION_BUDGET,
                agents=(scene["id"],),
                evidence={
                    "location": scene["location"],
                    "fee_usd": fee,
                    "allowance_usd": allowance,
                },
            )
        )
    return conflicts


def shoot_day_rule(state: Mapping[str, Any]) -> list[Conflict]:
    limit = int(state.get("max_day_minutes", MAX_DAY_MINUTES))
    totals: dict[int, int] = {}
    for shot in state.get("shots", []):
        totals[shot["day"]] = totals.get(shot["day"], 0) + shot["minutes"]
    return [
        Conflict(
            type=SHOOT_DAY,
            agents=(f"day-{day}",),
            evidence={"day": day, "minutes": minutes, "limit_minutes": limit},
        )
        for day, minutes in sorted(totals.items())
        if minutes > limit
    ]


def script_drift_rule(state: Mapping[str, Any]) -> list[Conflict]:
    shots: list[dict[str, Any]] = state.get("shots", [])
    conflicts: list[Conflict] = []
    for scene in effective_scenes(state):
        planned = [s for s in shots if s["scene_id"] == scene["id"]]
        stale = any(s["based_on_revision"] != scene["revision"] for s in planned)
        if not planned or stale:
            conflicts.append(
                Conflict(
                    type=SCRIPT_DRIFT,
                    agents=(scene["id"],),
                    evidence={"script_revision": scene["revision"]},
                )
            )
    return conflicts
