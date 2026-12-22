"""Provider-neutral model clients and the registry that names them.

A :class:`ModelClient` is anything with a ``name`` and an async ``complete``
method that returns text plus token usage. The core never imports a provider
SDK; the adapters in :mod:`accordant_agents.adapters` wrap specific SDKs and are
imported only when used.

An agent names the model it wants through its optional ``model`` attribute.
:class:`ModelRegistry` maps those names to client objects. Users construct the
clients themselves, with their own keys, and register them.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from accordant_agents.agents import model_name
from accordant_agents.errors import DuplicateModelError, ModelReplyError, UnknownModelError


class ChatMessage(BaseModel):
    """One turn of a chat prompt."""

    model_config = ConfigDict(frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class TokenUsage(BaseModel):
    """Tokens consumed by one completion call."""

    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class ModelResponse(BaseModel):
    """The text a model returned and what the call cost in tokens."""

    model_config = ConfigDict(frozen=True)

    text: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    model: str


_TRUNCATION_REASONS = frozenset({"length", "max_tokens"})


def ensure_usable_reply(model: str, text: str, stop_reason: str | None) -> None:
    """Raise :class:`ModelReplyError` when a reply is cut off or contains no text.

    Adapters call this before they return, so an empty or truncated reply cannot reach a
    rule as if it were a finished answer. ``stop_reason`` is the provider's own finish
    reason, such as ``"length"`` (OpenAI-style) or ``"max_tokens"`` (Anthropic-style).
    """
    if stop_reason in _TRUNCATION_REASONS:
        raise ModelReplyError(model, "truncated")
    if not text.strip():
        raise ModelReplyError(model, "empty")


@runtime_checkable
class ModelClient(Protocol):
    """A chat model that can be called asynchronously.

    ``name`` is the model identifier used for registry lookup and price lookup.
    ``max_tokens`` and ``temperature`` are optional hints; an adapter applies
    them when the underlying provider supports them.
    """

    @property
    def name(self) -> str:
        """Model identifier, used for registry and price lookup."""
        ...

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        """Return the model's reply to ``messages``."""
        ...


class ModelRegistry:
    """Maps model names to clients.

    Names are unique. Lookup failures raise :class:`UnknownModelError` with the
    names that are registered, so a typo in an agent's ``model`` attribute is
    reported where it happens.
    """

    def __init__(self, clients: Sequence[ModelClient] = ()) -> None:
        self._clients: dict[str, ModelClient] = {}
        for client in clients:
            self.register(client)

    def register(self, client: ModelClient, *, name: str | None = None) -> None:
        """Register ``client`` under ``name`` (default: ``client.name``)."""
        key = client.name if name is None else name
        if not key.strip():
            raise ValueError("model name must not be blank")
        if key in self._clients:
            raise DuplicateModelError(f"a model is already registered as {key!r}")
        self._clients[key] = client

    def get(self, name: str) -> ModelClient:
        """Return the client registered as ``name``."""
        try:
            return self._clients[name]
        except KeyError:
            registered = ", ".join(sorted(self._clients)) or "(none)"
            raise UnknownModelError(
                f"no model registered as {name!r}; registered models: {registered}"
            ) from None

    def for_agent(self, agent: object) -> ModelClient | None:
        """Client for the agent's ``model`` name, or ``None`` if it names no model."""
        name = model_name(agent)
        return None if name is None else self.get(name)

    def names(self) -> tuple[str, ...]:
        """Registered names, sorted."""
        return tuple(sorted(self._clients))

    def __contains__(self, name: object) -> bool:
        return name in self._clients

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())

    def __len__(self) -> int:
        return len(self._clients)
