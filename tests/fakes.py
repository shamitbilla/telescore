"""Test doubles shared across test modules."""

from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel

from telescore.core.models import ChapterLine, ReportContent

T = TypeVar("T", bound=BaseModel)

Reply = BaseModel | Exception | Callable[[str, str | None], BaseModel]


def plain_report(headline: str = "Good effort on this test.", chapters: list[str] | None = None) -> ReportContent:
    """A report with no numbers in it, so it always passes the number check."""
    return ReportContent(
        headline=headline,
        actions=["Revise the chapter you found hardest.", "Redo the questions you missed.", "Take another test soon."],
        chapters=[ChapterLine(name=c, line="Keep practising this chapter.") for c in chapters or []],
    )


class FakeGemini:
    """Stands in for GeminiClient.generate_json.

    Each call takes the next reply from `replies` (the last one repeats). A reply may be a
    model to return, an exception to raise, or a function of (prompt, system_instruction).
    Every call is recorded in `calls` as (prompt, system_instruction).
    """

    def __init__(self, *replies: Reply) -> None:
        """Queue replies; with none, every call returns plain_report()."""
        self.replies: list[Reply] = list(replies) or [plain_report()]
        self.calls: list[tuple[str, str | None]] = []

    def generate_json(self, contents: str, schema: type[T], system_instruction: str | None = None) -> T:
        """Return or raise the next queued reply."""
        self.calls.append((contents, system_instruction))
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply) and not isinstance(reply, BaseModel):
            reply = reply(contents, system_instruction)
        assert isinstance(reply, schema)
        return reply
