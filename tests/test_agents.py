"""Tests for the agent protocol helpers and the message model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pytest
from pydantic import ValidationError

from accordant_agents.agents import Agent, Message, model_name


class _Plain:
    @property
    def name(self) -> str:
        return "plain"

    @property
    def owns(self) -> set[str]:
        return {"timing"}

    async def run(self, state: Mapping[str, Any], inbox: Sequence[Message]) -> Mapping[str, Any]:
        return {}


class _WithModel(_Plain):
    model = "example-model-1"


class _NonStringModel(_Plain):
    model = 42


def test_plain_object_satisfies_agent_protocol() -> None:
    assert isinstance(_Plain(), Agent)


def test_object_without_run_does_not_satisfy_protocol() -> None:
    assert not isinstance(object(), Agent)


def test_model_name_is_none_when_absent() -> None:
    assert model_name(_Plain()) is None


def test_model_name_reads_string_attribute() -> None:
    assert model_name(_WithModel()) == "example-model-1"


def test_model_name_ignores_non_string_attribute() -> None:
    assert model_name(_NonStringModel()) is None


def test_message_is_frozen_and_validated() -> None:
    message = Message(
        from_agent="coordinator", to_agent="agent_a", message_type="conflict", round=2
    )
    assert message.data == {}
    assert message.content == ""
    with pytest.raises(ValidationError):
        message.round = 3


def test_message_rejects_round_below_one() -> None:
    with pytest.raises(ValidationError):
        Message(from_agent="a", to_agent="b", message_type="t", round=0)
