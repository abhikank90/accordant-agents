"""Exceptions raised by the coordinator."""

from __future__ import annotations


class CoordinationError(ValueError):
    """Base class for invalid coordinator configuration or behaviour."""


class OwnershipError(CoordinationError):
    """A constraint type has zero owners or several owners."""


class RuleError(CoordinationError):
    """A rule emitted a conflict that does not match its registered constraint type."""


class UnknownModelError(CoordinationError):
    """An agent or caller asked for a model name that is not registered."""


class DuplicateModelError(CoordinationError):
    """A model name was registered twice."""


class MissingDependencyError(ImportError):
    """An optional provider package is not installed.

    The message names the extra that installs it, for example
    ``pip install "accordant-agents[anthropic]"``.
    """
