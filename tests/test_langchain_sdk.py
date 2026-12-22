"""The LangChain adapter with a real ``ChatOpenAI`` model and a local stub server.

Skipped when ``langchain-openai`` is not installed. No network access or key is used.
"""

from __future__ import annotations

import asyncio

import pytest

from accordant_agents.adapters.langchain_adapter import LangChainClient
from accordant_agents.models import ChatMessage
from tests.sdk_stub import REPLY_TEXT, OpenAIStub


def test_langchain_adapter_with_real_chat_model_round_trips() -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    messages = [
        ChatMessage(role="system", content="Be brief."),
        ChatMessage(role="user", content="Hi"),
    ]

    with OpenAIStub() as stub:
        chat = langchain_openai.ChatOpenAI(
            model="stub-model", api_key="test-key", base_url=stub.base_url
        )
        client = LangChainClient(chat, name="stub-model")
        response = asyncio.run(client.complete(messages, max_tokens=20, temperature=0.2))
        body = stub.requests[-1]

    # The SDK may send the limit as max_tokens or max_completion_tokens; either must carry 20.
    assert body.get("max_tokens", body.get("max_completion_tokens")) == 20
    assert body["temperature"] == 0.2
    assert response.text == REPLY_TEXT
    assert response.usage.input_tokens == 3
    assert response.usage.output_tokens == 2
