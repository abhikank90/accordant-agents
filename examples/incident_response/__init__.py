"""Incident response: turn an outage report into a fix and a customer update, checked by rules.

The scenario. A checkout service starts returning errors for about a fifth of requests. An
on-call engineer must decide what to ship, and the company must tell customers what is
happening and when they will hear again. Both decisions are made in minutes, under pressure,
and each can go wrong in a way that makes the outage worse or breaks a promise.

The problem this example solves. Three things must hold at once, and people miss one of them
under pressure:

1. The fix must respect the change freeze. Some services are frozen during a sensitive
   period, and a deploy to a frozen service needs a much higher bar than an incident.
2. The fix must roll out gradually. A first stage covering every server turns a bad fix
   into a larger outage. The policy caps the first stage, here at 10% of servers.
3. The customer update must keep the timing promise. If customers were told "next update
   within 30 minutes", a status post that says "60 minutes" breaks trust even when the
   engineering work is right.

The agents. Each one asks its own model through the model registry, reads the shared state,
and returns the part of the state it owns. No two agents write the same key.

- ``triage`` runs first, before the coordinated agents, and owns no rule. It reads the
  report and returns the severity (sev1 to sev3), the affected service, and whether
  customers can see the problem. Later agents read this triage.
- ``planner`` owns ``change_freeze`` and ``rollout_width``. It returns one fix: an action
  (deploy, rollback or config change), the service, the first-stage rollout percentage, and
  a one-line summary.
- ``writer`` owns ``status_timing``. It returns the customer status message and the number
  of minutes until the next update.

The rules. Each rule reads the state and returns conflicts. They are plain functions, so the
same input always gives the same conflicts.

- ``change_freeze`` fires when the fix is a deploy to a service on the freeze list. A
  rollback to a frozen service is allowed, because it restores the known-good state.
- ``rollout_width`` fires when a deploy's first stage is above the policy percentage.
  Rollbacks are not checked, because they are not a rollout.
- ``status_timing`` fires when the proposed next-update time is later than the promised time.
  Equal to the promise is allowed.

How a run goes. The coordinator runs the planner and the writer once against the triage. It
then runs every rule on the result. Each conflict is sent to the agent that owns its rule,
and that agent runs again with the conflict in its prompt and revises its output. The run
stops when no rule fires, or after four rounds.

The demo. The offline demo sets ``checkout`` as frozen and promises an update within 30
minutes. In round 1 the planner proposes a 50% deploy to checkout. That breaks the freeze and
the rollout width, so two conflicts go to the planner. The writer drafts a 60-minute update,
which breaks the promise, so one conflict goes to the writer. In round 2 the planner proposes
a rollback, which the freeze allows, and the writer commits to 30 minutes. Nothing fires, so
the run converges in two rounds.

Run it without an API key: ``python -m examples.incident_response --offline``. The scripted
replies in ``offline.py`` stand in for the models. They show how a run is shaped, and do not
test a model's judgement.
"""

from examples.incident_response.domain import (
    CHANGE_FREEZE,
    ROLLOUT_WIDTH,
    STATUS_TIMING,
    FixPlan,
    StatusUpdate,
    Triage,
)
from examples.incident_response.pipeline import IncidentResult, handle_incident

__all__ = [
    "CHANGE_FREEZE",
    "ROLLOUT_WIDTH",
    "STATUS_TIMING",
    "FixPlan",
    "IncidentResult",
    "StatusUpdate",
    "Triage",
    "handle_incident",
]
