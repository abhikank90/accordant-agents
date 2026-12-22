"""Adapter for the Anthropic Messages API (optional extra ``anthropic``)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from accordant_agents._optional import load_provider
from accordant_agents.models import ChatMessage, ModelResponse, TokenUsage, ensure_usable_reply

DEFAULT_MAX_TOKENS = 1024


class AnthropicClient:
    """Calls an Anthropic model through the ``anthropic`` SDK.

    Pass an existing SDK client as ``client``, or let the adapter create an
    ``AsyncAnthropic`` from ``api_key`` (or the ``ANTHROPIC_API_KEY`` variable).
    Anthropic requires ``max_tokens``; ``default_max_tokens`` is used when a call
    does not set one.
    """

    def __init__(
        self,
        model: str,
        *,
        client: Any | None = None,
        api_key: str | None = None,
        default_max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        if not model.strip():
            raise ValueError("model name must not be blank")
        if default_max_tokens < 1:
            raise ValueError("default_max_tokens must be at least 1")
        if client is None:
            sdk = load_provider("anthropic", "anthropic")
            client = sdk.AsyncAnthropic(api_key=api_key) if api_key else sdk.AsyncAnthropic()
        self._client = client
        self._model = model
        self._default_max_tokens = default_max_tokens

    @property
    def name(self) -> str:
        return self._model

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": max_tokens if max_tokens is not None else self._default_max_tokens,
            "messages": turns,
        }
        if system:
            kwargs["system"] = system
        if temperature is not None:
            kwargs["temperature"] = temperature

        raw = await self._client.messages.create(**kwargs)
        text = "".join(
            block.text for block in raw.content if getattr(block, "type", None) == "text"
        )
        ensure_usable_reply(self._model, text, getattr(raw, "stop_reason", None))
        usage = TokenUsage(
            input_tokens=int(raw.usage.input_tokens or 0),
            output_tokens=int(raw.usage.output_tokens or 0),
        )
        return ModelResponse(text=text, usage=usage, model=self._model)
