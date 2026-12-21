"""Exceptions raised by the coordinator."""

from __future__ import annotations


class CoordinationError(ValueError):
    """Base class for invalid coordinator configuration or behaviour."""


class OwnershipError(CoordinationError):
    """A constraint type has zero owners or several owners."""


class RuleError(CoordinationError):
    """A rule emitted a conflict that does not match its registered constraint type."""
