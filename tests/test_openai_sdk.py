"""The OpenAI adapter against the real ``openai`` SDK and a local stub server.

Skipped when the ``openai`` package is not installed. No network access or key is used.
"""

from __future__ import annotations

import asyncio
import inspect

import pytest

from accordant_agents.adapters.openai_adapter import OpenAIClient
from accordant_agents.errors import ModelReplyError
from accordant_agents.models import ChatMessage
from tests.sdk_stub import REPLY_TEXT, OpenAIStub


def test_openai_adapter_sends_only_parameters_the_sdk_accepts() -> None:
    completions = pytest.importorskip("openai.resources.chat.completions")
    accepted = set(inspect.signature(completions.AsyncCompletions.create).parameters)
    messages = [
        ChatMessage(role="system", content="Be brief."),
        ChatMessage(role="user", content="Hi"),
    ]

    with OpenAIStub() as stub:
        client = OpenAIClient("stub-model", api_key="test-key", base_url=stub.base_url)
        response = asyncio.run(client.complete(messages, max_tokens=20, temperature=0.2))
        sent = set(stub.requests[-1])

    assert {"model", "messages", "max_tokens", "temperature"} <= sent
    rejected = sorted(sent - accepted)
    assert not rejected, f"openai SDK chat.completions.create() does not accept {rejected}"
    assert response.text == REPLY_TEXT
    assert response.usage.input_tokens == 3
    assert response.usage.output_tokens == 2


def test_openai_sdk_cut_off_reply_raises_truncated() -> None:
    messages = [ChatMessage(role="user", content="Hi")]
    with OpenAIStub(content="Partial", finish_reason="length") as stub:
        client = OpenAIClient("stub-model", api_key="test-key", base_url=stub.base_url)
        with pytest.raises(ModelReplyError) as info:
            asyncio.run(client.complete(messages))
    assert info.value.reason == "truncated"


def test_openai_sdk_null_content_raises_empty() -> None:
    messages = [ChatMessage(role="user", content="Hi")]
    with OpenAIStub(content=None) as stub:
        client = OpenAIClient("stub-model", api_key="test-key", base_url=stub.base_url)
        with pytest.raises(ModelReplyError) as info:
            asyncio.run(client.complete(messages))
    assert info.value.reason == "empty"
