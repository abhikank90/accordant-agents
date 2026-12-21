"""Fake agents and rules for exercising the coordinator without any model or network."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from accordant_agents.agents import Message
from accordant_agents.conflicts import Conflict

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
    """Flags a conflict while the hotel and activity locations differ."""
    hotel = state.get("hotel_location")
    activity = state.get("activity_location")
    if hotel is None or activity is None or hotel == activity:
        return []
    return [
        Conflict(
            type="location",
            agents=("hotel", "experience"),
            evidence={"hotel": hotel, "activity": activity},
        )
    ]


def gap_rule(state: Mapping[str, Any]) -> list[Conflict]:
    """Flags a conflict while the gap between legs exceeds one hour."""
    gap = state.get("gap_minutes", 0)
    if gap <= 60:
        return []
    return [Conflict(type="timing", agents=("flight",), evidence={"gap_minutes": gap})]
