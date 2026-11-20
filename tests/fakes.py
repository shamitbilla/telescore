"""Test doubles shared across test modules."""

from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

Reply = BaseModel | Exception | Callable[[str, str | None], BaseModel]


class FakeGemini:
    """Stands in for GeminiClient.generate_json.

    Each call takes the next reply from `replies` (the last one repeats). A reply may be a
    model to return, an exception to raise, or a function of (prompt, system_instruction).
    With no replies, every call returns the DRAFT it was given unchanged (always valid).
    Every call is recorded in `calls` as (prompt, system_instruction) and `options`.
    """

    def __init__(self, *replies: Reply) -> None:
        """Queue replies."""
        self.replies: list[Reply] = list(replies) or [echo_draft]
        self.calls: list[tuple[str, str | None]] = []
        self.options: list[dict[str, object]] = []

    def generate_json(
        self,
        contents: str,
        schema: type[T],
        system_instruction: str | None = None,
        thinking_level: str | None = None,
        timeout_s: float | None = None,
    ) -> T:
        """Return or raise the next queued reply."""
        self.calls.append((contents, system_instruction))
        self.options.append({"thinking_level": thinking_level, "timeout_s": timeout_s})
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply) and not isinstance(reply, BaseModel):
            reply = reply(contents, system_instruction)
        assert isinstance(reply, schema)
        return reply


def echo_draft(prompt: str, _system: str | None) -> BaseModel:
    """Reply with the DRAFT from the prompt, with "Gemini: " in front of the headline."""
    from telescore.core.models import ReportContent

    draft_json = prompt.split("DRAFT:\n", 1)[1].split("\n\nYour previous", 1)[0]
    draft = ReportContent.model_validate_json(draft_json)
    return draft.model_copy(update={"headline": "Gemini: " + draft.headline})
