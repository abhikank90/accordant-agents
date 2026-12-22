# accordant-agents

accordant-agents lets several agents work on one plan without stepping on each other.
Each agent is responsible for a kind of constraint, such as the budget, the change freeze
or the order of trades. Rules check the shared plan and report anything that breaks a
constraint. The library sends each problem to the agent that owns it and reruns only that
agent, until the plan is consistent or the rounds run out.

You'd reach for it when every part of a plan looks fine on its own but the whole still
breaks a rule nobody checked. A trip can fit the flight budget and still blow the total.
A renovation schedule can start tiling before the plumbing is finished. Asking one model to
get everything right in a single pass works until it doesn't, and afterwards it's hard to
say why a plan was accepted. Here each problem is a named conflict with its evidence, each
fix has an owner, and every round is recorded, so you can read a run back or compare two.

The coordination itself is deterministic and makes no network calls. The core needs only
the standard library and pydantic. Models are optional, and each agent can use a different
provider. The project is version 0.1.0 and still pre-release, so expect the API to change
before 1.0. It is not on PyPI yet, so install it from a checkout.

For the longer explanations, see [concepts](docs/concepts.md),
[observability](docs/observability.md), the [model map](docs/model-map.md) and the
[API reference](docs/api.md).

## Install

From a checkout, with Python 3.10 or newer:

```bash
git clone https://github.com/abhikank90/accordant-agents.git
cd accordant-agents
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Optional extras add model providers and tracing. Install only the ones you use, and
nothing reads an API key unless you pass one in:

| Extra        | What it adds                     |
| ------------ | -------------------------------- |
| `anthropic`  | Anthropic API adapter            |
| `openai`     | OpenAI API adapter               |
| `langchain`  | LangChain chat model adapter     |
| `otel`       | OpenTelemetry tracing sink       |
| `dev`        | pytest, ruff, mypy and coverage  |

## Usage

You give a coordinator your agents, a mapping from constraint type to rules, and the
starting state. This program runs with no model and no key:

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

`run` returns a `RunResult`. It holds the final state, the number of rounds, the conflicts
and reruns for each round, and a `lifecycle` summary.

## Quickstart

From the repository root, run the incident response example. It uses scripted model
replies, so it needs no key and no network:

```bash
accordant run examples/incident_response
```

The command prints the event trace, then a summary:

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

In round 1 the run finds three conflicts: a deploy to a frozen service, a rollout wider than
policy, and a status update that breaks the promised update time. The planner and the
writer revise in round 2, and the run converges. The command exits with 0 when the run
converges and 1 when it doesn't.

The CLI loads the examples from the checkout, so run it from the repository root. To use a
real model instead, see the live note under the examples.

## Examples

There are four examples, each in its own folder. Each one opens its module with the
scenario, the agents, the rules and a walkthrough of its demo run. They run offline by
default. They're listed here in the order we suggest reading them.

1. **[Incident response](examples/incident_response/__init__.py).** A checkout service is
   failing for a fifth of requests. The fix has to respect a change freeze and roll out to
   a small first stage, and the customer update has to keep the timing it promised. A
   triage step reads the report, a planner owns the freeze and rollout rules, and a writer
   owns the timing rule. The point is that a fix and a status update can each be sensible
   and still break policy together.

2. **[Video production](examples/video_production/__init__.py).** A short film is planned
   from a script that gets revised. A budget agent owns location fees, and a shot-list agent
   owns shoot-day length and shot lists that must follow the latest script. The point is
   that shot lists can quietly fall behind script changes, and shoot days can run long.

3. **[Travel](examples/travel/__init__.py).** A trip planner rebuilt from Voyager-TPF. An
   intent agent reads the request, and a flight agent picks the cheapest option. A hotel
   agent owns the budget rule: it picks the best-rated hotel under half the budget, or the
   cheapest one if none fits. The point is a plan whose parts each look reasonable but
   that goes over the total budget.

4. **[Home renovation](examples/home_renovation/__init__.py).** A design, a trade schedule
   and a cost estimate. Rules check building clearance, the order of trades and the
   materials budget. The point is a schedule that starts a trade before its prerequisite
   is done, or material choices that overrun the budget.

To run an example with a real model, install the `anthropic` extra, set
`ANTHROPIC_API_KEY`, and set `EXAMPLE_MODEL` to a model your account can use:

```bash
EXAMPLE_MODEL=<your model> accordant run examples/video_production --live
```

The travel example's inventory is synthetic (`examples/travel/sample_inventory.json`).
Voyager-TPF's recorded fixtures aren't included; the parity test under Development
explains how to point it at your own copy.

## Models and cost

Each agent can use its own model from any provider. You build a client with your own key,
register it, and the agent refers to it by name. The examples above run offline, so this
section only matters when you connect a real model:

```python
from accordant_agents import ModelRegistry
from accordant_agents.adapters.openai_adapter import OpenAIClient

registry = ModelRegistry(
    [OpenAIClient("your-model-id", api_key="...", base_url="https://your-server.example/v1")]
)
client = registry.get("your-model-id")
```

Costs are only calculated for models you price. The package ships with an empty price
table, so you add your own prices:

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

Keep keys out of the repository. Use environment variables or your own secret store. More
on this is in the [model map](docs/model-map.md).

## Observability

The coordinator publishes typed events for each run, round, agent run, rule check,
conflict, routed message, rerun, lifecycle change, escape hatch and model call. By default
they go out as one JSON line each on the `accordant_agents.events` logger at INFO level:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

Prompts and model outputs stay out of every sink unless you turn that on:

```python
from accordant_agents import Coordinator, EventBus, JsonLogSink, MemorySink

bus = EventBus([JsonLogSink(), MemorySink()])  # replaces the default sinks
coordinator = Coordinator(agents, rules, bus=bus)  # `agents` and `rules` as in Usage

bus = EventBus(capture_content=True)  # opt in to prompts and outputs
```

OpenTelemetry tracing is optional. Install the `otel` extra and pass the sink the tracer
you've configured:

```python
from accordant_agents.otel import OpenTelemetrySink

bus = EventBus([OpenTelemetrySink(tracer)])
```

The [observability guide](docs/observability.md) lists every event kind.

## Hybrid detection

Sometimes a model can spot a problem that no rule encodes. `HybridDetector` asks a model
for candidate conflicts as JSON, then checks each one with a deterministic validator. Only
the validated ones reach the coordinator. Their fingerprints come from the state, not from
the model's wording, so they match across runs.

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

Each candidate is an object with `conflict_type`, `agents`, `hypothesis`, `evidence`,
`suggested_rule` and `confidence`. If a reply isn't valid JSON or doesn't match that
shape, the whole reply is thrown out and the run carries on without it. A candidate is
also rejected if no validator covers its type, or if its validator can't derive the
violation from the state, even when the model is confident. `RuleBackedValidator` confirms
a candidate only when one of its rules fires on the current state. `SumLimitValidator`
confirms when the named state values add up to more than the limit.

After the rules run each round, confirmed conflicts join that round's conflicts. Duplicates
are removed by fingerprint, and rule conflicts come first. Without `hybrid=`, no model is
called and the coordinator behaves as it always does.

The detector publishes `conflict_proposed`, `conflict_confirmed` and `conflict_rejected`
events, each with a `call_id` that ties it to its model call. Token counts and cost are on
the `model_call` event, so add up cost from those. The proposal wording is withheld unless
you set `capture_content=True`.

## Development

Run these before sending a change:

```bash
ruff check .
ruff format --check .
mypy --strict src tests examples
pytest --cov
```

All four must pass. Coverage of the core package must stay at or above 90%; the examples
aren't counted in that figure. See [CONTRIBUTING.md](CONTRIBUTING.md).

The travel parity test (`tests/examples/test_travel_parity.py`) is skipped unless
`VOYAGER_TPF_FIXTURES` points at a Voyager-TPF `fixtures/live_inventory` directory. Set it
to run the test against your own checkout. This repository ships no fixture data.

After you change a docstring, regenerate the API reference:

```bash
python scripts/build_api_docs.py
```

## Where it came from

accordant-agents is generalized from the coordination layer of **Voyager-TPF**, which
introduced typed conflict detection, targeted peer feedback and reproducible replay for
multi-agent LLM systems.

- Voyager-TPF archive: <https://doi.org/10.5281/zenodo.24767090>
- Voyager-TPF source: <https://github.com/abhikank90/voyager-tpf>

## Citing

If you use this software, please cite the Voyager-TPF archive it comes from, and this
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
