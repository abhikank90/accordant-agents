"""Adapter tests. Provider SDKs are replaced by fakes; nothing touches the network."""

from __future__ import annotations

import asyncio
import sys
import types
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from accordant_agents._optional import load_provider
from accordant_agents.adapters.anthropic_adapter import AnthropicClient
from accordant_agents.adapters.langchain_adapter import LangChainClient
from accordant_agents.adapters.openai_adapter import OpenAIClient
from accordant_agents.errors import MissingDependencyError, ModelReplyError
from accordant_agents.models import ChatMessage, ModelClient

CONVERSATION = [
    ChatMessage(role="system", content="Be brief."),
    ChatMessage(role="user", content="Hi"),
    ChatMessage(role="assistant", content="Hello"),
    ChatMessage(role="system", content="Answer in English."),
    ChatMessage(role="user", content="Plan a route"),
]


class _Recorder:
    """Async callable that records its kwargs and returns a canned value."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.kwargs: dict[str, Any] = {}

    async def __call__(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self.result


def _fake_sdk(
    monkeypatch: pytest.MonkeyPatch, module_name: str, **attributes: Any
) -> types.ModuleType:
    module = types.ModuleType(module_name)
    for key, value in attributes.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, module_name, module)
    return module


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


# ── Lazy import helper ────────────────────────────────────────────────────────


def test_load_provider_names_the_extra_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "some_missing_sdk", None)
    with pytest.raises(MissingDependencyError, match=r"accordant-agents\[extra-name\]"):
        load_provider("some_missing_sdk", "extra-name")


def test_load_provider_returns_module_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _fake_sdk(monkeypatch, "fake_present_sdk")
    assert load_provider("fake_present_sdk", "x") is module


# ── Anthropic ─────────────────────────────────────────────────────────────────


def _anthropic_reply(text: str = "Done.", stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="..."),
            SimpleNamespace(type="text", text=text),
        ],
        usage=SimpleNamespace(input_tokens=11, output_tokens=7),
        stop_reason=stop_reason,
    )


def test_anthropic_request_splits_system_and_maps_turns() -> None:
    sdk = SimpleNamespace(messages=SimpleNamespace(create=_Recorder(_anthropic_reply())))
    client = AnthropicClient("claude-test", client=sdk)
    response = _run(client.complete(CONVERSATION, max_tokens=64, temperature=0.1))

    kwargs = sdk.messages.create.kwargs
    assert kwargs["model"] == "claude-test"
    assert kwargs["max_tokens"] == 64
    assert kwargs["temperature"] == 0.1
    assert kwargs["system"] == "Be brief.\n\nAnswer in English."
    assert kwargs["messages"] == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "Plan a route"},
    ]
    assert response.text == "Done."
    assert response.usage.input_tokens == 11
    assert response.usage.output_tokens == 7
    assert response.model == "claude-test"


def test_anthropic_defaults_and_omits_unset_options() -> None:
    sdk = SimpleNamespace(messages=SimpleNamespace(create=_Recorder(_anthropic_reply())))
    client = AnthropicClient("claude-test", client=sdk, default_max_tokens=256)
    _run(client.complete([ChatMessage(role="user", content="x")]))

    kwargs = sdk.messages.create.kwargs
    assert kwargs["max_tokens"] == 256
    assert "system" not in kwargs
    assert "temperature" not in kwargs


def test_anthropic_tolerates_missing_usage_counts() -> None:
    reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="x")],
        usage=SimpleNamespace(input_tokens=None, output_tokens=None),
    )
    sdk = SimpleNamespace(messages=SimpleNamespace(create=_Recorder(reply)))
    response = _run(AnthropicClient("m", client=sdk).complete(CONVERSATION[1:2]))
    assert response.usage.input_tokens == 0
    assert response.usage.output_tokens == 0


def test_anthropic_name_is_model_identifier() -> None:
    client = AnthropicClient("claude-test", client=object())
    assert client.name == "claude-test"
    assert isinstance(client, ModelClient)


def test_anthropic_builds_sdk_client_from_key(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeAsyncAnthropic:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    _fake_sdk(monkeypatch, "anthropic", AsyncAnthropic=FakeAsyncAnthropic)
    AnthropicClient("claude-test", api_key="test-key")
    assert captured == {"api_key": "test-key"}


def test_anthropic_builds_sdk_client_from_environment_when_no_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    class FakeAsyncAnthropic:
        def __init__(self, **kwargs: Any) -> None:
            captured.append(kwargs)

    _fake_sdk(monkeypatch, "anthropic", AsyncAnthropic=FakeAsyncAnthropic)
    AnthropicClient("claude-test")
    assert captured == [{}]


def test_anthropic_without_sdk_raises_with_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(MissingDependencyError, match=r"accordant-agents\[anthropic\]"):
        AnthropicClient("claude-test")


@pytest.mark.parametrize(
    "build",
    [
        lambda: AnthropicClient(" ", client=object()),
        lambda: AnthropicClient("m", client=object(), default_max_tokens=0),
    ],
)
def test_anthropic_validates_arguments(build: Callable[[], object]) -> None:
    with pytest.raises(ValueError):
        build()


# ── OpenAI-compatible ─────────────────────────────────────────────────────────


def _openai_reply(
    content: str | None = "Hi there", usage: Any = "default", finish_reason: str = "stop"
) -> SimpleNamespace:
    if usage == "default":
        usage = SimpleNamespace(prompt_tokens=5, completion_tokens=3)
    return SimpleNamespace(
        choices=[
            SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)
        ],
        usage=usage,
    )


def test_openai_request_passes_messages_and_options() -> None:
    create = _Recorder(_openai_reply())
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client = OpenAIClient("gpt-test", client=sdk)
    response = _run(client.complete(CONVERSATION[:2], max_tokens=20, temperature=0.0))

    assert create.kwargs["model"] == "gpt-test"
    assert create.kwargs["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Hi"},
    ]
    assert create.kwargs["max_tokens"] == 20
    assert create.kwargs["temperature"] == 0.0
    assert response.text == "Hi there"
    assert response.usage.input_tokens == 5
    assert response.usage.output_tokens == 3


def test_openai_omits_unset_options_and_rejects_null_content() -> None:
    create = _Recorder(_openai_reply(content=None))
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(ModelReplyError) as info:
        _run(OpenAIClient("m", client=sdk).complete(CONVERSATION[1:2]))

    assert "max_tokens" not in create.kwargs
    assert "temperature" not in create.kwargs
    assert info.value.reason == "empty"


def test_openai_without_usage_reports_zero_tokens() -> None:
    create = _Recorder(_openai_reply(usage=None))
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    response = _run(OpenAIClient("m", client=sdk).complete(CONVERSATION[1:2]))
    assert response.usage.input_tokens == 0
    assert response.usage.output_tokens == 0


def test_openai_tolerates_null_usage_fields() -> None:
    usage = SimpleNamespace(prompt_tokens=None, completion_tokens=None)
    create = _Recorder(_openai_reply(usage=usage))
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    response = _run(OpenAIClient("m", client=sdk).complete(CONVERSATION[1:2]))
    assert response.usage.total_tokens == 0


def test_openai_builds_sdk_client_with_base_url_for_compatible_servers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, Any]] = []

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            captured.append(kwargs)

    _fake_sdk(monkeypatch, "openai", AsyncOpenAI=FakeAsyncOpenAI)
    OpenAIClient("open-weight-model", api_key="k", base_url="https://gateway.example/v1")
    OpenAIClient("open-weight-model")
    assert captured == [
        {"api_key": "k", "base_url": "https://gateway.example/v1"},
        {},
    ]


def test_openai_without_sdk_raises_with_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(MissingDependencyError, match=r"accordant-agents\[openai\]"):
        OpenAIClient("gpt-test")


def test_openai_rejects_blank_model_name() -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        OpenAIClient("  ", client=object())


# ── LangChain ─────────────────────────────────────────────────────────────────


class _LCReply:
    def __init__(self, content: Any, usage: Any = None, metadata: Any = None) -> None:
        self.content = content
        self.usage_metadata = usage
        self.response_metadata = metadata or {}


class _LCModel:
    """Minimal stand-in for a LangChain chat model."""

    def __init__(self, reply: _LCReply) -> None:
        self.reply = reply
        self.payloads: list[Any] = []
        self.bound: list[dict[str, Any]] = []

    async def ainvoke(self, payload: Any) -> _LCReply:
        self.payloads.append(payload)
        return self.reply

    def bind(self, **kwargs: Any) -> _LCModel:
        self.bound.append(kwargs)
        return self


def test_langchain_sends_role_content_pairs_and_reads_usage() -> None:
    model = _LCModel(_LCReply("Reply", {"input_tokens": 9, "output_tokens": 4}))
    client = LangChainClient(model, name="lc-model")
    response = _run(client.complete(CONVERSATION[:2]))

    assert model.payloads == [[("system", "Be brief."), ("user", "Hi")]]
    assert model.bound == []
    assert response.text == "Reply"
    assert response.usage.input_tokens == 9
    assert response.usage.output_tokens == 4
    assert response.model == "lc-model"
    assert client.name == "lc-model"


def test_langchain_binds_per_call_options() -> None:
    model = _LCModel(_LCReply("x"))
    _run(
        LangChainClient(model, name="m").complete(CONVERSATION[1:2], max_tokens=5, temperature=0.3)
    )
    assert model.bound == [{"max_tokens": 5, "temperature": 0.3}]


def test_langchain_without_usage_metadata_reports_zero() -> None:
    response = _run(LangChainClient(_LCModel(_LCReply("x", None)), name="m").complete([]))
    assert response.usage.total_tokens == 0


def test_langchain_flattens_structured_content_parts() -> None:
    parts = ["Hello", {"type": "text", "text": " world"}, {"type": "image_url"}, 42]
    response = _run(LangChainClient(_LCModel(_LCReply(parts)), name="m").complete([]))
    assert response.text == "Hello world"


def test_langchain_requires_name_and_ainvoke() -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        LangChainClient(_LCModel(_LCReply("x")), name=" ")
    with pytest.raises(TypeError, match="ainvoke"):
        LangChainClient(object(), name="m")


def test_openai_name_is_model_identifier() -> None:
    client = OpenAIClient("open-weight-model", client=object())
    assert client.name == "open-weight-model"
    assert isinstance(client, ModelClient)


# ── Empty and cut-off replies ─────────────────────────────────────────────────


def test_anthropic_cut_off_reply_raises_truncated() -> None:
    sdk = SimpleNamespace(
        messages=SimpleNamespace(
            create=_Recorder(_anthropic_reply("Partial", stop_reason="max_tokens"))
        )
    )
    with pytest.raises(ModelReplyError) as info:
        _run(AnthropicClient("claude-test", client=sdk).complete(CONVERSATION[1:2]))
    assert info.value.reason == "truncated"
    assert info.value.model == "claude-test"


def test_anthropic_whitespace_only_reply_raises_empty() -> None:
    sdk = SimpleNamespace(messages=SimpleNamespace(create=_Recorder(_anthropic_reply("   "))))
    with pytest.raises(ModelReplyError) as info:
        _run(AnthropicClient("claude-test", client=sdk).complete(CONVERSATION[1:2]))
    assert info.value.reason == "empty"


def test_openai_length_finish_reason_raises_even_when_text_is_present() -> None:
    create = _Recorder(_openai_reply(content="Half a sen", finish_reason="length"))
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(ModelReplyError) as info:
        _run(OpenAIClient("m", client=sdk).complete(CONVERSATION[1:2]))
    assert info.value.reason == "truncated"


def test_langchain_length_finish_reason_raises_truncated() -> None:
    model = _LCModel(_LCReply("Half", None, {"finish_reason": "length"}))
    with pytest.raises(ModelReplyError) as info:
        _run(LangChainClient(model, name="m").complete(CONVERSATION[1:2]))
    assert info.value.reason == "truncated"


def test_langchain_anthropic_style_stop_reason_raises_truncated() -> None:
    model = _LCModel(_LCReply("Half", None, {"stop_reason": "max_tokens"}))
    with pytest.raises(ModelReplyError) as info:
        _run(LangChainClient(model, name="m").complete(CONVERSATION[1:2]))
    assert info.value.reason == "truncated"


def test_langchain_empty_content_raises_empty() -> None:
    model = _LCModel(_LCReply("", None, {"finish_reason": "stop"}))
    with pytest.raises(ModelReplyError) as info:
        _run(LangChainClient(model, name="m").complete(CONVERSATION[1:2]))
    assert info.value.reason == "empty"
