"""Adapter for OpenAI-compatible chat completion APIs (optional extra ``openai``).

``base_url`` points the client at any server that speaks the OpenAI chat
completions protocol. That includes gateways and hosted open-weight model
servers. Consult the provider's documentation for the URL and key to use.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from accordant_agents._optional import load_provider
from accordant_agents.models import ChatMessage, ModelResponse, TokenUsage, ensure_usable_reply


class OpenAIClient:
    """Calls a chat model through the ``openai`` SDK.

    Pass an existing SDK client as ``client``, or let the adapter create an
    ``AsyncOpenAI`` from ``api_key`` and ``base_url``. Omitted values fall back
    to the SDK's defaults (for example the ``OPENAI_API_KEY`` variable).
    """

    def __init__(
        self,
        model: str,
        *,
        client: Any | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        if not model.strip():
            raise ValueError("model name must not be blank")
        if client is None:
            sdk = load_provider("openai", "openai")
            options: dict[str, str] = {}
            if api_key is not None:
                options["api_key"] = api_key
            if base_url is not None:
                options["base_url"] = base_url
            client = sdk.AsyncOpenAI(**options)
        self._client = client
        self._model = model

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
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature

        raw = await self._client.chat.completions.create(**kwargs)
        choice = raw.choices[0]
        text = choice.message.content or ""
        ensure_usable_reply(self._model, text, getattr(choice, "finish_reason", None))
        usage = raw.usage
        tokens = TokenUsage(
            input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0,
            output_tokens=int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0,
        )
        return ModelResponse(text=text, usage=tokens, model=self._model)
