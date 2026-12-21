"""Adapters that wrap provider SDKs as :class:`~accordant_agents.models.ModelClient`.

Each adapter lives in its own module and imports its SDK lazily, so importing
this package never requires an optional extra:

- :mod:`accordant_agents.adapters.anthropic_adapter` (extra ``anthropic``)
- :mod:`accordant_agents.adapters.openai_adapter` (extra ``openai``)
- :mod:`accordant_agents.adapters.langchain_adapter` (extra ``langchain``)
"""
