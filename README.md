# accordant-agents

**Deterministic multi-agent coordination for Python.**

`accordant-agents` coordinates several agents that work on one shared plan. Each agent
owns the constraints it is responsible for. Rules check the plan for violations, and a
coordinator sends each violation to the agent that owns it, re-running only that agent
until the plan is consistent or a round limit is reached. Every step is recorded as a
typed event, so a run can be inspected, compared and replayed.

> **Status: 0.1.0, pre-release.** The API may change before 1.0. The package is not yet
> published to PyPI.

## The problem

Several agents, each doing its part well, can still produce a plan that breaks a rule
nobody checked. A travel plan can fit the flight budget and exceed the total budget. A
renovation schedule can start tiling before the plumbing is done. An incident fix can
ship to a frozen service while the status update promises a timeline it cannot keep.

Asking one model to get everything right in one pass is fragile, and it is hard to tell
afterwards why a plan was accepted. accordant-agents makes the checks explicit. Each
violation is a typed conflict with evidence, each fix is routed to an owner, and each
round is recorded.

## What it does

- **Agents own constraint types.** Every constraint type has exactly one owning agent.
  The coordinator checks ownership when it is built.
- **Rules find conflicts.** A rule is a function from the shared state to a list of
  conflicts. Each conflict has a stable fingerprint, so the same violation is recognised
  across rounds.
- **Conflicts are routed to their owners.** Only the owners of open conflicts run again
  (`targeted` mode, the default). `full_rerun` and `broadcast` modes are also available,
  and an escape hatch re-runs everyone when many agents are flagged at once.
- **Lifecycle tracking.** Each conflict is tracked as new, persisting, resolved or
  reopened. The run reports open conflicts per round and the round it converged.
- **Pluggable models per agent.** An agent names its model, and a registry maps names to
  clients. Clients exist for Anthropic, OpenAI-compatible servers and LangChain chat
  models, and you can add your own. Agents that use no model need no registry entry.
- **Optional LLM-proposed conflicts.** A model can propose conflicts that no rule encodes.
  A deterministic validator confirms or rejects each one before it reaches the coordinator.
- **Observability.** Runs publish typed events, which can be logged as JSON, kept in
  memory, sent to OpenTelemetry, or printed by the CLI. Prompts and outputs are withheld
  unless you opt in. Model cost can be tracked per agent and per model.

The core depends only on the standard library and `pydantic`.

## Installation

The package is not yet published to PyPI. Install from a source checkout:

```bash
git clone https://github.com/abhikank90/accordant-agents.git
cd accordant-agents
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Requires Python 3.10 or newer. Optional integrations are extras:

| Extra        | Purpose                          |
| ------------ | -------------------------------- |
| `anthropic`  | Anthropic API adapter            |
| `openai`     | OpenAI API adapter               |
| `langchain`  | LangChain chat model adapter     |
| `otel`       | OpenTelemetry tracing sink       |
| `dev`        | pytest, ruff, mypy and coverage  |

Install only the extras you use. Nothing reads an API key unless you pass one in.

## Usage

A coordinator takes agents, a mapping from constraint type to rules, and the initial
state. This program runs without any model or key:

```python
import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

from accordant_agents import Conflict, Coordinator, Message


class Planner:
    name = "planner"
    owns = {"budget_breach"}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> dict[str, Any]:
        # Only the planner may change the cost, so it is the one that fixes a breach.
        if state["cost"] > state["budget"]:
            return {"cost": state["budget"]}
        return {}


def budget_rule(state: Mapping[str, Any]) -> list[Conflict]:
    if state["cost"] > state["budget"]:
        return [
            Conflict(
                type="budget_breach",
                agents=("planner",),
                evidence={"cost": state["cost"], "budget": state["budget"]},
            )
        ]
    return []


async def main() -> None:
    coordinator = Coordinator([Planner()], {"budget_breach": [budget_rule]})
    result = await coordinator.run({"cost": 1200, "budget": 1000})
    print(result.final_state["cost"], result.rounds)


asyncio.run(main())
```

`result` is a `RunResult` with the final state, the number of rounds, the conflicts and
re-runs of each round, and a `lifecycle` summary.

## Quickstart (offline, no API key)

From a source checkout, run the incident response example:

```bash
accordant run examples/incident_response
```

The example uses scripted model replies, so it needs no key and no network. The command
prints the event trace and then a summary:

```text
running incident_response (offline)
run_started
round_started          round=1
agent_run              round=1 agent=planner
agent_run              round=1 agent=writer
rule_check             round=1 type=change_freeze
conflict_detected      round=1 agent=planner type=change_freeze fingerprint=e2106a41
...
message_routed         round=2 agent=planner type=change_freeze fingerprint=e2106a41
rerun                  round=2 agent=planner
rerun                  round=2 agent=writer
...
run_finished           round=2
triage: {'severity': 'sev1', 'service': 'checkout', 'customer_facing': True}
fix: {'action': 'rollback', 'service': 'checkout', 'rollout_percent': 0, 'summary': 'Roll back checkout to the previous release.'}
status: {'message': 'We are rolling back checkout. The next update follows shortly.', 'next_update_minutes': 30}
rounds: 2  converged: True
```

Round 1 flags three conflicts: a deploy to a frozen service, a rollout wider than policy,
and a status update that breaks the promised update time. The planner and the writer
revise in round 2, and the run converges. The command exits with 0 when the run converges
and 1 when it does not.

The CLI loads the examples from the checkout, so run it from the repository root. Add
`--live` and set `EXAMPLE_MODEL` to use a real model (see [Examples](#examples)).

## Examples

Four runnable examples show the library on different problems. Each one opens its module
with the scenario, the agents, the rules and a walkthrough of its demo run. Each example
runs offline by default. The examples are listed in the order we recommend reading them.

1. **[Incident response](examples/incident_response/__init__.py).** A checkout service
   fails for a fifth of requests. The fix must respect a change freeze and roll out to a
   small first stage, and the customer update must keep the timing it promised. A triage
   step reads the report, a planner owns the freeze and rollout rules, and a writer owns
   the timing rule. *Solves:* a fix and a status update that are each sensible alone but
   break policy together.

2. **[Video production](examples/video_production/__init__.py).** A short film is planned
   from a script with scene revisions. A budget agent owns location fees, and a shot-list
   agent owns shoot-day length and shot lists that must follow the latest script. *Solves:*
   shot lists that quietly fall behind script changes, and days that run past their limit.

3. **[Travel](examples/travel/__init__.py).** A trip planner rebuilt from Voyager-TPF. An
   intent agent reads the request, a flight agent picks the cheapest option, and a hotel
   agent owns the budget rule, choosing the best-rated hotel under half the budget and the
   cheapest one if none fits. *Solves:* a plan whose parts each look reasonable but exceed
   the total budget.

4. **[Home renovation](examples/home_renovation/__init__.py).** A design, a trade schedule
   and a cost estimate. Rules check the building clearance, the order of trades and the
   materials budget. *Solves:* schedules that start a trade before its prerequisite and
   material choices that overrun the budget.

The three model-driven examples use scripted replies offline. To run one live, install the
`anthropic` extra, set `ANTHROPIC_API_KEY`, and set `EXAMPLE_MODEL` to a model your account
can use:

```bash
EXAMPLE_MODEL=<your model> accordant run examples/video_production --live
```

The travel example's inventory is synthetic (`examples/travel/sample_inventory.json`).
Voyager-TPF's recorded fixtures are not included; see [Development](#development) for the
parity test.

## Documentation

- [docs/concepts.md](docs/concepts.md): agents, rules, conflicts, fingerprints, the
  coordination loop, lifecycle and determinism.
- [docs/observability.md](docs/observability.md): the event kinds, sinks, content
  withholding, costs and OpenTelemetry.
- [docs/model-map.md](docs/model-map.md): naming a model per agent, the registry,
  providers, your own client and cost tracking.
- [docs/api.md](docs/api.md): API reference, generated from the docstrings by
  `scripts/build_api_docs.py`.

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

Do not commit keys. Use environment variables or your own secret store. See
[docs/model-map.md](docs/model-map.md).

## Observability

The coordinator publishes typed events: run and round boundaries, agent runs, rule checks,
conflicts, routed messages, re-runs, lifecycle changes, the escape hatch and model calls.
By default they are written as one JSON line each to the `accordant_agents.events` logger
at INFO:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

Prompts and model outputs are withheld from every sink unless you opt in:

```python
from accordant_agents import Coordinator, EventBus, JsonLogSink, MemorySink

bus = EventBus([JsonLogSink(), MemorySink()])  # replaces the default sinks
coordinator = Coordinator(agents, rules, bus=bus)  # `agents` and `rules` as in Usage

bus = EventBus(capture_content=True)  # opt in to prompts and outputs
```

OpenTelemetry spans are optional. Install the `otel` extra and pass the sink the tracer
you configured:

```python
from accordant_agents.otel import OpenTelemetrySink

bus = EventBus([OpenTelemetrySink(tracer)])
```

See [docs/observability.md](docs/observability.md) for every event kind.

## Hybrid detection

A model can propose conflicts that no rule encodes, but it never decides what counts as
a conflict. `HybridDetector` asks a model for candidate conflicts as JSON, then checks each
one with a deterministic validator. Only validated conflicts reach the coordinator, and
they are built from the state, so their fingerprints do not depend on the model's wording.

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
        RuleBackedValidator({"location": [location_rule]}),  # `location_rule` is yours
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
"suggested_rule", "confidence"}`. A reply that is not valid JSON, or that does not match
that schema, is rejected whole, and the run continues without it. A candidate whose type
has no validator is rejected, and so is one that a validator cannot derive from the state,
even when the model is confident. `RuleBackedValidator` confirms only when one of its rules
fires on the current state. `SumLimitValidator` confirms when the named state values sum
to more than the limit.

Confirmed conflicts merge into the round's conflicts after the rules run. Duplicates are
removed by fingerprint, and rule conflicts come first. Without `hybrid=`, no model is
called and the coordinator behaves as before.

The detector publishes `conflict_proposed`, `conflict_confirmed` and `conflict_rejected`
events, each with a `call_id` attribute that ties it to its model call. Token counts and
cost are on the `model_call` event, so sum cost from those. Proposal wording is withheld
unless `capture_content=True`.

## Development

```bash
ruff check .
ruff format --check .
mypy --strict src tests examples
pytest --cov
```

All four must pass before a change is merged. Coverage of the core package must stay at
or above 90%; the examples are excluded from the coverage figure. See
[CONTRIBUTING.md](CONTRIBUTING.md).

The travel parity test (`tests/examples/test_travel_parity.py`) is skipped unless
`VOYAGER_TPF_FIXTURES` names a Voyager-TPF `fixtures/live_inventory` directory. Set it to
run the test against your own checkout. No fixture data is shipped with this repository.

To regenerate the API reference after changing a docstring:

```bash
python scripts/build_api_docs.py
```

## Where it came from

This library is generalized from the coordination layer of **Voyager-TPF**, which
introduced typed conflict detection, targeted peer feedback, and reproducible replay for
multi-agent LLM systems.

- Voyager-TPF archive: <https://doi.org/10.5281/zenodo.24767090>
- Voyager-TPF source: <https://github.com/abhikank90/voyager-tpf>

## Citing

If you use this software, please cite the Voyager-TPF archive it derives from and this
repository. Machine-readable metadata is in [CITATION.cff](CITATION.cff) and
[codemeta.json](codemeta.json).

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
