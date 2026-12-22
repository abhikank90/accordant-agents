"""OpenTelemetry sink (optional extra ``otel``).

Each coordinated run becomes one root span, ``accordant.run``. Timed events
(agent runs, rule checks, rounds, model calls) become child spans whose length
equals their measured duration. Untimed events (conflicts, routed messages,
re-runs, lifecycle changes, escape hatches) are recorded as span events on the
run's root span.

The OpenTelemetry API is imported only when the sink is created. The core does
not depend on it.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from accordant_agents._optional import load_provider
from accordant_agents.events import Event, EventKind

_RUN_SPAN = "accordant.run"
_PRIMITIVES = (str, int, float, bool)
_STANDARD_FIELDS = (
    "run_id",
    "round",
    "agent",
    "constraint_type",
    "fingerprint",
    "duration_s",
    "model",
    "input_tokens",
    "output_tokens",
    "currency",
)


class OpenTelemetrySink:
    """Turns coordinator events into OpenTelemetry spans.

    Pass a ``tracer`` to control where spans go (for example, one built from a
    configured provider). Without one, the global tracer named ``tracer_name``
    is used.

    Prompts and outputs appear on spans only if the event bus was created with
    ``capture_content=True``; the bus removes them otherwise.
    """

    def __init__(self, tracer: Any | None = None, *, tracer_name: str = "accordant_agents") -> None:
        self._trace = load_provider("opentelemetry.trace", "otel")
        self._tracer = tracer if tracer is not None else self._trace.get_tracer(tracer_name)
        self._runs: dict[str, Any] = {}

    def handle(self, event: Event) -> None:
        if event.kind is EventKind.RUN_STARTED:
            self._start_run(event)
        elif event.kind is EventKind.RUN_FINISHED:
            self._finish_run(event)
        elif event.duration_s is not None:
            self._timed_span(event)
        else:
            self._point_event(event)

    def _start_run(self, event: Event) -> None:
        span = self._tracer.start_span(
            _RUN_SPAN,
            start_time=_nanos(event.timestamp),
            attributes=_attributes(event),
        )
        if event.run_id is not None:
            self._runs[event.run_id] = span

    def _finish_run(self, event: Event) -> None:
        span = self._runs.pop(event.run_id, None) if event.run_id is not None else None
        if span is None:
            return
        span.set_attributes(_attributes(event))
        span.end(end_time=_nanos(event.timestamp))

    def _timed_span(self, event: Event) -> None:
        end = _nanos(event.timestamp)
        start = end - int((event.duration_s or 0.0) * 1_000_000_000)
        span = self._tracer.start_span(
            _span_name(event.kind),
            context=self._context_for(event.run_id),
            start_time=start,
            attributes=_attributes(event),
        )
        span.end(end_time=end)

    def _point_event(self, event: Event) -> None:
        parent = self._runs.get(event.run_id) if event.run_id is not None else None
        if parent is not None:
            parent.add_event(
                _span_name(event.kind),
                attributes=_attributes(event),
                timestamp=_nanos(event.timestamp),
            )
            return
        # Not inside a tracked run: keep the event as a zero-length span.
        span = self._tracer.start_span(
            _span_name(event.kind),
            start_time=_nanos(event.timestamp),
            attributes=_attributes(event),
        )
        span.end(end_time=_nanos(event.timestamp))

    def _context_for(self, run_id: str | None) -> Any | None:
        if run_id is None:
            return None
        parent = self._runs.get(run_id)
        if parent is None:
            return None
        return self._trace.set_span_in_context(parent)


def _span_name(kind: EventKind) -> str:
    return f"accordant.{kind.value}"


def _nanos(timestamp: datetime) -> int:
    return int(timestamp.timestamp() * 1_000_000_000)


def _attributes(event: Event) -> dict[str, Any]:
    out: dict[str, Any] = {"accordant.kind": event.kind.value}
    for field in _STANDARD_FIELDS:
        value = getattr(event, field)
        if value is not None:
            out[f"accordant.{field}"] = value
    if event.cost is not None:
        out["accordant.cost"] = str(event.cost)
    for key, value in event.attributes.items():
        out[f"accordant.{key}"] = value if isinstance(value, _PRIMITIVES) else json.dumps(value)
    if event.prompt is not None:
        out["accordant.prompt"] = event.prompt
    if event.output is not None:
        out["accordant.output"] = event.output
    return out
