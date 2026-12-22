"""Scripted model replies for an offline run. The same fakes back the tests."""

from __future__ import annotations

import json
from typing import Any

from accordant_agents import ModelRegistry
from examples._shared import scripted_registry

DEMO_BRIEF = "Replace the kitchen floor and add a tiled splashback; keep the island."
DEMO_BUDGET_USD = 5000.0


def _design(system: str, payload: dict[str, Any]) -> str:
    # The first draft has a tight island passage. The revision widens it to code.
    clearance = 0.95 if payload["inbox"] else 0.75
    return json.dumps(
        {
            "elements": [{"name": "kitchen island", "clearance_m": clearance}],
            "tasks": [
                {"id": "plumbing", "trade": "plumber", "depends_on": [], "duration_days": 2},
                {"id": "tiling", "trade": "tiler", "depends_on": ["plumbing"], "duration_days": 3},
                {
                    "id": "painting",
                    "trade": "painter",
                    "depends_on": ["tiling"],
                    "duration_days": 2,
                },
            ],
            "materials": [
                {"item": "tiles", "cost_usd": 2400, "budget_option_usd": 1200},
                {"item": "cabinets", "cost_usd": 3000, "budget_option_usd": 2400},
                {"item": "fixtures", "cost_usd": 900, "budget_option_usd": None},
            ],
        }
    )


def _scheduler(system: str, payload: dict[str, Any]) -> str:
    if payload["inbox"]:
        bookings = {"plumbing": 0, "tiling": 2, "painting": 5}
    else:
        bookings = {
            "plumbing": 3,
            "tiling": 1,
            "painting": 6,
        }  # tiler starts before the plumber is done
    return json.dumps({"bookings": bookings})


def _cost(system: str, payload: dict[str, Any]) -> str:
    if payload["inbox"]:
        choices = {"tiles": "budget", "cabinets": "budget", "fixtures": "standard"}
    else:
        choices = {"tiles": "standard", "cabinets": "standard", "fixtures": "standard"}
    return json.dumps({"choices": choices})


def offline_registry() -> ModelRegistry:
    return scripted_registry({"design": _design, "scheduler": _scheduler, "cost": _cost})
