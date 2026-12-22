# Model map

Each agent can use its own model, from any provider. The mapping has two parts. An agent names
its model in a `model` attribute. A `ModelRegistry` maps each name to a client. The coordinator
does not know about models, so agents that call models and agents that do not can be mixed
freely.

## Naming a model

```python
class PlannerAgent:
    model = "planner"  # the name the registry knows this agent's client by

    def __init__(self, registry):
        self._registry = registry

    @property
    def name(self) -> str:
        return "planner"

    @property
    def owns(self) -> frozenset[str]:
        return frozenset({"change_freeze"})

    async def run(self, state, inbox):
        client = self._registry.for_agent(self)  # None if the agent names no model
        ...
```

`for_agent(agent)` reads the `model` attribute. It returns `None` if the agent has no `model`,
and raises `UnknownModelError` if the name is not registered. This keeps the choice of model out
of the agent's logic. Swapping a provider means changing the registry, not the agents.

## Registering clients

```python
from accordant_agents import ModelRegistry
from accordant_agents.adapters.anthropic_adapter import AnthropicClient

registry = ModelRegistry()
registry.register(AnthropicClient("<your model name>"), name="planner")
registry.register(AnthropicClient("<your model name>"), name="writer")
```

`register(client, name=None)` uses `client.name` when no name is given. A name can be registered
once, and a second registration raises `DuplicateModelError`. `names()` lists the names, and
`in` tests membership.

## Providers

Each adapter is imported only when you use it, and each needs its own extra:

| Adapter | Extra | Constructor |
| --- | --- | --- |
| `AnthropicClient` | `anthropic` | `AnthropicClient(model, client=None, api_key=None, default_max_tokens=...)` |
| `OpenAIClient` | `openai` | `OpenAIClient(model, client=None, api_key=None, base_url=None)` |
| `LangChainClient` | `langchain` | `LangChainClient(chat_model, name=...)`, where `chat_model` has an async `ainvoke` |

`OpenAIClient` with `base_url` works with any OpenAI-compatible server. Clients are built with
your own keys. The package ships none.

## Your own provider

A model client is anything with a `name` property and an async `complete` method:

```python
from accordant_agents import ChatMessage, ModelResponse, TokenUsage


class EchoClient:
    @property
    def name(self) -> str:
        return "echo"

    async def complete(self, messages, *, max_tokens=None, temperature=None):
        text = messages[-1].content
        return ModelResponse(
            text=text, usage=TokenUsage(input_tokens=1, output_tokens=1), model="echo"
        )
```

Return the reply text and the token usage. The usage is what cost tracking uses.

## Cost

`CostTracker` records calls and turns them into a `CostSummary`. Its `PriceTable` starts empty,
so an unpriced call is counted but costs nothing. Add your own prices per model name:

```python
from decimal import Decimal
from accordant_agents import CostTracker, Price, PriceTable

prices = PriceTable({"<your model name>": Price(Decimal("3"), Decimal("15"))})
tracker = CostTracker(prices)
tracked = tracker.track("planner", registry.get("planner"))
```

`tracker.track(agent, client)` returns a client that behaves like the original and records each
call under the agent's name. The summary has totals overall, by agent, by model, and by agent and
model. Each group's totals include `unpriced_calls`, the number of calls that had tokens but no
price, so a missing price is visible rather than silently zero. Prices are yours to maintain, and the table fixes one currency at its first price.
