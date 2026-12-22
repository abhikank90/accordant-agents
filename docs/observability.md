# Observability

The coordinator publishes typed events to an `EventBus`. The bus delivers each event to one or
more sinks. Publishing never changes a run's results. A sink that raises is logged and skipped,
and the run goes on.

## Events

Every event is an `Event` with these optional fields: `kind`, `run_id`, `timestamp`, `round`,
`agent`, `constraint_type`, `fingerprint`, `duration_s`, `model`, `input_tokens`,
`output_tokens`, `cost`, `currency`, `prompt`, `output` and `attributes`. A field is set only
where it applies.

`EventKind` values:

| Kind | Published when |
| --- | --- |
| `run_started`, `run_finished` | a run begins, and ends (with `status="error"` on failure) |
| `round_started`, `round_finished` | a round begins, and ends with its conflict count |
| `agent_run` | one agent finishes a run, with its duration and status |
| `rule_check` | one rule finishes, with the number of conflicts it produced |
| `conflict_detected` | a new conflict is found in a round, with its `source` (`rule` or `hybrid`) |
| `message_routed` | a conflict or critique is delivered to an agent's inbox |
| `rerun` | an agent is scheduled to run again |
| `lifecycle_change` | a conflict is new, reopened or resolved |
| `escape_hatch` | the escape hatch re-runs every agent |
| `model_call` | a tracked model call completes, with tokens and cost |
| `conflict_proposed`, `conflict_confirmed`, `conflict_rejected` | hybrid detection proposes a candidate, and its validator confirms or rejects it |

Hybrid events carry a `call_id` in their `attributes`, which ties each proposal, confirmation and
rejection back to the model call that produced it.

## Sinks

- `JsonLogSink` writes one JSON line per event to the `accordant_agents.events` logger at INFO.
  This is the default when no sinks are given.
- `MemorySink` keeps events in a list. Use it in tests, or to inspect a run in code.
- `OpenTelemetrySink` (install the `otel` extra) turns each run into a root span, `accordant.run`.
  Events that carry a duration become child spans, and other events are recorded on the run's
  span. Pass a tracer from your own provider, or it uses the tracer named `accordant_agents`.

```python
from accordant_agents import EventBus, JsonLogSink, MemorySink, Coordinator

memory = MemorySink()
bus = EventBus([JsonLogSink(), memory])
result = await Coordinator(agents, rules, bus=bus).run(state, run_id="run-42")
```

## Content

Prompts and model outputs are withheld from every sink by default, so logs and traces carry
counts, timings and conflict facts but no text. Set `capture_content=True` on the bus to include
them:

```python
bus = EventBus(capture_content=True)
```

## Costs

`observe_costs(bus, tracker)` publishes a `model_call` event for every call a `CostTracker`
records. Each event takes its run id and round from the current `run_scope`, so calls made
inside an agent are attributed to that agent. See [model-map.md](model-map.md) for the tracker.

## The CLI trace

`accordant run <example>` attaches a sink that prints one line per event, with the kind, round,
agent, constraint type and the first eight characters of the fingerprint. It then prints the
example's summary.

## Legacy hook

`Coordinator(event_hook=...)` still receives the coarser run-level notifications it received
before the event bus existed. New code should use the bus.
