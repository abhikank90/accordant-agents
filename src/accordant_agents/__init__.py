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
from accordant_agents.cost import (
    CostSummary,
    CostTracker,
    Price,
    PriceTable,
    Totals,
    UsageRecord,
)
from accordant_agents.errors import (
    CoordinationError,
    DuplicateModelError,
    MissingDependencyError,
    OwnershipError,
    RuleError,
    UnknownModelError,
)
from accordant_agents.events import (
    Event,
    EventBus,
    EventKind,
    JsonLogSink,
    MemorySink,
    Sink,
    observe_costs,
    run_scope,
)
from accordant_agents.lifecycle import (
    ConvergenceSummary,
    LifecycleDelta,
    LifecycleRecord,
    LifecycleTracker,
    Status,
)
from accordant_agents.models import (
    ChatMessage,
    ModelClient,
    ModelRegistry,
    ModelResponse,
    TokenUsage,
)

__version__ = "0.1.0"

__all__ = [
    "COORDINATOR_NAME",
    "Agent",
    "ChatMessage",
    "Conflict",
    "ConvergenceSummary",
    "CoordinationError",
    "Coordinator",
    "CostSummary",
    "CostTracker",
    "DuplicateModelError",
    "Event",
    "EventBus",
    "EventHook",
    "EventKind",
    "JsonLogSink",
    "LifecycleDelta",
    "LifecycleRecord",
    "LifecycleTracker",
    "MemorySink",
    "Message",
    "MissingDependencyError",
    "Mode",
    "ModelClient",
    "ModelRegistry",
    "ModelResponse",
    "OwnershipError",
    "Price",
    "PriceTable",
    "Rule",
    "RuleError",
    "RunResult",
    "Sink",
    "Status",
    "TokenUsage",
    "Totals",
    "UnknownModelError",
    "UsageRecord",
    "__version__",
    "model_name",
    "normalize_text",
    "normalize_value",
    "observe_costs",
    "run_scope",
]
