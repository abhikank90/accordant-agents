"""Token and cost accounting per agent and per model.

Prices are supplied by the user in a :class:`PriceTable`. The package ships an
empty table on purpose: provider prices change, and a price copied into a
library goes stale. Add the prices you are billed at, for example::

    prices = PriceTable()
    prices.set("my-model", Price(input_per_million=Decimal("1.00"),
                                 output_per_million=Decimal("4.00")))

A call to a model with no price is still counted, under ``unpriced_calls``, so
a cost total is never silently understated.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from accordant_agents.models import ChatMessage, ModelClient, ModelResponse, TokenUsage

_PER_MILLION = Decimal(1_000_000)

CallObserver = Callable[["UsageRecord", Sequence[ChatMessage], ModelResponse, float], None]
"""Called after each tracked call with the usage record, the prompt, the response and the
call's duration in seconds."""


@dataclass(frozen=True)
class Price:
    """What one million input and output tokens cost, in ``currency``."""

    input_per_million: Decimal
    output_per_million: Decimal
    currency: str = "USD"

    def __post_init__(self) -> None:
        if self.input_per_million < 0 or self.output_per_million < 0:
            raise ValueError("prices must not be negative")
        if not self.currency.strip():
            raise ValueError("currency must not be blank")


class PriceTable:
    """User-maintained prices keyed by model name.

    All prices in one table share a currency. The first price set fixes it.
    """

    def __init__(self, prices: Mapping[str, Price] | None = None) -> None:
        self._prices: dict[str, Price] = {}
        for model, price in (prices or {}).items():
            self.set(model, price)

    def set(self, model: str, price: Price) -> None:
        """Add or replace the price for ``model``."""
        if not model.strip():
            raise ValueError("model name must not be blank")
        if self._prices and price.currency != self.currency:
            raise ValueError(
                f"price table is in {self.currency}; cannot add a price in {price.currency}"
            )
        self._prices[model] = price

    def get(self, model: str) -> Price | None:
        return self._prices.get(model)

    @property
    def currency(self) -> str | None:
        """Currency shared by every price in the table, or ``None`` if empty."""
        for price in self._prices.values():
            return price.currency
        return None

    def __contains__(self, model: object) -> bool:
        return model in self._prices

    def __len__(self) -> int:
        return len(self._prices)


@dataclass(frozen=True)
class UsageRecord:
    """One completed model call, attributed to an agent and a model."""

    agent: str
    model: str
    usage: TokenUsage


@dataclass
class Totals:
    """Aggregated usage for a group of calls.

    ``cost`` sums only the priced calls; ``unpriced_calls`` says how many calls
    contributed tokens but no cost.
    """

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal(0)
    unpriced_calls: int = 0

    def add(self, usage: TokenUsage, cost: Decimal | None) -> None:
        self.calls += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        if cost is None:
            self.unpriced_calls += 1
        else:
            self.cost += cost


@dataclass(frozen=True)
class CostSummary:
    """Totals overall, per agent, per model, and per (agent, model) pair."""

    currency: str | None
    total: Totals
    by_agent: Mapping[str, Totals] = field(default_factory=dict)
    by_model: Mapping[str, Totals] = field(default_factory=dict)
    by_agent_and_model: Mapping[tuple[str, str], Totals] = field(default_factory=dict)


class CostTracker:
    """Records model calls and turns them into a :class:`CostSummary`."""

    def __init__(self, prices: PriceTable | None = None) -> None:
        self._prices = prices if prices is not None else PriceTable()
        self._records: list[UsageRecord] = []
        self._observers: list[CallObserver] = []

    @property
    def prices(self) -> PriceTable:
        return self._prices

    @property
    def records(self) -> tuple[UsageRecord, ...]:
        return tuple(self._records)

    def record(self, agent: str, model: str, usage: TokenUsage) -> None:
        """Record one call made by ``agent`` to ``model``."""
        self._records.append(UsageRecord(agent=agent, model=model, usage=usage))

    def add_observer(self, observer: CallObserver) -> None:
        """Call ``observer`` after every call recorded through a tracked client."""
        self._observers.append(observer)

    def record_call(
        self,
        agent: str,
        model: str,
        messages: Sequence[ChatMessage],
        response: ModelResponse,
        duration_s: float,
    ) -> None:
        """Record a completed call and notify observers."""
        entry = UsageRecord(agent=agent, model=model, usage=response.usage)
        self._records.append(entry)
        for observer in self._observers:
            observer(entry, messages, response, duration_s)

    def cost_of(self, model: str, usage: TokenUsage) -> Decimal | None:
        """Cost of ``usage`` under ``model``'s price, or ``None`` if unpriced."""
        price = self._prices.get(model)
        if price is None:
            return None
        input_cost = Decimal(usage.input_tokens) * price.input_per_million
        output_cost = Decimal(usage.output_tokens) * price.output_per_million
        return (input_cost + output_cost) / _PER_MILLION

    def track(self, agent: str, client: ModelClient) -> ModelClient:
        """Return a client that behaves like ``client`` and records each call."""
        return _TrackedClient(self, agent, client)

    def summary(self) -> CostSummary:
        total = Totals()
        by_agent: dict[str, Totals] = {}
        by_model: dict[str, Totals] = {}
        by_pair: dict[tuple[str, str], Totals] = {}
        for entry in self._records:
            cost = self.cost_of(entry.model, entry.usage)
            total.add(entry.usage, cost)
            by_agent.setdefault(entry.agent, Totals()).add(entry.usage, cost)
            by_model.setdefault(entry.model, Totals()).add(entry.usage, cost)
            by_pair.setdefault((entry.agent, entry.model), Totals()).add(entry.usage, cost)
        return CostSummary(
            currency=self._prices.currency,
            total=total,
            by_agent=by_agent,
            by_model=by_model,
            by_agent_and_model=by_pair,
        )


class _TrackedClient:
    """Delegates to a client and records each completed call."""

    def __init__(self, tracker: CostTracker, agent: str, client: ModelClient) -> None:
        self._tracker = tracker
        self._agent = agent
        self._client = client

    @property
    def name(self) -> str:
        return self._client.name

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        started = time.perf_counter()
        response = await self._client.complete(
            messages, max_tokens=max_tokens, temperature=temperature
        )
        self._tracker.record_call(
            self._agent,
            self._client.name,
            messages,
            response,
            time.perf_counter() - started,
        )
        return response
