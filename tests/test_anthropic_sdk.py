"""The Anthropic adapter only sends parameters the real SDK accepts.

The adapter tests use fake clients, and a fake accepts any keyword, so they cannot notice
when the SDK drops a parameter. These tests read the real ``messages.create`` signature.
They are skipped when the ``anthropic`` package is not installed.
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import Any

import pytest

from accordant_agents.adapters.anthropic_adapter import AnthropicClient
from accordant_agents.models import ChatMessage


def _sdk_create_parameters() -> set[str]:
    messages = pytest.importorskip("anthropic.resources.messages")
    return set(inspect.signature(messages.AsyncMessages.create).parameters)


class _Recorder:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    async def create(self, **kwargs: Any) -> SimpleNamespace:
        self.kwargs = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )


def test_adapter_request_uses_only_parameters_the_sdk_accepts() -> None:
    accepted = _sdk_create_parameters()
    recorder = _Recorder()
    sdk = SimpleNamespace(messages=recorder)
    client = AnthropicClient("claude-test", client=sdk)
    conversation = [
        ChatMessage(role="system", content="Be brief."),
        ChatMessage(role="user", content="Hi"),
    ]
    asyncio.run(client.complete(conversation, max_tokens=8, temperature=0.5))

    sent = set(recorder.kwargs)
    assert {"model", "max_tokens", "messages", "system", "temperature"} <= sent
    rejected = sorted(sent - accepted)
    assert not rejected, f"anthropic SDK messages.create() does not accept {rejected}"
