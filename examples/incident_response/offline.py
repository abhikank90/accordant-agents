"""Scripted model replies for an offline run. The same fakes back the tests."""

from __future__ import annotations

import json
from typing import Any

from accordant_agents import ModelRegistry
from examples._shared import scripted_registry

DEMO_REPORT = "Checkout returns 500s for about 20% of requests since 14:05 UTC."
DEMO_FROZEN = ("checkout",)
DEMO_PROMISE_MINUTES = 30


def _triage(system: str, payload: dict[str, Any]) -> str:
    return json.dumps({"severity": "sev1", "service": "checkout", "customer_facing": True})


def _planner(system: str, payload: dict[str, Any]) -> str:
    if payload["inbox"]:
        return json.dumps(
            {
                "action": "rollback",
                "service": "checkout",
                "rollout_percent": 0,
                "summary": "Roll back checkout to the previous release.",
            }
        )
    return json.dumps(
        {
            "action": "deploy",
            "service": "checkout",
            "rollout_percent": 50,
            "summary": "Ship hotfix 4.2.1 to all checkout pods.",
        }
    )


def _writer(system: str, payload: dict[str, Any]) -> str:
    minutes = 30 if payload["inbox"] else 60
    return json.dumps(
        {
            "message": "We are rolling back checkout. The next update follows shortly.",
            "next_update_minutes": minutes,
        }
    )


def offline_registry() -> ModelRegistry:
    return scripted_registry({"triage": _triage, "planner": _planner, "writer": _writer})
