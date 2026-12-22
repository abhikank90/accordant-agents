"""Incident response example: rules, model-driven agents, and an end-to-end run with fakes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from examples._shared import ModelReplyError, ScriptedModel, scripted_registry
from examples.incident_response import CHANGE_FREEZE, ROLLOUT_WIDTH, STATUS_TIMING, handle_incident
from examples.incident_response.agents import PlannerAgent, TriageAgent, WriterAgent
from examples.incident_response.domain import freeze_rule, rollout_rule, status_timing_rule
from examples.incident_response.offline import (
    DEMO_FROZEN,
    DEMO_PROMISE_MINUTES,
    DEMO_REPORT,
    offline_registry,
)

from accordant_agents import CoordinationError, Message, ModelRegistry, UnknownModelError

T = TypeVar("T")


def _run(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def _msg(kind: str, agents: list[str]) -> Message:
    return Message(
        from_agent="coordinator",
        to_agent="x",
        message_type="conflict",
        data={"type": kind, "agents": agents},
        round=2,
    )


def _state(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "incident": {"report": "r", "update_promise_minutes": 30},
        "frozen_services": ["checkout"],
        "max_rollout_percent": 10,
    }
    base.update(extra)
    return base


# ── Rules ─────────────────────────────────────────────────────────────────────


def test_freeze_rule_blocks_a_deploy_to_a_frozen_service() -> None:
    fix = {"action": "deploy", "service": "checkout", "rollout_percent": 5, "summary": "s"}
    (conflict,) = freeze_rule(_state(fix=fix))
    assert conflict.type == CHANGE_FREEZE
    assert conflict.evidence == {"service": "checkout"}


@pytest.mark.parametrize(
    "fix",
    [
        {"action": "rollback", "service": "checkout", "rollout_percent": 0, "summary": "s"},
        {"action": "deploy", "service": "search", "rollout_percent": 5, "summary": "s"},
    ],
)
def test_freeze_rule_allows_rollbacks_and_other_services(fix: dict[str, Any]) -> None:
    assert freeze_rule(_state(fix=fix)) == []


def test_freeze_rule_ignores_a_missing_fix() -> None:
    assert freeze_rule(_state()) == []


def test_rollout_rule_flags_a_first_stage_wider_than_policy() -> None:
    fix = {"action": "deploy", "service": "search", "rollout_percent": 50, "summary": "s"}
    (conflict,) = rollout_rule(_state(fix=fix))
    assert conflict.type == ROLLOUT_WIDTH
    assert conflict.evidence == {"proposed_percent": 50, "max_percent": 10}


def test_rollout_rule_accepts_a_stage_at_the_limit() -> None:
    fix = {"action": "deploy", "service": "search", "rollout_percent": 10, "summary": "s"}
    assert rollout_rule(_state(fix=fix)) == []


def test_rollout_rule_does_not_apply_to_rollbacks() -> None:
    fix = {"action": "rollback", "service": "search", "rollout_percent": 100, "summary": "s"}
    assert rollout_rule(_state(fix=fix)) == []


def test_status_timing_rule_flags_a_later_promise() -> None:
    (conflict,) = status_timing_rule(_state(status={"message": "m", "next_update_minutes": 60}))
    assert conflict.type == STATUS_TIMING
    assert conflict.evidence == {"promised_minutes": 30, "proposed_minutes": 60}


def test_status_timing_rule_accepts_the_promise_and_sooner() -> None:
    assert status_timing_rule(_state(status={"message": "m", "next_update_minutes": 30})) == []
    assert status_timing_rule(_state(status={"message": "m", "next_update_minutes": 15})) == []
    assert status_timing_rule(_state()) == []


# ── Agents and model calls through the registry ──────────────────────────────


def test_triage_asks_its_model_once_and_validates_the_reply() -> None:
    reply = json.dumps({"severity": "sev2", "service": "search", "customer_facing": False})
    registry = scripted_registry({"triage": lambda s, p: reply})
    agent = TriageAgent(registry)

    update = _run(agent.run(_state(), []))
    assert update == {"triage": {"severity": "sev2", "service": "search", "customer_facing": False}}
    assert _run(agent.run(_state(triage=update["triage"]), [])) == {}
    calls = registry.get("triage")
    assert isinstance(calls, ScriptedModel) and len(calls.calls) == 1


def test_triage_rejects_an_invalid_severity() -> None:
    bad = json.dumps({"severity": "sev9", "service": "x", "customer_facing": True})
    agent = TriageAgent(scripted_registry({"triage": lambda s, p: bad}))
    with pytest.raises(ModelReplyError):
        _run(agent.run(_state(), []))


def test_triage_rejects_text_that_is_not_json() -> None:
    agent = TriageAgent(scripted_registry({"triage": lambda s, p: "looks bad"}))
    with pytest.raises(ModelReplyError):
        _run(agent.run(_state(), []))


def test_agent_with_an_unregistered_model_name_is_rejected() -> None:
    with pytest.raises(UnknownModelError):
        _run(TriageAgent(ModelRegistry()).run(_state(), []))


def test_agent_with_no_model_attribute_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = scripted_registry({})
    monkeypatch.setattr(registry, "for_agent", lambda agent: None)
    with pytest.raises(CoordinationError, match="no model"):
        _run(TriageAgent(registry).run(_state(), []))


def test_planner_waits_for_triage_and_revises_only_when_routed() -> None:
    plan = json.dumps(
        {"action": "deploy", "service": "search", "rollout_percent": 5, "summary": "x"}
    )
    registry = scripted_registry({"planner": lambda s, p: plan})
    planner = PlannerAgent(registry)

    assert _run(planner.run(_state(), [])) == {}  # no triage yet
    state = _state(triage={"severity": "sev1", "service": "search", "customer_facing": True})
    first = _run(planner.run(state, []))
    assert first["fix"]["rollout_percent"] == 5
    assert _run(planner.run({**state, **first}, [])) == {}  # no conflict, nothing to revise
    assert planner.owns == {CHANGE_FREEZE, ROLLOUT_WIDTH}


def test_planner_sends_the_routed_conflict_to_its_model() -> None:
    plan = json.dumps({"action": "rollback", "service": "x", "rollout_percent": 0, "summary": "s"})
    registry = scripted_registry({"planner": lambda s, p: plan})
    state = _state(triage={"severity": "sev1", "service": "x", "customer_facing": True}, fix={})
    _run(PlannerAgent(registry).run(state, [_msg(CHANGE_FREEZE, ["planner"])]))
    model = registry.get("planner")
    assert isinstance(model, ScriptedModel)
    inbox = model.calls[0]["payload"]["inbox"]
    assert inbox[0]["data"]["type"] == CHANGE_FREEZE


def test_writer_only_rewrites_when_timing_is_routed() -> None:
    status = json.dumps({"message": "m", "next_update_minutes": 30})
    registry = scripted_registry({"writer": lambda s, p: status})
    writer = WriterAgent(registry)
    state = _state(triage={"severity": "sev1", "service": "x", "customer_facing": True})

    assert (
        _run(writer.run(state, [_msg(STATUS_TIMING, ["writer"])]))["status"]["next_update_minutes"]
        == 30
    )
    assert (
        _run(writer.run({**state, "status": {"message": "m", "next_update_minutes": 30}}, [])) == {}
    )
    assert writer.owns == {STATUS_TIMING}


# ── End to end with fake models ───────────────────────────────────────────────


def test_end_to_end_resolves_the_freeze_and_the_timing() -> None:
    registry = offline_registry()
    result = _run(
        handle_incident(
            DEMO_REPORT,
            registry=registry,
            frozen_services=DEMO_FROZEN,
            update_promise_minutes=DEMO_PROMISE_MINUTES,
        )
    )

    assert result.converged is True
    assert result.rounds == 2
    assert result.fix is not None and result.fix["action"] == "rollback"
    assert result.status is not None and result.status["next_update_minutes"] == 30
    assert result.triage["severity"] == "sev1"

    assert result.conflict_types_per_round == (
        tuple(sorted([CHANGE_FREEZE, ROLLOUT_WIDTH, STATUS_TIMING])),
        (),
    )


def test_end_to_end_calls_every_agent_model_through_the_registry() -> None:
    registry = offline_registry()
    _run(
        handle_incident(
            DEMO_REPORT,
            registry=registry,
            frozen_services=DEMO_FROZEN,
            update_promise_minutes=DEMO_PROMISE_MINUTES,
        )
    )
    for name in ("triage", "planner", "writer"):
        model = registry.get(name)
        assert isinstance(model, ScriptedModel)
        assert model.calls, f"{name} was never called"
