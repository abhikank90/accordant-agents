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


# ── Detector ──────────────────────────────────────────────────────────────────

import asyncio  # noqa: E402
from decimal import Decimal  # noqa: E402

from accordant_agents.cost import CostTracker, Price, PriceTable  # noqa: E402
from accordant_agents.events import EventBus, EventKind, MemorySink  # noqa: E402
from accordant_agents.hybrid import (  # noqa: E402
    DetectionOutcome,
    HybridDetector,
    default_prompt,
)
from accordant_agents.models import TokenUsage  # noqa: E402
from tests.fakes import FakeModel  # noqa: E402

BUDGET_TYPE = "budget_breach"


def _budget_validator() -> SumLimitValidator:
    return SumLimitValidator(
        BUDGET_TYPE, terms=["cost_a", "cost_b"], limit="budget", agents=["agent_a", "agent_b"]
    )


def _location_validator() -> RuleBackedValidator:
    return RuleBackedValidator({"location": [location_rule]})


OVER_BUDGET = {"cost_a": 60, "cost_b": 50, "budget": 100}
MIXED_STATE = {**OVER_BUDGET, "location_a": "x", "location_b": "x"}


def _proposal(*items: dict[str, Any]) -> str:
    return json.dumps({"candidates": list(items)})


def _budget_item(**overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "conflict_type": BUDGET_TYPE,
        "agents": ["writer"],
        "hypothesis": "the total looks too high",
        "evidence": ["60 + 50"],
        "suggested_rule": None,
        "confidence": 0.7,
    }
    item.update(overrides)
    return item


def _location_item() -> dict[str, Any]:
    return {**_budget_item(), "conflict_type": "location", "hypothesis": "far apart?"}


def _detect(detector: HybridDetector, state: Mapping[str, Any], **kwargs: Any) -> DetectionOutcome:
    return asyncio.run(detector.detect(state, **kwargs))


def _detector(reply: str, **kwargs: Any) -> tuple[HybridDetector, FakeModel]:
    model = FakeModel("fake", reply=reply, usage=TokenUsage(input_tokens=3, output_tokens=2))
    validators = kwargs.pop("validators", [_budget_validator(), _location_validator()])
    return HybridDetector(model, validators, **kwargs), model


def test_confirmed_and_rejected_proposals_are_separated() -> None:
    detector, _ = _detector(_proposal(_location_item(), _budget_item()))
    outcome = _detect(detector, MIXED_STATE)

    assert outcome.malformed is False
    (confirmed,) = outcome.confirmed
    assert confirmed.conflict.type == BUDGET_TYPE
    assert confirmed.conflict.evidence == {"limit": 100.0, "total": 110.0}
    ((candidate, rejected),) = outcome.rejected
    assert candidate.conflict_type == "location"
    assert "did not fire" in rejected.reason


def test_unverifiable_claim_is_rejected_even_when_the_model_is_confident() -> None:
    detector, _ = _detector(_proposal(_budget_item(confidence=1.0)))
    outcome = _detect(detector, {"cost_a": 1, "budget": 100})
    assert outcome.confirmed == ()
    ((_, rejected),) = outcome.rejected
    assert "not derivable" in rejected.reason


def test_confirmed_fingerprint_ignores_how_the_model_worded_it() -> None:
    first, _ = _detector(_proposal(_budget_item()))
    second, _ = _detector(
        _proposal(
            _budget_item(
                agents=["someone_else"],
                hypothesis="a different story",
                evidence=["other words", "more"],
                suggested_rule="keep it under budget",
                confidence=0.1,
            )
        )
    )
    (a,) = _detect(first, OVER_BUDGET).confirmed
    (b,) = _detect(second, OVER_BUDGET).confirmed
    assert a.conflict.fingerprint == b.conflict.fingerprint
    expected = Conflict(
        type=BUDGET_TYPE, agents=("agent_a", "agent_b"), evidence={"limit": 100, "total": 110}
    )
    assert a.conflict.fingerprint == expected.fingerprint


def test_rule_confirmation_matches_the_rule_detected_fingerprint() -> None:
    detector, _ = _detector(_proposal(_location_item()), validators=[_location_validator()])
    (confirmed,) = _detect(detector, {"location_a": "north", "location_b": "south"}).confirmed
    assert (
        confirmed.conflict.fingerprint
        == location_rule({"location_a": "north", "location_b": "south"})[0].fingerprint
    )


@pytest.mark.parametrize(
    "reply",
    [
        "I think there might be a conflict.",
        json.dumps({"candidates": [{"conflict_type": BUDGET_TYPE}]}),
        _proposal(_budget_item(confidence=2.0)),
    ],
)
def test_malformed_output_is_rejected_with_one_event(reply: str) -> None:
    sink = MemorySink()
    detector, _ = _detector(reply)
    outcome = _detect(detector, OVER_BUDGET, run_id="r", round_num=1, bus=EventBus([sink]))

    assert outcome.malformed is True
    assert outcome.confirmed == () and outcome.rejected == ()
    (event,) = sink.events
    assert event.kind is EventKind.CONFLICT_REJECTED
    assert event.attributes["reason"] == "malformed_output"


def test_empty_proposal_produces_no_events_and_no_conflicts() -> None:
    sink = MemorySink()
    detector, _ = _detector(_proposal())
    outcome = _detect(detector, OVER_BUDGET, bus=EventBus([sink]))
    assert outcome.malformed is False
    assert outcome.confirmed == () and outcome.rejected == ()
    assert sink.events == ()


def test_missing_validator_for_a_proposed_type_is_rejected() -> None:
    detector, _ = _detector(_proposal(_budget_item(conflict_type="cultural_mismatch")))
    outcome = _detect(detector, OVER_BUDGET)
    ((_, rejected),) = outcome.rejected
    assert "no deterministic validator" in rejected.reason


class _WrongTypeValidator:
    constraint_types = frozenset({BUDGET_TYPE})

    def validate(
        self, candidate: CandidateConflict, state: Mapping[str, Any]
    ) -> Confirmed | Rejected:
        return Confirmed(conflict=Conflict(type="location", agents=("x",)))


def test_validator_confirming_another_type_is_not_routed() -> None:
    detector, _ = _detector(_proposal(_budget_item()), validators=[_WrongTypeValidator()])
    outcome = _detect(detector, OVER_BUDGET)
    assert outcome.confirmed == ()
    ((_, rejected),) = outcome.rejected
    assert "different constraint type" in rejected.reason


def test_later_validator_can_confirm_after_an_earlier_one_rejects() -> None:
    rejects_first = RuleBackedValidator({BUDGET_TYPE: []})
    detector, _ = _detector(
        _proposal(_budget_item()), validators=[rejects_first, _budget_validator()]
    )
    (confirmed,) = _detect(detector, OVER_BUDGET).confirmed
    assert confirmed.conflict.type == BUDGET_TYPE


def test_detector_reports_the_union_of_validator_types() -> None:
    detector, _ = _detector("{}", validators=[_budget_validator(), _location_validator()])
    assert detector.constraint_types == frozenset({BUDGET_TYPE, "location"})
    assert detector.name == "hybrid_detector"


def test_detector_configuration_is_checked() -> None:
    with pytest.raises(CoordinationError, match="at least one validator"):
        HybridDetector(FakeModel(), [])
    with pytest.raises(CoordinationError, match="must not be blank"):
        HybridDetector(FakeModel(), [_budget_validator()], name=" ")


def test_detection_does_not_mutate_the_state() -> None:
    state = {**MIXED_STATE}
    detector, _ = _detector(_proposal(_location_item(), _budget_item()))
    _detect(detector, state)
    assert state == MIXED_STATE


def test_events_carry_model_tokens_cost_and_proposer() -> None:
    price = Price(input_per_million=Decimal("1"), output_per_million=Decimal("1"))
    tracker = CostTracker(PriceTable({"fake": price}))
    sink = MemorySink()
    detector, _ = _detector(_proposal(_location_item(), _budget_item()), cost_tracker=tracker)
    outcome = _detect(detector, MIXED_STATE, run_id="run-h", round_num=2, bus=EventBus([sink]))

    kinds = [e.kind for e in sink.events]
    assert kinds == [
        EventKind.CONFLICT_PROPOSED,
        EventKind.CONFLICT_REJECTED,
        EventKind.CONFLICT_PROPOSED,
        EventKind.CONFLICT_CONFIRMED,
    ]
    for event in sink.events:
        assert event.run_id == "run-h"
        assert event.round == 2
        assert event.agent == "hybrid_detector"
        assert event.model == "fake"
        assert (event.input_tokens, event.output_tokens) == (3, 2)
        assert event.cost == Decimal("0.000005")
        assert event.currency == "USD"
        assert event.attributes["call_id"] == outcome.call_id

    confirmed = sink.of_kind(EventKind.CONFLICT_CONFIRMED)[0]
    assert confirmed.fingerprint == outcome.confirmed[0].conflict.fingerprint
    assert confirmed.constraint_type == BUDGET_TYPE


def test_proposed_wording_is_withheld_unless_content_is_captured() -> None:
    detector, _ = _detector(_proposal(_budget_item(hypothesis="secret wording")))
    sink = MemorySink()
    _detect(detector, OVER_BUDGET, bus=EventBus([sink]))
    (proposed,) = sink.of_kind(EventKind.CONFLICT_PROPOSED)
    assert proposed.output is None

    open_sink = MemorySink()
    detector2, _ = _detector(_proposal(_budget_item(hypothesis="secret wording")))
    _detect(detector2, OVER_BUDGET, bus=EventBus([open_sink], capture_content=True))
    (shown,) = open_sink.of_kind(EventKind.CONFLICT_PROPOSED)
    assert shown.output == "secret wording"


def test_usage_is_recorded_under_the_detector_name() -> None:
    tracker = CostTracker(
        PriceTable({"fake": Price(input_per_million=Decimal("1"), output_per_million=Decimal("1"))})
    )
    detector, _ = _detector(_proposal(_budget_item()), cost_tracker=tracker)
    _detect(detector, OVER_BUDGET)
    summary = tracker.summary()
    assert summary.by_agent["hybrid_detector"].calls == 1
    assert summary.by_agent["hybrid_detector"].input_tokens == 3


def test_prompts_are_built_from_the_configured_parts() -> None:
    detector, model = _detector(
        _proposal(),
        system_prompt="SYSTEM",
        prompt_builder=lambda state: f"keys={sorted(state)}",
    )
    _detect(detector, {"b": 1, "a": 2})
    messages = model.calls[0]["messages"]
    assert [(m.role, m.content) for m in messages] == [
        ("system", "SYSTEM"),
        ("user", "keys=['a', 'b']"),
    ]


def test_default_prompt_and_system_prompt_describe_the_state_and_types() -> None:
    detector, model = _detector(_proposal())
    _detect(detector, {"budget": 100})
    system, user = model.calls[0]["messages"]
    assert BUDGET_TYPE in system.content and "location" in system.content
    assert user.content == default_prompt({"budget": 100})
    assert '"budget": 100' in user.content


def test_call_ids_are_unique_and_scoped_to_the_round() -> None:
    detector, _ = _detector(_proposal())
    first = _detect(detector, {}, run_id="r", round_num=1)
    second = _detect(detector, {}, run_id="r", round_num=1)
    assert first.call_id == "r:1:1"
    assert second.call_id == "r:1:2"
    assert _detect(detector, {}).call_id == "unscoped:0:3"


def test_detection_works_without_a_bus() -> None:
    detector, _ = _detector(_proposal(_budget_item()))
    assert len(_detect(detector, OVER_BUDGET).confirmed) == 1
