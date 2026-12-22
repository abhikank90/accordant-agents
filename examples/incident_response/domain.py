"""Incident response: the structured outputs the models produce, and the rules that check them.

Rules:

- ``change_freeze``: a deploy to a service under change freeze.
- ``rollout_width``: a deploy whose first rollout stage is wider than policy allows.
- ``status_timing``: a status update that promises the next update later than the
  time promised to users.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from accordant_agents import Conflict

CHANGE_FREEZE = "change_freeze"
ROLLOUT_WIDTH = "rollout_width"
STATUS_TIMING = "status_timing"


class _Output(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Triage(_Output):
    severity: Literal["sev1", "sev2", "sev3"]
    service: str = Field(min_length=1)
    customer_facing: bool


class FixPlan(_Output):
    action: Literal["deploy", "rollback", "config_change"]
    service: str = Field(min_length=1)
    rollout_percent: int = Field(ge=0, le=100)
    summary: str = Field(min_length=1)


class StatusUpdate(_Output):
    message: str = Field(min_length=1)
    next_update_minutes: int = Field(ge=1)


def freeze_rule(state: Mapping[str, Any]) -> list[Conflict]:
    fix = state.get("fix")
    if not fix or fix["action"] != "deploy":
        return []
    if fix["service"] not in state.get("frozen_services", []):
        return []
    return [Conflict(type=CHANGE_FREEZE, agents=("planner",), evidence={"service": fix["service"]})]


def rollout_rule(state: Mapping[str, Any]) -> list[Conflict]:
    fix = state.get("fix")
    if not fix or fix["action"] != "deploy":
        return []
    limit = int(state.get("max_rollout_percent", 10))
    if fix["rollout_percent"] <= limit:
        return []
    return [
        Conflict(
            type=ROLLOUT_WIDTH,
            agents=("planner",),
            evidence={"proposed_percent": fix["rollout_percent"], "max_percent": limit},
        )
    ]


def status_timing_rule(state: Mapping[str, Any]) -> list[Conflict]:
    status = state.get("status")
    if not status:
        return []
    promised = int(state["incident"]["update_promise_minutes"])
    if status["next_update_minutes"] <= promised:
        return []
    return [
        Conflict(
            type=STATUS_TIMING,
            agents=("writer",),
            evidence={
                "promised_minutes": promised,
                "proposed_minutes": status["next_update_minutes"],
            },
        )
    ]
