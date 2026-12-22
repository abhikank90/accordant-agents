"""Home renovation: the design, bookings and material choices, and the rules that check them.

Rules:

- ``building_code``: a clearance below the minimum passage width.
- ``trade_sequence``: a trade booked to start before the trade it depends on is done
  (for example, the tiler before the plumber).
- ``materials_budget``: the materials total, at the chosen prices, is over budget.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from accordant_agents import Conflict

BUILDING_CODE = "building_code"
TRADE_SEQUENCE = "trade_sequence"
MATERIALS_BUDGET = "materials_budget"
MIN_CLEARANCE_M = 0.9


class _Output(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Element(_Output):
    name: str = Field(min_length=1)
    clearance_m: float = Field(ge=0)


class Task(_Output):
    id: str = Field(min_length=1)
    trade: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    duration_days: int = Field(ge=1)


class Material(_Output):
    item: str = Field(min_length=1)
    cost_usd: float = Field(ge=0)
    budget_option_usd: float | None = Field(default=None, ge=0)


class DesignOut(_Output):
    elements: list[Element]
    tasks: list[Task] = Field(min_length=1)
    materials: list[Material]


class BookingsOut(_Output):
    """Start day for each task id."""

    bookings: dict[str, int]


class ChoicesOut(_Output):
    """``standard`` or ``budget`` for each material item."""

    choices: dict[str, Literal["standard", "budget"]]


def check_design(design: DesignOut) -> None:
    """Reject a design whose dependencies name unknown tasks, or that depends on itself."""
    ids = {task.id for task in design.tasks}
    if len(ids) != len(design.tasks):
        raise ValueError("task ids must be unique")
    for task in design.tasks:
        unknown = sorted(set(task.depends_on) - ids)
        if unknown or task.id in task.depends_on:
            raise ValueError(f"task {task.id!r} has bad dependencies {unknown or ['itself']}")


def code_rule(state: Mapping[str, Any]) -> list[Conflict]:
    design = state.get("design")
    if not design:
        return []
    return [
        Conflict(
            type=BUILDING_CODE,
            agents=(element["name"],),
            evidence={"clearance_m": element["clearance_m"], "minimum_m": MIN_CLEARANCE_M},
        )
        for element in design["elements"]
        if element["clearance_m"] < MIN_CLEARANCE_M
    ]


def sequence_rule(state: Mapping[str, Any]) -> list[Conflict]:
    design = state.get("design")
    bookings: Mapping[str, int] = state.get("bookings", {})
    if not design or not bookings:
        return []
    tasks = {task["id"]: task for task in design["tasks"]}
    conflicts: list[Conflict] = []
    for task in design["tasks"]:
        for dependency in task["depends_on"]:
            if task["id"] not in bookings or dependency not in bookings:
                continue
            done_on = bookings[dependency] + tasks[dependency]["duration_days"]
            if bookings[task["id"]] < done_on:
                conflicts.append(
                    Conflict(
                        type=TRADE_SEQUENCE,
                        agents=(task["id"], dependency),
                        evidence={
                            "starts_day": bookings[task["id"]],
                            "earliest_day": done_on,
                        },
                    )
                )
    return conflicts


def materials_total(state: Mapping[str, Any]) -> float:
    """Materials total at the chosen price for each item."""
    choices: Mapping[str, str] = state.get("material_choices", {})
    total = 0.0
    for material in state.get("design", {}).get("materials", []):
        option = material["budget_option_usd"]
        if choices.get(material["item"]) == "budget" and option is not None:
            total += option
        else:
            total += material["cost_usd"]
    return round(total, 2)


def materials_rule(state: Mapping[str, Any]) -> list[Conflict]:
    if "design" not in state:
        return []
    total = materials_total(state)
    budget = float(state["materials_budget_usd"])
    if total <= budget:
        return []
    return [
        Conflict(
            type=MATERIALS_BUDGET,
            agents=("cost",),
            evidence={"total_usd": total, "budget_usd": budget},
        )
    ]
