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


class ModelReplyError(RuntimeError):
    """A model returned no usable text.

    ``reason`` is ``"truncated"`` when the reply was cut off at the token limit, and
    ``"empty"`` when it contained no text. ``model`` names the model that replied.
    """

    def __init__(self, model: str, reason: str) -> None:
        self.model = model
        self.reason = reason
        if reason == "truncated":
            message = (
                f"model {model!r} stopped at the token limit before finishing its reply; "
                "raise max_tokens"
            )
        else:
            message = f"model {model!r} returned an empty reply"
        super().__init__(message)


class MissingDependencyError(ImportError):
    """An optional provider package is not installed.

    The message names the extra that installs it, for example
    ``pip install "accordant-agents[anthropic]"``.
    """
