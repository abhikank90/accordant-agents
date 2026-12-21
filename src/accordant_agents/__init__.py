"""Deterministic multi-agent coordination for Python."""

from accordant_agents.agents import Agent, Message, model_name
from accordant_agents.conflicts import Conflict, normalize_text, normalize_value
from accordant_agents.coordinator import (
    COORDINATOR_NAME,
    Coordinator,
    EventHook,
    Mode,
    Rule,
    RunResult,
)
from accordant_agents.errors import CoordinationError, OwnershipError, RuleError
from accordant_agents.lifecycle import (
    ConvergenceSummary,
    LifecycleDelta,
    LifecycleRecord,
    LifecycleTracker,
    Status,
)

__version__ = "0.1.0"

__all__ = [
    "COORDINATOR_NAME",
    "Agent",
    "Conflict",
    "ConvergenceSummary",
    "CoordinationError",
    "Coordinator",
    "EventHook",
    "LifecycleDelta",
    "LifecycleRecord",
    "LifecycleTracker",
    "Message",
    "Mode",
    "OwnershipError",
    "Rule",
    "RuleError",
    "RunResult",
    "Status",
    "__version__",
    "model_name",
    "normalize_text",
    "normalize_value",
]
