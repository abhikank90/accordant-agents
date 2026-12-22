"""Helpers shared by the model-driven examples.

Every model call in these examples goes through :func:`ask`, which asks the agent's
model from the :class:`~accordant_agents.ModelRegistry`, parses the JSON reply, and
validates it against a pydantic schema. :class:`ScriptedModel` is a deterministic
client for tests and for offline demos: it answers from a function of the prompt.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from accordant_agents import (
    ChatMessage,
    CoordinationError,
    Message,
    ModelRegistry,
    ModelResponse,
    TokenUsage,
)

T = TypeVar("T", bound=BaseModel)
Responder = Callable[[str, dict[str, Any]], str]
MODEL_ENV = "EXAMPLE_MODEL"


class ModelReplyError(ValueError):
    """A model reply was not the JSON the agent asked for."""


def strip_fence(text: str) -> str:
    """Remove one surrounding markdown code fence, if present."""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines)
    return stripped


def render_inbox(inbox: Sequence[Message]) -> list[dict[str, Any]]:
    """Routed conflicts as plain dicts, for inclusion in a prompt."""
    return [{"content": m.content, "data": m.data} for m in inbox]


async def ask(
    registry: ModelRegistry,
    agent: object,
    system: str,
    payload: Mapping[str, Any],
    schema: type[T],
) -> T:
    """Send ``payload`` to the agent's model and return the reply as ``schema``."""
    name = str(getattr(agent, "name", agent))
    client = registry.for_agent(agent)
    if client is None:
        raise CoordinationError(f"agent {name!r} has no model")
    reply = await client.complete(
        [
            ChatMessage(role="system", content=system),
            ChatMessage(role="user", content=json.dumps(payload, sort_keys=True, default=str)),
        ],
        max_tokens=1024,
        temperature=0.0,
    )
    try:
        return schema.model_validate(json.loads(strip_fence(reply.text)))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ModelReplyError(f"agent {name!r} got an invalid reply: {exc}") from exc


def _payload_of(content: str) -> dict[str, Any]:
    """The prompt as a dict. Plain-text prompts become ``{"text": ...}``."""
    try:
        value = json.loads(content)
    except json.JSONDecodeError:
        return {"text": content}
    return value if isinstance(value, dict) else {"value": value}


class ScriptedModel:
    """A model client that answers from ``respond(system, payload)``. Records each call."""

    def __init__(self, name: str, respond: Responder) -> None:
        self._name = name
        self._respond = respond
        self.calls: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return self._name

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        system = messages[0].content
        payload = _payload_of(messages[-1].content)
        self.calls.append({"system": system, "payload": payload})
        text = self._respond(system, payload)
        return ModelResponse(
            text=text,
            usage=TokenUsage(input_tokens=len(system) // 4, output_tokens=len(text) // 4),
            model=self._name,
        )


def scripted_registry(models: Mapping[str, Responder]) -> ModelRegistry:
    """A registry holding one :class:`ScriptedModel` per agent model name."""
    registry = ModelRegistry()
    for name, respond in models.items():
        registry.register(ScriptedModel(name, respond), name=name)
    return registry


def live_registry(names: Sequence[str]) -> ModelRegistry:
    """Registry with an Anthropic client under each name. Needs the ``anthropic`` extra."""
    model = os.environ.get(MODEL_ENV, "").strip()
    if not model:
        raise ValueError(f"set {MODEL_ENV} to a model name your account can use, or pass --offline")
    from accordant_agents.adapters.anthropic_adapter import AnthropicClient

    registry = ModelRegistry()
    for name in names:
        registry.register(AnthropicClient(model), name=name)
    return registry
