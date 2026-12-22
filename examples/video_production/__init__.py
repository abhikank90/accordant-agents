"""Video production: a script, a shot list and a budget for one short film, checked by rules.

The problem: a short film has more ways to go wrong than a budget spreadsheet shows. A scene
can need a location the money cannot cover. A shoot day can run past a working day. And a
scene can change in the script after the shot list was planned, so the crew shoots the old
version. This example runs three model-driven agents and checks their output with rules.

Agents. Each one asks its own model through the model registry.

- ``script`` runs first and owns no rule. It writes the scenes from the brief, each with a
  location and an estimated shoot time in minutes.
- ``budget`` owns ``location_budget``. It moves a scene to a cheaper location when the
  current one costs more than the location allowance.
- ``shots`` owns ``script_drift`` and ``shoot_day``. It assigns every scene to a shoot day.

Rules. The rules read the scenes, the budget decisions and the shot plan, and raise a
conflict when:

- ``location_budget``: a scene's location fee is above the allowance.
- ``shoot_day``: the shots scheduled for one day total more minutes than a working day.
- ``script_drift``: a scene has no shots, or its shots were planned before the scene's
  latest change. Each scene has a revision number that goes up when its location changes.
  Each shot records the revision it was planned from.

A conflict goes to the agent that owns it, which runs again with the conflict in its
prompt. Moving a scene's location raises its revision, so the shot list is then flagged as
stale and must be replanned. That takes more rounds, and the run keeps going until the rules
pass or the round limit is reached.

Run it without an API key: ``python -m examples.video_production --offline``.
"""

from examples.video_production.domain import (
    LOCATION_BUDGET,
    MAX_DAY_MINUTES,
    SCRIPT_DRIFT,
    SHOOT_DAY,
)
from examples.video_production.pipeline import ProductionResult, plan_production

__all__ = [
    "LOCATION_BUDGET",
    "MAX_DAY_MINUTES",
    "SCRIPT_DRIFT",
    "SHOOT_DAY",
    "ProductionResult",
    "plan_production",
]
