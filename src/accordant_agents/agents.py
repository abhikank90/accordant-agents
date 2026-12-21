"""The agent protocol and the messages a coordinator delivers to agents.

An agent owns one or more constraint types. When a conflict of an owned type is
detected, the coordinator routes it to that agent's inbox and re-runs the agent.
Model clients are not part of the core: an agent may expose an optional
``model`` attribute, which :func:`model_name` reads without requiring it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    """A message delivered to an agent's inbox during a refinement round."""

    model_config = ConfigDict(frozen=True)

    from_agent: str
    to_agent: str
    message_type: str
    content: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    round: int = Field(ge=1)


@runtime_checkable
class Agent(Protocol):
    """A unit of work that owns constraint types and returns a state update."""

    @property
    def name(self) -> str:
        """Unique name of the agent within one coordinator."""
        ...

    @property
    def owns(self) -> set[str]:
        """Constraint types this agent is responsible for resolving."""
        ...

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        """Read ``state`` and the messages in ``inbox``; return the keys to update."""
        ...


def model_name(agent: object) -> str | None:
    """Return the agent's optional ``model`` attribute, or ``None`` if absent."""
    value = getattr(agent, "model", None)
    return value if isinstance(value, str) else None
