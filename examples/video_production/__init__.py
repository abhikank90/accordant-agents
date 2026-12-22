"""Video production: a script, a shot list and a budget for one short film, checked by rules.

The scenario. A small crew is making a short film from a one-page brief: a harbour chase and
a rooftop finale, shot in one week. The producer has a location allowance, and each location
has a fee. The shot list must fit into working days. The script will change during the
planning, and the shot list must follow those changes.

The problem this example solves. Three things go wrong in planning, and each is easy to miss
in a spreadsheet:

1. A scene needs a location the budget cannot cover. Here the harbour costs 1200 and the
   allowance is 500, so a scene set there is unaffordable as written.
2. A shoot day runs too long. Shots are planned in days, and a day with more than 600 minutes
   of shooting is not realistic for a crew.
3. A script change is never picked up. When a scene moves to another location, its shots must
   be planned again. Otherwise the crew shoots a version of the scene that no longer exists.

The agents. Each one asks its own model through the model registry, reads the shared state,
and returns the part of the state it owns.

- ``script`` runs first and owns no rule. It writes the scenes from the brief. Each scene has
  an id, a location from the fee table, and an estimated shoot time in minutes.
- ``budget`` owns ``location_budget``. When a scene's location costs more than the allowance,
  it moves that scene to a cheaper location. It returns a map from scene id to new location.
- ``shots`` owns ``script_drift`` and ``shoot_day``. It assigns every scene to a shoot day and
  records, for each shot, the script revision it was planned from. The minutes come from the
  scene, not from the model, so the model cannot change them.

The rules. Each rule reads the state and returns conflicts.

- ``location_budget`` fires for each scene whose location fee is above the allowance. The
  conflict is about that scene, so the budget agent can fix each one separately.
- ``shoot_day`` fires for each day whose shots total more than the working-day limit.
- ``script_drift`` fires for each scene that has no shots, or whose shots were planned from
  an older revision. A scene's revision goes up when the budget agent moves it. This is the
  check that catches a script change the shot list never picked up.

How a run goes. The script runs first. The coordinator then runs the budget and shot agents
and checks the rules. A conflict goes to its owner, which runs again with the conflict in its
prompt. Moving a scene raises its revision, so the shot list is then stale and the drift
rule fires on the next round. The run stops when the rules pass, or after five rounds.

The demo. The brief has an opening at the harbour (320 minutes), a chase in the studio (240
minutes), and a finale at the harbour (300 minutes). In round 1 both harbour scenes break
the allowance, and all shots on day 1 total 860 minutes, over the 600-minute day. Those three
conflicts go out. In round 2 the budget agent moves the opening and the finale to the rooftop,
and the shot agent splits the days. The moves raise two scene revisions, so round 2 reports
two drift conflicts. Round 3 replans the shots against the new revisions, and nothing fires.
The run converges in three rounds.

Run it without an API key: ``python -m examples.video_production --offline``. The scripted
replies in ``offline.py`` stand in for the models. They show how a run is shaped, and do not
test a model's judgement.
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
