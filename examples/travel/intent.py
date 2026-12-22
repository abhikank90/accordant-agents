"""Intent parsing: a model turns the request into a structured ``TripIntent``."""

from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from accordant_agents import ChatMessage, CoordinationError, ModelRegistry

SYSTEM_PROMPT = (
    "Extract trip details from the user's request. Reply with one JSON object and nothing "
    "else, with keys: destination (string), origin (string or null), budget_usd (number or "
    "null), duration_days (integer or null), travel_month (string or null), travel_year "
    "(integer or null), interests (list of strings), raw_query (string)."
)


class IntentError(ValueError):
    """The model reply could not be read as a trip intent."""


class TripIntent(BaseModel):
    """What the traveller asked for."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    destination: str = Field(min_length=1)
    origin: str | None = None
    budget_usd: float | None = Field(default=None, gt=0)
    duration_days: int | None = Field(default=None, ge=1)
    travel_month: str | None = None
    travel_year: int | None = None
    interests: tuple[str, ...] = ()
    raw_query: str = ""


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines)
    return stripped


class IntentAgent:
    """Parses a trip request with the model registered under ``model``."""

    name = "intent"
    model = "intent"

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    async def parse(self, query: str) -> TripIntent:
        client = self._registry.for_agent(self)
        if client is None:
            raise CoordinationError("the intent agent has no model")
        reply = await client.complete(
            [
                ChatMessage(role="system", content=SYSTEM_PROMPT),
                ChatMessage(role="user", content=query),
            ],
            max_tokens=512,
            temperature=0.0,
        )
        try:
            return TripIntent.model_validate(json.loads(_strip_fence(reply.text)))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise IntentError(f"model reply is not a valid trip intent: {exc}") from exc
