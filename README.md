# accordant-agents

**Deterministic multi-agent coordination for Python.**

`accordant-agents` is a small Python library for coordinating multiple agents
in a way that is repeatable: the same inputs and the same recorded decisions
produce the same run, so coordination behaviour can be inspected, replayed,
and compared.

> **Status: pre-alpha (0.1.0 scaffold).** The package currently provides the
> project skeleton and the `accordant` command only. The coordination layer is
> not implemented yet.

## Origin

This library is generalized from the coordination layer of **Voyager-TPF**,
which introduced typed conflict detection, targeted peer feedback, and
reproducible replay for multi-agent LLM systems.

- Voyager-TPF archive: <https://doi.org/10.5281/zenodo.24767090>
- Voyager-TPF source: <https://github.com/abhikank90/voyager-tpf>

## Installation

The package is not yet published to PyPI. Install from a source checkout:

```bash
git clone https://github.com/abhikank90/accordant-agents.git
cd accordant-agents
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Requires Python 3.10 or newer. The core dependency set is the standard library
plus `pydantic`. Optional integrations are available as extras:

| Extra        | Purpose                          |
| ------------ | -------------------------------- |
| `anthropic`  | Anthropic API adapter            |
| `openai`     | OpenAI API adapter               |
| `langchain`  | LangChain core integration       |
| `otel`       | OpenTelemetry tracing hooks      |
| `dev`        | pytest, ruff, and mypy           |

## Usage

```bash
accordant --version
```

## Models and cost

Build a client with your own key, register it, and name it from an agent:

```python
from accordant_agents import ModelRegistry
from accordant_agents.adapters.openai_adapter import OpenAIClient

registry = ModelRegistry(
    [OpenAIClient("your-model-id", api_key="...", base_url="https://your-server.example/v1")]
)
client = registry.get("your-model-id")
```

Costs are computed only for models you price. The package ships an empty price table:

```python
from decimal import Decimal
from accordant_agents import CostTracker, Price, PriceTable

prices = PriceTable()
prices.set(
    "your-model-id", Price(input_per_million=Decimal("1.00"), output_per_million=Decimal("4.00"))
)
tracker = CostTracker(prices)
tracked = tracker.track("planner", client)  # use `tracked` wherever the agent calls the model
```

Do not commit keys. Use environment variables or your own secret store.

## Observability

The coordinator publishes typed events (run, round, agent run, rule check,
conflict, routed message, re-run, lifecycle change, escape hatch, model call).
By default they are written as one JSON line each to the
`accordant_agents.events` logger at INFO:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

Prompts and model outputs are withheld from every sink unless you opt in:

```python
from accordant_agents import EventBus, JsonLogSink, MemorySink

bus = EventBus([JsonLogSink(), MemorySink()])  # replaces the default sinks
bus = EventBus(capture_content=True)  # opt in to prompts and outputs
coordinator = Coordinator(agents, rules, bus=bus)
```

OpenTelemetry spans are optional. Install the `otel` extra and pass the sink
the tracer you configured:

```python
from accordant_agents.otel import OpenTelemetrySink

bus = EventBus([OpenTelemetrySink(tracer)])
```

## Hybrid detection

An LLM can propose conflicts that no rule encodes, but it never decides what is a
conflict. `HybridDetector` asks a model for candidate conflicts as JSON, then checks
each one with a deterministic validator. Only validated conflicts reach the
coordinator, and they are built from the state, so their fingerprints do not depend
on the model's wording.

```python
from accordant_agents import (
    Coordinator,
    HybridDetector,
    RuleBackedValidator,
    SumLimitValidator,
)

detector = HybridDetector(
    client,  # any ModelClient, for example AnthropicClient(...)
    [
        RuleBackedValidator({"location": [location_rule]}),
        SumLimitValidator(
            "budget_breach",
            terms=["cost_a", "cost_b"],
            limit="budget",
            agents=["writer"],
        ),
    ],
    cost_tracker=tracker,  # optional: records usage under the detector's name
)

# Every hybrid constraint type needs an owner, as rule types do.
coordinator = Coordinator([planner, writer], rules, hybrid=detector)
```

Each candidate is `{"conflict_type", "agents", "hypothesis", "evidence",
"suggested_rule", "confidence"}`. A reply that is not valid JSON, or that does not
match that schema, is rejected whole, and the run continues without it. A candidate
of a type with no validator is rejected. A validator that cannot derive the violation
from the state rejects the candidate even when the model is confident. Validators
that confirm a conflict of another type are ignored. `RuleBackedValidator` confirms
only when one of its rules fires on the current state, and returns that rule's own
conflict. `SumLimitValidator` confirms when the sum of the named state values exceeds
a limit.

Each round, after the rules run, confirmed conflicts merge into the round's
conflicts. Duplicates are removed by fingerprint, and rule conflicts come first.
Without `hybrid=`, the coordinator behaves exactly as before, and no model is called.

The detector publishes `conflict_proposed`, `conflict_confirmed` and
`conflict_rejected` events. Each carries the model, tokens and cost of its call, plus
a `call_id` attribute. Because every candidate in one call repeats that call's
tokens and cost, sum model cost from the `model_call` events or deduplicate by
`call_id`. Proposal wording is withheld unless `capture_content=True`.

## Quickstart

From a checkout, run the incident response example offline. It uses scripted model
replies, so no API key is needed:

```bash
python -m examples.incident_response --offline
```

```text
triage: {'severity': 'sev1', 'service': 'checkout', 'customer_facing': True}
fix: {'action': 'rollback', 'service': 'checkout', 'rollout_percent': 0, 'summary': ...}
status: {'message': ..., 'next_update_minutes': 30}
rounds: 2  converged: True
```

Round 1 flags a deploy to a frozen service, a rollout wider than policy, and a
status update that promises the next update later than the users were promised.
The planner and the writer revise in round 2, and the run converges.

## Examples

Four runnable examples show the library on different problems. Each one opens its
module with the scenario, the agents, the rules and a walkthrough of its demo run.
Start with the module docstring, linked below.

- [`examples/incident_response`](examples/incident_response/__init__.py): triage, then a
  fix planner and a status writer. Rules check change freezes, rollout width and the
  timing promised to customers.

- [`examples/video_production`](examples/video_production/__init__.py): a script, then a
  budget agent and a shot-list agent. Rules check location fees, shoot-day length and
  shot lists that miss a script change.

- [`examples/travel`](examples/travel/__init__.py): a travel planner rebuilt from
  Voyager-TPF, with its budget arithmetic.

- [`examples/home_renovation`](examples/home_renovation/__init__.py): a design, then a
  scheduler and a cost agent. Rules check building clearance, trade order and the
  materials budget.

The three model-driven examples run offline with `--offline`, using scripted replies
(no API key). A live run needs the `anthropic` extra, `ANTHROPIC_API_KEY`, and
`EXAMPLE_MODEL` set to a model name your account can use:

```bash
EXAMPLE_MODEL=<your model> python -m examples.video_production
```

The travel example's inventory is synthetic (`examples/travel/sample_inventory.json`).
Voyager-TPF's recorded fixtures are not included. The parity test reads them from a
directory you point it at, as described under Development.

## Development

```bash
ruff check .
ruff format --check .
mypy --strict src tests examples
pytest --cov
```

All four must pass before a change is merged. See [CONTRIBUTING.md](CONTRIBUTING.md).

The travel parity test (`tests/examples/test_travel_parity.py`) is skipped unless
`VOYAGER_TPF_FIXTURES` names a Voyager-TPF `fixtures/live_inventory` directory. Set it
to run the test against your own checkout. No fixture data is shipped with this
repository.

## Citing

If you use this software, please cite the Voyager-TPF archive it derives from
and this repository. Machine-readable metadata is in
[CITATION.cff](CITATION.cff) and [codemeta.json](codemeta.json).

```bibtex
@software{kankanala_voyager_tpf,
  author  = {Kankanala, Abhishek Reddy},
  title   = {Voyager-TPF: Typed conflict detection, targeted peer feedback, and reproducible replay for multi-agent LLM systems},
  year    = {2026},
  doi     = {10.5281/zenodo.24767090},
  url     = {https://doi.org/10.5281/zenodo.24767090}
}
```

## License

MIT. See [LICENSE.txt](LICENSE.txt).
