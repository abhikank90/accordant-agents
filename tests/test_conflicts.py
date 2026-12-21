"""Tests for the conflict model and its stable fingerprint."""

from __future__ import annotations

import random
import string
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from accordant_agents.conflicts import Conflict, normalize_text, normalize_value

HEX = set(string.hexdigits.lower())

# SHA-256 of {"type":"timing","agents":["a","b"],"evidence":{"gap":2}} in canonical JSON,
# cross-checked with an independent hashlib computation.
PINNED_TIMING_FINGERPRINT = "2a603f8a256408220b9ab45d9ebbb6a1cf460c220c4f896f68436682e8acbe70"


def _json_values(text: st.SearchStrategy[str]) -> st.SearchStrategy[Any]:
    """JSON-like values whose dict keys cannot collide after normalization."""
    scalars = (
        st.none()
        | st.booleans()
        | st.integers(min_value=-(10**6), max_value=10**6)
        | st.floats(allow_nan=False, allow_infinity=False, width=64)
        | text
    )
    keys = st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=6)
    return st.recursive(
        scalars,
        lambda children: (
            st.lists(children, max_size=4) | st.dictionaries(keys, children, max_size=4)
        ),
        max_leaves=12,
    )


any_text = st.text(max_size=12)
ascii_text = st.text(alphabet=string.ascii_letters + string.digits + " ", max_size=12)
evidence_dicts = st.dictionaries(
    st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=6),
    _json_values(any_text),
    max_size=4,
)
ascii_evidence_dicts = st.dictionaries(
    st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=6),
    _json_values(ascii_text),
    max_size=4,
)


def _permute(value: Any, rng: random.Random) -> Any:
    """Return a structurally equal value with dict keys and list items reordered."""
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _permute(v, rng) for k, v in items}
    if isinstance(value, list):
        items = [_permute(v, rng) for v in value]
        rng.shuffle(items)
        return items
    return value


def _reformat(value: Any) -> Any:
    """Pad and re-space strings without changing their words or case."""
    if isinstance(value, dict):
        return {f"  {k}  ": _reformat(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_reformat(v) for v in value]
    if isinstance(value, str):
        return "  " + value.replace(" ", "   ") + "\t"
    return value


def _upper(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _upper(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_upper(v) for v in value]
    if isinstance(value, str):
        return value.upper()
    return value


def _conflict(evidence: dict[str, Any], **overrides: Any) -> Conflict:
    fields: dict[str, Any] = {"type": "location", "agents": ("agent_a", "agent_c")}
    fields.update(overrides)
    fields["evidence"] = evidence
    return Conflict(**fields)


# ── Model validation ──────────────────────────────────────────────────────────


def test_conflict_defaults() -> None:
    conflict = Conflict(type="location", agents=("agent_a",))
    assert conflict.evidence == {}
    assert conflict.severity == "normal"


def test_conflict_is_frozen() -> None:
    conflict = Conflict(type="location", agents=("agent_a",))
    with pytest.raises(ValidationError):
        conflict.type = "other"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"type": "", "agents": ("a",)},
        {"type": "   ", "agents": ("a",)},
        {"type": "t", "agents": ()},
        {"type": "t", "agents": ("a",), "severity": "catastrophic"},
        {"type": "t", "agents": ("a",), "description": "prose is not part of a conflict"},
    ],
)
def test_conflict_rejects_invalid_fields(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Conflict(**kwargs)


# ── Normalization helpers ─────────────────────────────────────────────────────


def test_normalize_text_collapses_whitespace_and_case() -> None:
    assert normalize_text("  Station\t  NEAR   Beach \n") == "station near beach"


def test_normalize_value_rejects_non_finite_floats() -> None:
    with pytest.raises(ValueError, match="non-finite"):
        normalize_value(float("nan"))
    with pytest.raises(ValueError, match="non-finite"):
        normalize_value(float("inf"))


def test_normalize_value_rejects_colliding_keys() -> None:
    with pytest.raises(ValueError, match="collide"):
        normalize_value({"Area": 1, "area ": 2})


def test_normalize_value_rejects_unsupported_types() -> None:
    with pytest.raises(TypeError, match="unsupported"):
        normalize_value({"when": object()})


def test_normalize_value_turns_integral_floats_into_ints() -> None:
    assert normalize_value(3.0) == 3
    assert isinstance(normalize_value(3.0), int)
    assert normalize_value(2.5) == 2.5
    assert normalize_value(1.0000004) == 1


# ── Fingerprint: basic properties ─────────────────────────────────────────────


def test_fingerprint_is_sha256_hex() -> None:
    fingerprint = _conflict({"city": "Lisbon"}).fingerprint
    assert len(fingerprint) == 64
    assert set(fingerprint) <= HEX


def test_fingerprint_is_deterministic() -> None:
    assert _conflict({"city": "Lisbon"}).fingerprint == _conflict({"city": "Lisbon"}).fingerprint


def test_fingerprint_ignores_severity() -> None:
    low = _conflict({"city": "Lisbon"}, severity="low")
    high = _conflict({"city": "Lisbon"}, severity="high")
    assert low.fingerprint == high.fingerprint


def test_fingerprint_depends_on_agent_set() -> None:
    first = _conflict({}, agents=("agent_a", "agent_c"))
    second = _conflict({}, agents=("agent_a", "agent_b"))
    assert first.fingerprint != second.fingerprint


def test_fingerprint_depends_on_type() -> None:
    assert _conflict({}, type="location").fingerprint != _conflict({}, type="timing").fingerprint


def test_fingerprint_matches_pinned_vector() -> None:
    # Regression pin for the canonical encoding: an accidental change to how a
    # conflict is serialised would silently re-identify every stored conflict.
    conflict = Conflict(type="Timing", agents=("b", "a"), evidence={"gap": 2.0})
    assert conflict.fingerprint == PINNED_TIMING_FINGERPRINT


# ── Fingerprint: invariance (hypothesis) ──────────────────────────────────────


@settings(max_examples=150, deadline=None)
@given(evidence=evidence_dicts, seed=st.integers(min_value=0, max_value=10**6))
def test_fingerprint_ignores_key_and_item_order(evidence: dict[str, Any], seed: int) -> None:
    shuffled = _permute(evidence, random.Random(seed))
    assert _conflict(evidence).fingerprint == _conflict(shuffled).fingerprint


@settings(max_examples=150, deadline=None)
@given(evidence=evidence_dicts)
def test_fingerprint_ignores_formatting(evidence: dict[str, Any]) -> None:
    assert _conflict(evidence).fingerprint == _conflict(_reformat(evidence)).fingerprint


@settings(max_examples=150, deadline=None)
@given(evidence=ascii_evidence_dicts)
def test_fingerprint_ignores_letter_case(evidence: dict[str, Any]) -> None:
    assert _conflict(evidence).fingerprint == _conflict(_upper(evidence)).fingerprint


@settings(max_examples=150, deadline=None)
@given(
    evidence=evidence_dicts,
    agents=st.lists(st.sampled_from(["agent_a", "agent_b", "AGENT_C"]), min_size=1, max_size=5),
)
def test_fingerprint_ignores_agent_order_and_duplicates(
    evidence: dict[str, Any], agents: list[str]
) -> None:
    canonical = _conflict(evidence, agents=tuple(sorted(set(agents), key=str.casefold)))
    reordered = _conflict(evidence, agents=tuple(reversed(agents)) + tuple(agents))
    assert canonical.fingerprint == reordered.fingerprint


@settings(max_examples=150, deadline=None)
@given(value=st.integers(min_value=-(10**9), max_value=10**9))
def test_integer_and_float_spellings_match(value: int) -> None:
    assert _conflict({"n": value}).fingerprint == _conflict({"n": float(value)}).fingerprint


@settings(max_examples=150, deadline=None)
@given(value=st.floats(allow_nan=False, allow_infinity=False, width=64))
def test_float_noise_below_precision_is_ignored(value: float) -> None:
    rounded = round(value, 6)
    assert _conflict({"x": value}).fingerprint == _conflict({"x": rounded}).fingerprint


@settings(max_examples=150, deadline=None)
@given(first=st.text(min_size=1, max_size=10), second=st.text(min_size=1, max_size=10))
def test_distinct_types_have_distinct_fingerprints(first: str, second: str) -> None:
    if not first.strip() or not second.strip():
        return
    if normalize_text(first) == normalize_text(second):
        return
    assert _conflict({}, type=first).fingerprint != _conflict({}, type=second).fingerprint


@settings(max_examples=150, deadline=None)
@given(first=evidence_dicts, second=evidence_dicts)
def test_distinct_evidence_has_distinct_fingerprints(
    first: dict[str, Any], second: dict[str, Any]
) -> None:
    if normalize_value(first) == normalize_value(second):
        return
    assert _conflict(first).fingerprint != _conflict(second).fingerprint
