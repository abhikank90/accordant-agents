"""Lazy import of optional provider SDKs."""

from __future__ import annotations

import importlib
from types import ModuleType

from accordant_agents.errors import MissingDependencyError


def load_provider(module_name: str, extra: str) -> ModuleType:
    """Import ``module_name``, or raise :class:`MissingDependencyError` naming ``extra``."""
    try:
        return importlib.import_module(module_name)
    except ImportError as exc:
        raise MissingDependencyError(
            f"{module_name!r} is not installed; install it with "
            f'pip install "accordant-agents[{extra}]"'
        ) from exc
