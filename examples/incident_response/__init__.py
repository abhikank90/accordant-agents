"""Incident response: turn an outage report into a fix and a customer update, checked by rules.

The problem: during a live outage, the fix someone reaches for can break a change freeze,
roll out to every server at once, or come with a status update that breaks the promise
made to customers about when the next update arrives. Under pressure, people miss one of
these. This example runs three model-driven agents and checks their output with rules.

Agents. Each one asks its own model through the model registry.

- ``triage`` runs first and owns no rule. It reads the incident report and gives the
  severity, the affected service, and whether customers can see the problem.
- ``planner`` owns ``change_freeze`` and ``rollout_width``. It proposes the fix: a deploy,
  a rollback or a config change, with the percentage of servers in the first rollout stage.
- ``writer`` owns ``status_timing``. It drafts the customer status update and says when the
  next one will be posted.

Rules. The rules read the proposed fix and status and raise a conflict when:

- ``change_freeze``: a deploy targets a service that is under change freeze. Rollbacks
  are allowed.
- ``rollout_width``: a deploy's first stage covers more servers than the policy allows.
- ``status_timing``: the next update is promised later than the time promised to customers.

When a rule fires, the conflict goes to the agent that owns it. That agent is run again
with the conflict in its prompt, and it revises its output. The run stops when no rule
fires, or when the round limit is reached.

Run it without an API key: ``python -m examples.incident_response --offline``.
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
