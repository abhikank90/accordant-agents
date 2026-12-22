"""Home renovation: a design, trade bookings and a materials budget, checked by rules.

The problem: a renovation has three ways to go wrong that people often catch too late. A
design can leave a passage narrower than building code allows. Trades can be booked in the
wrong order, so the tiler starts before the plumber has finished the pipework. And the
materials can add up to more than the budget. This example runs three model-driven agents
and checks their output with rules.

Agents. Each one asks its own model through the model registry.

- ``design`` runs first. It drafts the design: the elements with their clearances, the
  tasks with their trades and dependencies, and the materials with a cheaper option where
  one exists. It owns ``building_code``.
- ``scheduler`` owns ``trade_sequence``. It gives each task a start day.
- ``cost`` owns ``materials_budget``. It chooses standard or budget materials for each item.

Rules. The rules read the design, the bookings and the material choices, and raise a
conflict when:

- ``building_code``: a clearance is below the minimum passage width (0.9 m in this example).
- ``trade_sequence``: a task starts before a task it depends on is finished. For example,
  the tiler starts before the plumber's last day.
- ``materials_budget``: the total of the chosen materials is above budget.

A conflict goes to the agent that owns it, which runs again with the conflict in its
prompt and revises its output. The run stops when no rule fires, or when the round limit is
reached.

Run it without an API key: ``python -m examples.home_renovation --offline``.
"""

from examples.home_renovation.domain import (
    BUILDING_CODE,
    MATERIALS_BUDGET,
    MIN_CLEARANCE_M,
    TRADE_SEQUENCE,
)
from examples.home_renovation.pipeline import RenovationResult, plan_renovation

__all__ = [
    "BUILDING_CODE",
    "MATERIALS_BUDGET",
    "MIN_CLEARANCE_M",
    "TRADE_SEQUENCE",
    "RenovationResult",
    "plan_renovation",
]
