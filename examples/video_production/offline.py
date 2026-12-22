"""Scripted model replies for an offline run. The same fakes back the tests."""

from __future__ import annotations

import json
from typing import Any

from accordant_agents import ModelRegistry
from examples._shared import scripted_registry

DEMO_BRIEF = "A two-scene harbour chase with a rooftop finale, shot in one week."
DEMO_FEES_USD = {"harbour": 1200.0, "studio": 300.0, "rooftop": 200.0}
DEMO_ALLOWANCE_USD = 500.0


def _script(system: str, payload: dict[str, Any]) -> str:
    return json.dumps(
        {
            "scenes": [
                {"id": "opening", "location": "harbour", "shoot_minutes": 320},
                {"id": "chase", "location": "studio", "shoot_minutes": 240},
                {"id": "finale", "location": "harbour", "shoot_minutes": 300},
            ]
        }
    )


def _budget(system: str, payload: dict[str, Any]) -> str:
    overrides: dict[str, str] = {}
    for message in payload["inbox"]:
        if message["data"]["type"] == "location_budget":
            overrides[message["data"]["agents"][0]] = "rooftop"
    return json.dumps({"overrides": overrides})


def _shots(system: str, payload: dict[str, Any]) -> str:
    if payload["inbox"]:
        days = {"opening": 1, "chase": 1, "finale": 2}
    else:
        days = {"opening": 1, "chase": 1, "finale": 1}
    return json.dumps({"days": days})


def offline_registry() -> ModelRegistry:
    return scripted_registry({"script": _script, "budget": _budget, "shots": _shots})
