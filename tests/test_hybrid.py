"""Hybrid detection: proposal parsing, validators, and the detector. Fake models only."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from accordant_agents.conflicts import Conflict
from accordant_agents.errors import CoordinationError
from accordant_agents.hybrid import (
    CandidateConflict,
    Confirmed,
    Rejected,
    RuleBackedValidator,
    SumLimitValidator,
    parse_candidates,
    validators_for,
)
from tests.fakes import location_rule


def _candidate(**overrides: Any) -> CandidateConflict:
    fields: dict[str, Any] = {
        "conflict_type": "location",
        "agents": ["agent_a"],
        "hypothesis": "maybe far apart",
        "evidence": ["a", "b"],
        "confidence": 0.5,
    }
    fields.update(overrides)
    return CandidateConflict(**fields)


def _reply(candidates: list[dict[str, Any]]) -> str:
    return json.dumps({"candidates": candidates})


_VALID_ITEM: dict[str, Any] = {
    "conflict_type": "timing",
    "agents": ["agent_b"],
    "hypothesis": "gap too long",
    "evidence": ["gap 90"],
    "confidence": 0.9,
}


# ── Parsing ───────────────────────────────────────────────────────────────────


def test_parses_object_with_candidates() -> None:
    parsed = parse_candidates(_reply([_VALID_ITEM]))
    assert parsed is not None
    (candidate,) = parsed
    assert candidate.conflict_type == "timing"
    assert candidate.agents == ["agent_b"]
    assert candidate.suggested_rule is None


def test_parses_bare_list() -> None:
    parsed = parse_candidates(json.dumps([_VALID_ITEM]))
    assert parsed is not None and len(parsed) == 1


def test_parses_empty_proposal() -> None:
    assert parse_candidates(_reply([])) == []


def test_strips_a_markdown_fence() -> None:
    fenced = "```json\n" + _reply([_VALID_ITEM]) + "\n```"
    parsed = parse_candidates(fenced)
    assert parsed is not None and len(parsed) == 1


def test_strips_an_unlabelled_fence() -> None:
    parsed = parse_candidates("```\n" + json.dumps([_VALID_ITEM]) + "\n```")
    assert parsed is not None


@pytest.mark.parametrize(
    "text",
    [
        "not json at all",
        "",
        "42",
        '"a string"',
        json.dumps({"candidates": 3}),
        json.dumps({"other": []}),
        _reply([{"conflict_type": "timing"}]),  # missing required fields
        _reply([{**_VALID_ITEM, "confidence": 1.5}]),  # out of range
        _reply([{**_VALID_ITEM, "agents": []}]),  # no agents
        _reply([{**_VALID_ITEM, "evidence": "not a list"}]),
        _reply([_VALID_ITEM, {"conflict_type": ""}]),  # one bad item spoils the reply
    ],
)
def test_malformed_replies_are_rejected_wholesale(text: str) -> None:
    assert parse_candidates(text) is None


def test_candidate_schema_rejects_bad_fields_directly() -> None:
    with pytest.raises(ValidationError):
        CandidateConflict(conflict_type="", agents=["a"], hypothesis="h", confidence=0.1)


# ── Rule-backed validation ────────────────────────────────────────────────────


def test_rule_backed_confirms_when_the_rule_fires() -> None:
    validator = RuleBackedValidator({"location": [location_rule]})
    state = {"location_a": "north", "location_b": "south"}
    verdict = validator.validate(_candidate(), state)
    assert isinstance(verdict, Confirmed)
    assert verdict.conflict.type == "location"
    assert verdict.conflict.fingerprint == location_rule(state)[0].fingerprint


def test_rule_backed_rejects_when_the_rule_does_not_fire() -> None:
    validator = RuleBackedValidator({"location": [location_rule]})
    verdict = validator.validate(_candidate(), {"location_a": "x", "location_b": "x"})
    assert isinstance(verdict, Rejected)
    assert "did not fire" in verdict.reason


def test_rule_backed_rejects_a_type_it_has_no_rules_for() -> None:
    validator = RuleBackedValidator({"location": [location_rule]})
    verdict = validator.validate(_candidate(conflict_type="other"), {})
    assert isinstance(verdict, Rejected)


def test_rule_backed_reports_a_failing_rule_as_rejection() -> None:
    def broken(state: Mapping[str, Any]) -> list[Conflict]:
        raise RuntimeError("rule blew up")

    verdict = RuleBackedValidator({"location": [broken]}).validate(_candidate(), {})
    assert isinstance(verdict, Rejected)
    assert "rule blew up" in verdict.reason


def test_rule_backed_ignores_conflicts_of_other_types() -> None:
    def wrong_type(state: Mapping[str, Any]) -> list[Conflict]:
        return [Conflict(type="timing", agents=("x",))]

    verdict = RuleBackedValidator({"location": [wrong_type]}).validate(_candidate(), {})
    assert isinstance(verdict, Rejected)


def test_rule_backed_constraint_types_are_the_rule_keys() -> None:
    validator = RuleBackedValidator({"location": [location_rule], "timing": []})
    assert validator.constraint_types == frozenset({"location", "timing"})


def test_rule_backed_does_not_mutate_the_state_it_is_given() -> None:
    state = {"location_a": "north", "location_b": "south"}
    RuleBackedValidator({"location": [location_rule]}).validate(_candidate(), state)
    assert state == {"location_a": "north", "location_b": "south"}


# ── Sum-limit validation ──────────────────────────────────────────────────────


def _sum_validator() -> SumLimitValidator:
    return SumLimitValidator(
        "budget_breach", terms=["cost_a", "cost_b"], limit="budget", agents=["agent_a", "agent_b"]
    )


def test_sum_limit_confirms_when_the_total_exceeds_the_limit() -> None:
    verdict = _sum_validator().validate(
        _candidate(conflict_type="budget_breach"), {"cost_a": 60, "cost_b": 50, "budget": 100}
    )
    assert isinstance(verdict, Confirmed)
    assert verdict.conflict.type == "budget_breach"
    assert verdict.conflict.agents == ("agent_a", "agent_b")
    assert verdict.conflict.evidence == {"limit": 100.0, "total": 110.0}


def test_sum_limit_rejects_a_total_at_or_under_the_limit() -> None:
    validator = _sum_validator()
    candidate = _candidate(conflict_type="budget_breach")
    for state in (
        {"cost_a": 60, "cost_b": 40, "budget": 100},
        {"cost_a": 10, "cost_b": 10, "budget": 100},
    ):
        verdict = validator.validate(candidate, state)
        assert isinstance(verdict, Rejected)
        assert "within limit" in verdict.reason


@pytest.mark.parametrize(
    "state",
    [
        {"cost_a": 60, "budget": 100},  # missing term
        {"cost_a": 60, "cost_b": 50},  # missing limit
        {"cost_a": "60", "cost_b": 50, "budget": 100},  # string, not a number
        {"cost_a": True, "cost_b": 50, "budget": 100},  # bool is not a number
        {"cost_a": None, "cost_b": 50, "budget": 100},
    ],
)
def test_sum_limit_rejects_when_the_violation_is_not_derivable(state: dict[str, Any]) -> None:
    verdict = _sum_validator().validate(_candidate(conflict_type="budget_breach"), state)
    assert isinstance(verdict, Rejected)
    assert "not derivable" in verdict.reason


@pytest.mark.parametrize(
    "kwargs",
    [
        {"constraint_type": " ", "terms": ["a"], "limit": "b", "agents": ["x"]},
        {"constraint_type": "t", "terms": [], "limit": "b", "agents": ["x"]},
        {"constraint_type": "t", "terms": ["a"], "limit": "b", "agents": []},
    ],
)
def test_sum_limit_validates_its_configuration(kwargs: dict[str, Any]) -> None:
    with pytest.raises(CoordinationError):
        SumLimitValidator(**kwargs)


def test_sum_limit_constraint_types() -> None:
    assert _sum_validator().constraint_types == frozenset({"budget_breach"})


# ── Validator lookup ──────────────────────────────────────────────────────────


def test_validators_for_returns_only_those_that_cover_the_type_in_order() -> None:
    first = RuleBackedValidator({"location": [location_rule]})
    second = _sum_validator()
    third = RuleBackedValidator({"location": []})
    assert validators_for(_candidate(), [first, second, third]) == [first, third]
    assert validators_for(_candidate(conflict_type="unknown"), [first, second]) == []
