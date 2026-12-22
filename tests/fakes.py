"""Fake agents and rules for exercising the coordinator without any model or network."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from accordant_agents.agents import Message
from accordant_agents.conflicts import Conflict
from accordant_agents.models import ChatMessage, ModelResponse, TokenUsage

Respond = Callable[[Mapping[str, Any], Sequence[Message]], Any]


def _no_update(state: Mapping[str, Any], inbox: Sequence[Message]) -> Any:
    return {}


class FakeAgent:
    """An agent whose behaviour is a plain function of state and inbox."""

    def __init__(
        self,
        name: str,
        owns: Iterable[str] = (),
        *,
        model: str | None = None,
        respond: Respond = _no_update,
    ) -> None:
        self._name = name
        self._owns = set(owns)
        self.model = model
        self._respond = respond
        self.runs = 0
        self.inboxes: list[tuple[Message, ...]] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def owns(self) -> set[str]:
        return self._owns

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        self.runs += 1
        self.inboxes.append(tuple(inbox))
        result: Mapping[str, Any] = self._respond(state, inbox)
        return result


def take_when_messaged(key: str, value: Callable[[Mapping[str, Any]], Any]) -> Respond:
    """Respond with ``{key: value(state)}`` only when the inbox is not empty."""

    def respond(state: Mapping[str, Any], inbox: Sequence[Message]) -> Any:
        if inbox:
            return {key: value(state)}
        return {}

    return respond


def location_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """Flags a conflict while the agent_a and partner locations differ."""
    agent_a = state.get("location_a")
    partner = state.get("location_b")
    if agent_a is None or partner is None or agent_a == partner:
        return []
    return [
        Conflict(
            type="location",
            agents=("agent_a", "agent_c"),
            evidence={"agent_a": agent_a, "partner": partner},
        )
    ]


def gap_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """Flags a conflict while the gap between legs exceeds one hour."""
    gap = state.get("gap", 0)
    if gap <= 60:
        return []
    return [Conflict(type="timing", agents=("agent_b",), evidence={"gap": gap})]


class FakeModel:
    """A model client that returns a fixed reply and records every call."""

    def __init__(
        self,
        name: str = "fake-model",
        *,
        reply: str = "ok",
        usage: TokenUsage | None = None,
    ) -> None:
        self._name = name
        self.reply = reply
        self.usage = usage if usage is not None else TokenUsage(input_tokens=1, output_tokens=1)
        self.calls: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return self._name

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        self.calls.append(
            {"messages": tuple(messages), "max_tokens": max_tokens, "temperature": temperature}
        )
        return ModelResponse(text=self.reply, usage=self.usage, model=self._name)
