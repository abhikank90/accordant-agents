"""Home renovation: a design, trade bookings and a materials budget, checked by rules.

The scenario. A homeowner is replacing the kitchen floor, adding a tiled splashback, and
keeping an island. The work needs a plumber, a tiler and a painter, in that order, and a
materials budget of 5000. A designer draws the room, a contractor books the trades, and
someone chooses materials. Each of those decisions can be right on its own and wrong
together.

The problem this example solves. Three things go wrong in renovations, and each is often
caught too late, on site:

1. A design breaks building code. A kitchen island that leaves a 0.75 m passage is narrower
   than the 0.9 m minimum this example uses, and an inspector will refuse it.
2. Trades are booked in the wrong order. The tiler cannot start on a wall until the plumber
   has finished the pipework, so a tiler booked on day 1 while the plumber finishes on day 5
   means the tiler waits, or the work is done twice.
3. Materials go over budget. Each item has a standard price and sometimes a cheaper option,
   and the total of the chosen prices must fit the budget.

The agents. Each one asks its own model through the model registry, reads the shared state,
and returns the part of the state it owns.

- ``design`` runs first, before the coordinated agents, and drafts the whole design. It lists
  the elements with their clear passage widths, the tasks with their trades and the tasks
  each depends on, and the materials with their standard price and, where one exists, a
  budget option price. It owns ``building_code``. When that rule fires, it revises the design
  and keeps the tasks it does not need to change.
- ``scheduler`` owns ``trade_sequence``. It returns a start day for every task. It must book
  every task exactly once, and the example checks this before accepting the reply.
- ``cost`` owns ``materials_budget``. It chooses standard or budget for each material. It may
  not choose a budget option for an item that has none, and the example checks this too.

The rules. Each rule reads the state and returns conflicts.

- ``building_code`` fires for each element whose clearance is below 0.9 m.
- ``trade_sequence`` fires for each task that starts before the day its dependency is
  finished. The conflict names both tasks, so the scheduler knows which pair to fix.
- ``materials_budget`` fires once when the total of the chosen materials is above the budget.
  The total uses the budget option wherever the cost agent chose it.

How a run goes. The design is drafted first. The coordinator then runs the scheduler and the
cost agent against it and checks the rules. Each conflict goes to the owning agent, which
runs again with the conflict in its prompt and revises its output. The run stops when the
rules pass, or after five rounds. Because the design is validated before it is accepted, a
bad dependency is rejected rather than passed to the scheduler.

The demo. The draft design has an island passage of 0.75 m, a plumbing task, a tiler who is
booked on day 1 while the plumber runs from day 3 to day 5, and standard materials totalling
6300, over the 5000 budget. Round 1 raises three conflicts, one for each rule. In round 2 the
designer widens the passage to 0.95 m, the scheduler moves the tiler to day 2 and the painter
to day 5, and the cost agent switches the tiles and cabinets to budget options, bringing the
total to 4500. Nothing fires, so the run converges in two rounds.

Run it without an API key: ``python -m examples.home_renovation --offline``. The scripted
replies in ``offline.py`` stand in for the models. They show how a run is shaped, and do not
test a model's judgement.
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
