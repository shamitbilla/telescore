"""Blueprint view: turns the internal Blueprint into what a teacher sees.

- Whole-number questions per chapter that always sum to the paper's total (25),
  by largest-remainder rounding of expected_questions.
- Chapters that round to 0 say "probably none" with their chance of appearing.
- Style as whole percentages, trend with both yearly shares, topics with repeated
  patterns flagged.
- Internal fields (`range`, `validation`) are never included.

Pure function, no I/O.
"""

from typing import Literal

from pydantic import BaseModel

from telescore.core.models import Blueprint, ChapterForecast, PaperFormat
from telescore.core.syllabus import unit_order
from telescore.engine.rounding import largest_remainder


class StyleView(BaseModel):
    """Question style as whole percentages summing to 100."""

    numerical_percent: int
    calculation_percent: int
    theory_percent: int


class TrendView(BaseModel):
    """Direction of change with the chapter's share of the paper in each year (percent, 1 dp)."""

    direction: Literal["growing", "steady", "shrinking"]
    share_2024_percent: float
    share_2025_percent: float


class PatternView(BaseModel):
    """A problem pattern and whether it has repeated across papers."""

    pattern_id: str
    name: str
    count: int
    repeated: bool


class TopicView(BaseModel):
    """A subtopic with its patterns; `has_repeated_pattern` flags topics worth drilling."""

    name: str
    count: int
    has_repeated_pattern: bool
    patterns: list[PatternView]


class ChapterView(BaseModel):
    """One chapter as a teacher sees it."""

    unit_id: str
    name: str
    questions: int
    probably_none: bool
    chance_percent: int  # chance of at least one question
    label: str  # e.g. "3 questions" or "probably none (35% chance)"
    style: StyleView
    trend: TrendView
    topics: list[TopicView]


class BlueprintView(BaseModel):
    """The teacher-facing blueprint. Contains no `range` and no `validation`."""

    blueprint_id: str
    exam: str
    subject: str
    target: str
    model_version: str
    created_at: str
    paper_format: PaperFormat
    total_questions: int
    chapters: list[ChapterView]


def _label(questions: int, chance_percent: int) -> str:
    """Human label for a chapter's predicted question count."""
    if questions == 0:
        return f"probably none ({chance_percent}% chance)"
    return f"{questions} question" + ("" if questions == 1 else "s")


def _style_view(chapter: ChapterForecast) -> StyleView:
    """Style fractions as whole percentages that sum to 100."""
    s = chapter.style
    numerical, calculation, theory = largest_remainder([s.numerical, s.calculation, s.theory], 100)
    return StyleView(numerical_percent=numerical, calculation_percent=calculation, theory_percent=theory)


def _chapter_view(chapter: ChapterForecast, questions: int) -> ChapterView:
    """Build the teacher view of one chapter given its rounded question count."""
    chance = round(chapter.p_appears * 100)
    topics = [
        TopicView(
            name=t.name,
            count=t.count,
            has_repeated_pattern=any(p.repeated for p in t.patterns),
            patterns=[PatternView(pattern_id=p.pattern_id, name=p.name, count=p.count, repeated=p.repeated) for p in t.patterns],
        )
        for t in chapter.topics
    ]
    return ChapterView(
        unit_id=chapter.unit_id,
        name=chapter.name,
        questions=questions,
        probably_none=questions == 0,
        chance_percent=chance,
        label=_label(questions, chance),
        style=_style_view(chapter),
        trend=TrendView(
            direction=chapter.trend.direction,
            share_2024_percent=round(chapter.trend.share_2024 * 100, 1),
            share_2025_percent=round(chapter.trend.share_2025 * 100, 1),
        ),
        topics=topics,
    )


def build_blueprint_view(blueprint: Blueprint) -> BlueprintView:
    """Return the teacher view of a blueprint, chapters sorted by predicted questions (most first)."""
    total = blueprint.paper_format.total_questions
    counts = largest_remainder([c.expected_questions for c in blueprint.chapters], total)
    paired = sorted(
        zip(blueprint.chapters, counts),
        key=lambda pair: (-pair[1], -pair[0].expected_questions, unit_order(pair[0].unit_id)),
    )
    return BlueprintView(
        blueprint_id=blueprint.blueprint_id,
        exam=blueprint.exam,
        subject=blueprint.subject,
        target=blueprint.target,
        model_version=blueprint.model_version,
        created_at=blueprint.created_at,
        paper_format=blueprint.paper_format,
        total_questions=total,
        chapters=[_chapter_view(chapter, n) for chapter, n in paired],
    )
