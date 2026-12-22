"""Tests for chat models, token usage, and the model registry."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from accordant_agents.agents import Agent, Message
from accordant_agents.errors import (
    CoordinationError,
    DuplicateModelError,
    ModelReplyError,
    UnknownModelError,
)
from accordant_agents.models import (
    ChatMessage,
    ModelClient,
    ModelRegistry,
    ModelResponse,
    TokenUsage,
    ensure_usable_reply,
)
from tests.fakes import FakeAgent, FakeModel


def test_chat_message_roles_are_restricted() -> None:
    assert ChatMessage(role="user", content="hi").content == "hi"
    with pytest.raises(ValidationError):
        ChatMessage(role="tool", content="hi")  # type: ignore[arg-type]


def test_token_usage_totals_and_rejects_negatives() -> None:
    usage = TokenUsage(input_tokens=3, output_tokens=4)
    assert usage.total_tokens == 7
    assert TokenUsage().total_tokens == 0
    with pytest.raises(ValidationError):
        TokenUsage(input_tokens=-1)


def test_model_response_defaults_usage_to_zero() -> None:
    response = ModelResponse(text="hello", model="m")
    assert response.usage == TokenUsage()


def test_fake_model_satisfies_protocol() -> None:
    assert isinstance(FakeModel(), ModelClient)


def test_object_without_complete_is_not_a_model_client() -> None:
    assert not isinstance(object(), ModelClient)


def test_registry_registers_under_client_name_by_default() -> None:
    registry = ModelRegistry([FakeModel("alpha")])
    assert "alpha" in registry
    assert registry.get("alpha").name == "alpha"
    assert registry.names() == ("alpha",)
    assert len(registry) == 1


def test_registry_accepts_explicit_name() -> None:
    registry = ModelRegistry()
    registry.register(FakeModel("provider-id-123"), name="fast")
    assert "fast" in registry
    assert "provider-id-123" not in registry


def test_registry_rejects_duplicate_names() -> None:
    registry = ModelRegistry([FakeModel("alpha")])
    with pytest.raises(DuplicateModelError, match="already registered"):
        registry.register(FakeModel("alpha"))


@pytest.mark.parametrize("name", ["", "   "])
def test_registry_rejects_blank_names(name: str) -> None:
    registry = ModelRegistry()
    with pytest.raises(ValueError, match="must not be blank"):
        registry.register(FakeModel("x"), name=name)


def test_unknown_name_error_lists_registered_models() -> None:
    registry = ModelRegistry([FakeModel("beta"), FakeModel("alpha")])
    with pytest.raises(UnknownModelError) as excinfo:
        registry.get("gamma")
    message = str(excinfo.value)
    assert "'gamma'" in message
    assert "alpha, beta" in message
    assert isinstance(excinfo.value, CoordinationError)


def test_unknown_name_error_on_empty_registry_says_none() -> None:
    with pytest.raises(UnknownModelError, match=r"\(none\)"):
        ModelRegistry().get("anything")


def test_registry_iterates_in_sorted_order() -> None:
    registry = ModelRegistry([FakeModel("zeta"), FakeModel("alpha")])
    assert list(registry) == ["alpha", "zeta"]


def test_agent_model_name_resolves_through_registry() -> None:
    client = FakeModel("alpha")
    registry = ModelRegistry([client])
    agent = FakeAgent("a", model="alpha")
    assert isinstance(agent, Agent)
    assert registry.for_agent(agent) is client


def test_agent_without_model_name_resolves_to_none() -> None:
    assert ModelRegistry([FakeModel("alpha")]).for_agent(FakeAgent("a")) is None


def test_agent_naming_unknown_model_raises_clearly() -> None:
    agent = FakeAgent("a", model="missing")
    with pytest.raises(UnknownModelError, match="'missing'"):
        ModelRegistry([FakeModel("alpha")]).for_agent(agent)


def test_message_type_is_unrelated_to_chat_message() -> None:
    message = Message(from_agent="a", to_agent="b", message_type="t", round=1)
    assert not isinstance(message, ChatMessage)


def test_usable_reply_passes_when_text_is_present_and_finished() -> None:
    ensure_usable_reply("m", "Hello", "stop")
    ensure_usable_reply("m", "Hello", None)


def test_usable_reply_rejects_empty_and_whitespace_text() -> None:
    with pytest.raises(ModelReplyError) as info:
        ensure_usable_reply("m", "  \n", "stop")
    assert info.value.reason == "empty"
    assert info.value.model == "m"


@pytest.mark.parametrize("stop_reason", ["length", "max_tokens"])
def test_usable_reply_rejects_truncated_replies_even_with_text(stop_reason: str) -> None:
    with pytest.raises(ModelReplyError) as info:
        ensure_usable_reply("m", "partial", stop_reason)
    assert info.value.reason == "truncated"
