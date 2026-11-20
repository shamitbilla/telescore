"""Blueprint view: turns the internal Blueprint into what a teacher sees.

- Whole-number questions per chapter that always sum to the paper's total (25),
  by largest-remainder rounding of expected_questions.
- Chapters that round to 0 say "probably none" with their chance of appearing.
- Style as whole percentages, trend with both yearly shares.
- Topics: the blueprint's topic counts are history, not predictions. The teacher sees
  the chance that at least one question from the topic appears, by splitting the
  chapter's expected questions in proportion to past topic counts:
      expected_topic_qs = chapter.expected_questions x topic.count / sum(topic counts)
      chance = 1 - exp(-expected_topic_qs)
  Topics are sorted by that chance, high to low.
- Repeated question patterns are shown as history: "asked in X of N past papers".
- Internal fields (`range`, `validation`) are never included.

Pure function, no I/O.
"""

import math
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


class RepeatedPatternView(BaseModel):
    """A question pattern that has come up more than once. History, not a prediction."""

    pattern_id: str
    name: str
    papers_asked: int
    papers_total: int
    label: str  # e.g. "History: asked in 2 of 8 past papers"


class TopicView(BaseModel):
    """A subtopic: predicted chance of appearing, plus its history."""

    name: str
    chance_percent: int  # chance at least one question from this topic appears
    label: str  # e.g. "61% chance of at least one question"
    past_questions: int  # history: questions from this topic in the past papers
    repeated_patterns: list[RepeatedPatternView]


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
    history_papers: int  # how many past papers the history fields come from
    history_note: str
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


def chance_at_least_one(expected: float) -> float:
    """Poisson chance of at least one event when `expected` events are expected: 1 - e^-expected."""
    return 1 - math.exp(-expected)


def _topic_views(chapter: ChapterForecast, history_papers: int) -> list[TopicView]:
    """Topics with their predicted chance of appearing, most likely first."""
    total = sum(t.count for t in chapter.topics)
    views = []
    for topic in chapter.topics:
        expected = chapter.expected_questions * topic.count / total if total else 0.0
        chance = round(chance_at_least_one(expected) * 100)
        repeated = [
            RepeatedPatternView(
                pattern_id=p.pattern_id,
                name=p.name,
                papers_asked=min(p.count, history_papers),
                papers_total=history_papers,
                label=f"History: asked in {min(p.count, history_papers)} of {history_papers} past papers",
            )
            for p in sorted(topic.patterns, key=lambda p: (-p.count, p.name))
            if p.repeated
        ]
        views.append(
            TopicView(
                name=topic.name,
                chance_percent=chance,
                label=f"{chance}% chance of at least one question",
                past_questions=topic.count,
                repeated_patterns=repeated,
            )
        )
    return sorted(views, key=lambda t: (-t.chance_percent, t.name))


def _chapter_view(chapter: ChapterForecast, questions: int, history_papers: int) -> ChapterView:
    """Build the teacher view of one chapter given its rounded question count."""
    chance = round(chapter.p_appears * 100)
    topics = _topic_views(chapter, history_papers)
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


def history_paper_count(blueprint: Blueprint) -> int:
    """Number of past papers the blueprint was built from."""
    papers = blueprint.source.papers
    return papers if isinstance(papers, int) else len(papers)


def build_blueprint_view(blueprint: Blueprint) -> BlueprintView:
    """Return the teacher view of a blueprint, chapters sorted by predicted questions (most first)."""
    total = blueprint.paper_format.total_questions
    history_papers = history_paper_count(blueprint)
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
        history_papers=history_papers,
        history_note=(
            f"Topic counts and repeated patterns are history from {history_papers} past papers "
            f"({', '.join(str(y) for y in blueprint.source.years)}), not predictions."
        ),
        chapters=[_chapter_view(chapter, n, history_papers) for chapter, n in paired],
    )
