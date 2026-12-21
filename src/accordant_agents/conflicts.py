"""Typed conflicts and their stable identity.

A conflict's identity is a SHA-256 fingerprint over three things: its constraint
``type``, the set of agents involved, and its ``evidence``. Two conflicts with the
same identity are the same logical conflict, so a conflict that survives a
refinement round keeps its fingerprint and lifecycle tracking can recognise it.

The fingerprint is independent of:

- the order of keys in ``evidence`` and the order of list items (lists are
  treated as unordered collections; order is not meaningful in evidence);
- the order and duplication of ``agents``;
- whitespace and letter case in strings (keys, values, type and agent names);
- integer versus float spelling of the same value (``3`` and ``3.0``), and
  float noise below six decimal places.

It is deliberately *not* affected by ``severity``, so re-grading a conflict does
not split its identity.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

Severity = Literal["low", "normal", "high"]

FLOAT_DECIMALS = 6


def normalize_text(text: str) -> str:
    """Collapse whitespace runs, trim, and casefold a string."""
    return " ".join(text.split()).casefold()


def normalize_value(value: Any) -> Any:
    """Return the canonical form of a JSON-like value used for fingerprinting.

    Raises ``ValueError`` for non-finite floats and for keys that collide after
    normalization, and ``TypeError`` for values that are not JSON-like.
    """
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite float cannot be part of a conflict fingerprint")
        rounded = round(value, FLOAT_DECIMALS)
        return int(rounded) if rounded.is_integer() else rounded
    if isinstance(value, str):
        return normalize_text(value)
    if isinstance(value, list | tuple):
        items = [normalize_value(item) for item in value]
        return sorted(items, key=_canonical_json)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            normalized_key = normalize_text(str(key))
            if normalized_key in out:
                raise ValueError(f"evidence keys collide after normalization: {normalized_key!r}")
            out[normalized_key] = normalize_value(item)
        return out
    raise TypeError(f"unsupported evidence value of type {type(value).__name__}")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


class Conflict(BaseModel):
    """A typed conflict between two or more agents.

    ``type`` names the constraint that is violated. ``agents`` lists the agents
    involved. ``evidence`` holds the structured facts that show the violation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: str = Field(min_length=1)
    agents: tuple[str, ...] = Field(min_length=1)
    evidence: dict[str, JsonValue] = Field(default_factory=dict)
    severity: Severity = "normal"

    @field_validator("type")
    @classmethod
    def _type_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("conflict type must not be blank")
        return value

    @property
    def fingerprint(self) -> str:
        """Return the 64-character hex SHA-256 identity of this conflict."""
        canonical = {
            "type": normalize_text(self.type),
            "agents": sorted({normalize_text(agent) for agent in self.agents}),
            "evidence": normalize_value(self.evidence),
        }
        return hashlib.sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()
