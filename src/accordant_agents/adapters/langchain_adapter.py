"""Adapter for any LangChain chat model (optional extra ``langchain``).

The adapter calls the model's ``ainvoke`` with ``(role, content)`` pairs, which
LangChain chat models accept. It does not import LangChain itself, so the core
and this module need no LangChain install. The extra is for users who build the
chat model with LangChain.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from accordant_agents.models import ChatMessage, ModelResponse, TokenUsage, ensure_usable_reply


class LangChainClient:
    """Wraps a LangChain chat model as a :class:`~accordant_agents.models.ModelClient`.

    ``name`` identifies the model for registry and price lookup; LangChain
    models do not expose one uniformly, so it is required. Per-call
    ``max_tokens`` and ``temperature`` are applied with the model's ``bind``
    method when it has one.
    """

    def __init__(self, chat_model: Any, *, name: str) -> None:
        if not name.strip():
            raise ValueError("model name must not be blank")
        if not callable(getattr(chat_model, "ainvoke", None)):
            raise TypeError("chat_model must provide an async ainvoke method")
        self._chat_model = chat_model
        self._name = name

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
        bindings: dict[str, Any] = {}
        if max_tokens is not None:
            bindings["max_tokens"] = max_tokens
        if temperature is not None:
            bindings["temperature"] = temperature
        runnable: Any = self._chat_model
        if bindings:
            runnable = self._chat_model.bind(**bindings)

        payload = [(m.role, m.content) for m in messages]
        raw = await runnable.ainvoke(payload)
        usage = getattr(raw, "usage_metadata", None) or {}
        tokens = TokenUsage(
            input_tokens=int(usage.get("input_tokens", 0) or 0),
            output_tokens=int(usage.get("output_tokens", 0) or 0),
        )
        text = _text_of(raw.content)
        meta = getattr(raw, "response_metadata", None) or {}
        stop_reason = meta.get("finish_reason") or meta.get("stop_reason")
        ensure_usable_reply(self._name, text, stop_reason)
        return ModelResponse(text=text, usage=tokens, model=self._name)


def _text_of(content: Any) -> str:
    """Flatten LangChain message content, which may be a string or a list of parts."""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for part in content:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type") == "text":
            parts.append(str(part.get("text", "")))
    return "".join(parts)
