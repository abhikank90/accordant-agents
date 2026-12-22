"""Observability events, the event bus, and the default JSON-logging sink.

Every event has a kind, a timestamp, and optional fields that are filled when
they apply: run id, round, agent, constraint type, conflict fingerprint,
duration, model, token counts, and cost. Kind-specific details go in
``attributes``.

Prompts and model outputs are withheld by default. The bus removes them before
any sink sees an event, unless the bus was created with ``capture_content=True``.
That applies to every sink, including user sinks, so one setting governs them
all.

Sinks receive events through a single ``handle`` method. A sink that raises does
not stop the run or the other sinks; the failure is logged.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from accordant_agents.cost import CostTracker, UsageRecord
from accordant_agents.models import ChatMessage, ModelResponse

_logger = logging.getLogger("accordant_agents.events")


class EventKind(str, Enum):
    """What happened. Values are stable and used as log and span names."""

    RUN_STARTED = "run_started"
    RUN_FINISHED = "run_finished"
    ROUND_STARTED = "round_started"
    ROUND_FINISHED = "round_finished"
    AGENT_RUN = "agent_run"
    RULE_CHECK = "rule_check"
    CONFLICT_DETECTED = "conflict_detected"
    MESSAGE_ROUTED = "message_routed"
    RERUN = "rerun"
    LIFECYCLE_CHANGE = "lifecycle_change"
    ESCAPE_HATCH = "escape_hatch"
    MODEL_CALL = "model_call"
    CONFLICT_PROPOSED = "conflict_proposed"
    CONFLICT_CONFIRMED = "conflict_confirmed"
    CONFLICT_REJECTED = "conflict_rejected"


class Event(BaseModel):
    """One observable occurrence. Optional fields are set only where they apply."""

    model_config = ConfigDict(frozen=True)

    kind: EventKind
    run_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    round: int | None = None
    agent: str | None = None
    constraint_type: str | None = None
    fingerprint: str | None = None
    duration_s: float | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None
    currency: str | None = None
    prompt: str | None = None
    output: str | None = None
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


@dataclass(frozen=True)
class RunScope:
    """Run, round, and agent that the current task is working on."""

    run_id: str
    round: int | None
    agent: str | None


_current_scope: ContextVar[RunScope | None] = ContextVar("accordant_run_scope", default=None)


@contextmanager
def run_scope(run_id: str, round_num: int | None, agent: str | None) -> Iterator[RunScope]:
    """Make ``run_id``, ``round_num`` and ``agent`` current for the enclosed code.

    Model calls made inside the scope are attributed to it. Each asyncio task
    has its own context, so concurrent agents do not see each other's scope.
    """
    scope = RunScope(run_id=run_id, round=round_num, agent=agent)
    token = _current_scope.set(scope)
    try:
        yield scope
    finally:
        _current_scope.reset(token)


def current_scope() -> RunScope | None:
    """The scope in effect for the current task, if any."""
    return _current_scope.get()


class Sink(Protocol):
    """Receives events from an :class:`EventBus`."""

    def handle(self, event: Event) -> None:
        """Process one event."""
        ...


class JsonLogSink:
    """Writes each event as one JSON line to a logger.

    The default sink. Events are logged at ``level`` (INFO by default) on the
    ``accordant_agents.events`` logger, so nothing appears unless logging is
    configured to show INFO.
    """

    def __init__(self, logger: logging.Logger | None = None, *, level: int = logging.INFO) -> None:
        self._logger = logger if logger is not None else _logger
        self._level = level

    def handle(self, event: Event) -> None:
        if self._logger.isEnabledFor(self._level):
            self._logger.log(self._level, event.model_dump_json(exclude_none=True))


class MemorySink:
    """Keeps events in a list. Useful in tests and for inspecting a run."""

    def __init__(self) -> None:
        self._events: list[Event] = []

    def handle(self, event: Event) -> None:
        self._events.append(event)

    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(self._events)

    def of_kind(self, kind: EventKind) -> tuple[Event, ...]:
        return tuple(event for event in self._events if event.kind is kind)


class EventBus:
    """Delivers events to sinks, withholding prompt and output text by default.

    With no ``sinks`` argument the bus uses :class:`JsonLogSink`. Passing
    ``sinks`` replaces that default entirely.
    """

    def __init__(
        self,
        sinks: Sequence[Sink] | None = None,
        *,
        capture_content: bool = False,
    ) -> None:
        self._sinks: list[Sink] = list(sinks) if sinks is not None else [JsonLogSink()]
        self._capture_content = capture_content

    @property
    def capture_content(self) -> bool:
        return self._capture_content

    @property
    def sinks(self) -> tuple[Sink, ...]:
        return tuple(self._sinks)

    def add_sink(self, sink: Sink) -> None:
        self._sinks.append(sink)

    def emit(self, event: Event) -> None:
        if not self._capture_content and (event.prompt is not None or event.output is not None):
            event = event.model_copy(update={"prompt": None, "output": None})
        for sink in self._sinks:
            try:
                sink.handle(event)
            except Exception:
                _logger.exception("event sink %r failed; continuing", sink)


def observe_costs(bus: EventBus, tracker: CostTracker) -> None:
    """Publish a :attr:`EventKind.MODEL_CALL` event for every call the tracker records.

    The event takes its run id and round from the current :func:`run_scope`, so
    a call made inside a coordinated run is attributed to that run and round.
    """

    def publish(
        record: UsageRecord,
        messages: Sequence[ChatMessage],
        response: ModelResponse,
        duration_s: float,
    ) -> None:
        scope = current_scope()
        bus.emit(
            Event(
                kind=EventKind.MODEL_CALL,
                run_id=scope.run_id if scope is not None else None,
                round=scope.round if scope is not None else None,
                agent=record.agent,
                model=record.model,
                duration_s=duration_s,
                input_tokens=record.usage.input_tokens,
                output_tokens=record.usage.output_tokens,
                cost=tracker.cost_of(record.model, record.usage),
                currency=tracker.prices.currency,
                prompt=_render_prompt(messages),
                output=response.text,
            )
        )

    tracker.add_observer(publish)


def _render_prompt(messages: Sequence[ChatMessage]) -> str:
    return "\n".join(f"{m.role}: {m.content}" for m in messages)
