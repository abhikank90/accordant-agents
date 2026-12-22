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

bus = EventBus([JsonLogSink(), MemorySink()])           # replaces the default sinks
bus = EventBus(capture_content=True)                    # opt in to prompts and outputs
coordinator = Coordinator(agents, rules, bus=bus)
```

OpenTelemetry spans are optional. Install the `otel` extra and pass the sink
the tracer you configured:

```python
from accordant_agents.otel import OpenTelemetrySink

bus = EventBus([OpenTelemetrySink(tracer)])
```

## Development

```bash
ruff check .
ruff format --check .
mypy --strict src
pytest --cov
```

All four must pass before a change is merged. See [CONTRIBUTING.md](CONTRIBUTING.md).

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
