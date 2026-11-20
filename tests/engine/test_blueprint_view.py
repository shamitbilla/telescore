"""Tests for the teacher blueprint view."""

import json
import math
import random
from typing import Any

import pytest

from telescore.core.models import Blueprint, TopicStat
from telescore.core.syllabus import UNIT_IDS
from telescore.engine.blueprint_view import build_blueprint_view


def _all_keys(obj: Any) -> set[str]:
    """Every dict key anywhere in a JSON-like structure."""
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _all_keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _all_keys(v)}
    return set()


def _with_expected(blueprint: Blueprint, expected: list[float]) -> Blueprint:
    """Copy of the blueprint with new expected_questions per chapter (weights kept consistent)."""
    total = sum(expected)
    chapters = [
        c.model_copy(update={"expected_questions": e, "weight": e / total})
        for c, e in zip(blueprint.chapters, expected)
    ]
    return blueprint.model_copy(update={"chapters": chapters})


def test_questions_sum_to_25(blueprint: Blueprint) -> None:
    view = build_blueprint_view(blueprint)
    assert view.total_questions == 25
    assert sum(c.questions for c in view.chapters) == 25


@pytest.mark.parametrize("trial", range(100))
def test_questions_sum_to_25_for_any_expected_values(blueprint: Blueprint, trial: int) -> None:
    rng = random.Random(trial)
    expected = [rng.uniform(0, 3) for _ in blueprint.chapters]
    view = build_blueprint_view(_with_expected(blueprint, expected))
    assert sum(c.questions for c in view.chapters) == 25


def test_sums_to_25_even_when_expected_values_do_not(blueprint: Blueprint) -> None:
    expected = [c.expected_questions * 0.97 for c in blueprint.chapters]  # sums to 24.25
    view = build_blueprint_view(_with_expected(blueprint, expected))
    assert sum(c.questions for c in view.chapters) == 25


def test_counts_are_whole_numbers_near_expected(blueprint: Blueprint) -> None:
    by_unit = {c.unit_id: c for c in blueprint.chapters}
    for chapter in build_blueprint_view(blueprint).chapters:
        assert abs(chapter.questions - by_unit[chapter.unit_id].expected_questions) < 1


def test_zero_chapters_say_probably_none_with_chance(blueprint: Blueprint) -> None:
    view = build_blueprint_view(blueprint)
    zero = [c for c in view.chapters if c.questions == 0]
    assert {c.unit_id for c in zero} == {"U15", "U20"}
    for chapter in zero:
        p_appears = blueprint.chapter(chapter.unit_id).p_appears
        assert chapter.probably_none
        assert chapter.chance_percent == round(p_appears * 100)
        assert chapter.label == f"probably none ({chapter.chance_percent}% chance)"
    assert all(not c.probably_none for c in view.chapters if c.questions > 0)


def test_labels_for_nonzero_chapters(blueprint: Blueprint) -> None:
    labels = {c.questions: c.label for c in build_blueprint_view(blueprint).chapters}
    assert labels[1] == "1 question"
    assert labels[2] == "2 questions"


def test_range_and_validation_never_included(blueprint: Blueprint) -> None:
    dumped = json.loads(build_blueprint_view(blueprint).model_dump_json())
    keys = _all_keys(dumped)
    assert "range" not in keys
    assert "validation" not in keys
    assert "avg_error_questions_per_chapter" not in keys


def test_style_is_whole_percentages_summing_to_100(blueprint: Blueprint) -> None:
    for chapter in build_blueprint_view(blueprint).chapters:
        s = chapter.style
        assert s.numerical_percent + s.calculation_percent + s.theory_percent == 100


def test_trend_has_both_shares_as_percent(blueprint: Blueprint) -> None:
    by_unit = {c.unit_id: c for c in blueprint.chapters}
    for chapter in build_blueprint_view(blueprint).chapters:
        source = by_unit[chapter.unit_id].trend
        assert chapter.trend.direction == source.direction
        assert chapter.trend.share_2024_percent == round(source.share_2024 * 100, 1)
        assert chapter.trend.share_2025_percent == round(source.share_2025 * 100, 1)


def test_topic_chance_from_expected_questions(blueprint: Blueprint) -> None:
    for chapter in blueprint.chapters:
        view = next(c for c in build_blueprint_view(blueprint).chapters if c.unit_id == chapter.unit_id)
        total = sum(t.count for t in chapter.topics)
        for topic in chapter.topics:
            expected = chapter.expected_questions * topic.count / total
            shown = next(t for t in view.topics if t.name == topic.name)
            assert shown.chance_percent == round((1 - math.exp(-expected)) * 100)
            assert shown.past_questions == topic.count
            assert shown.label == f"{shown.chance_percent}% chance of at least one question"


def test_topic_chance_worked_example(blueprint: Blueprint) -> None:
    # expected 2.0 split 3:1 -> 1.5 and 0.5 -> 1-e^-1.5 = 77.7%, 1-e^-0.5 = 39.3%
    chapter = blueprint.chapters[0]
    topics = [
        TopicStat(name="Small", count=1, patterns=[]),
        TopicStat(name="Big", count=3, patterns=[]),
    ]
    bp = blueprint.model_copy(
        update={"chapters": [chapter.model_copy(update={"expected_questions": 2.0, "topics": topics})] + blueprint.chapters[1:]}
    )
    view = next(c for c in build_blueprint_view(bp).chapters if c.unit_id == chapter.unit_id)
    assert [(t.name, t.chance_percent) for t in view.topics] == [("Big", 78), ("Small", 39)]


def test_topics_sorted_by_chance(blueprint: Blueprint) -> None:
    for chapter in build_blueprint_view(blueprint).chapters:
        chances = [t.chance_percent for t in chapter.topics]
        assert chances == sorted(chances, reverse=True)


def test_topic_with_no_history_has_zero_chance(blueprint: Blueprint) -> None:
    chapter = blueprint.chapters[0]
    empty = [TopicStat(name="New", count=0, patterns=[])]
    bp = blueprint.model_copy(update={"chapters": [chapter.model_copy(update={"topics": empty})] + blueprint.chapters[1:]})
    view = next(c for c in build_blueprint_view(bp).chapters if c.unit_id == chapter.unit_id)
    assert view.topics[0].chance_percent == 0


def test_repeated_patterns_shown_as_history(blueprint: Blueprint) -> None:
    view = build_blueprint_view(blueprint)
    papers = blueprint.source.papers
    assert view.history_papers == papers
    assert "history" in view.history_note and "not predictions" in view.history_note
    shown = [p for c in view.chapters for t in c.topics for p in t.repeated_patterns]
    source = [p for c in blueprint.chapters for t in c.topics for p in t.patterns if p.repeated]
    assert shown and len(shown) == len(source)
    for pattern in shown:
        assert pattern.label == f"History: asked in {pattern.papers_asked} of {papers} past papers"
        assert pattern.papers_asked <= papers


def test_chapters_sorted_most_questions_first(blueprint: Blueprint) -> None:
    counts = [c.questions for c in build_blueprint_view(blueprint).chapters]
    assert counts == sorted(counts, reverse=True)
    assert {c.unit_id for c in build_blueprint_view(blueprint).chapters} == set(UNIT_IDS)
