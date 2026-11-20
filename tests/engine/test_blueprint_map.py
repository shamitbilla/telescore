"""Blueprint map: the treemap layout, grouping, "Others", question counts and the page text."""

import re

import pytest

from telescore.core.models import Blueprint
from telescore.engine.blueprint_map import (
    short_name,
    GROUP_OF_UNIT,
    GROUPS,
    MAP_HEIGHT,
    MAP_WIDTH,
    OTHERS_BELOW_SHARE,
    OTHERS_ID,
    build_blueprint_map,
    questions_label,
    squarify,
)
from telescore.engine.blueprint_view import build_blueprint_view
from telescore.core.syllabus import UNIT_IDS


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Area where two (x, y, w, h) rectangles overlap."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0)


# --------------------------------------------------------------------------- squarify


def test_squarify_areas_are_proportional_and_fill_the_box() -> None:
    values = [6, 6, 4, 3, 2, 2, 1]
    rects = squarify(values, 0, 0, 100, 120)
    assert sum(w * h for _, _, w, h in rects) == pytest.approx(100 * 120)
    for value, (_, _, w, h) in zip(values, rects):
        assert w * h == pytest.approx(value / sum(values) * 100 * 120)


def test_squarify_stays_inside_and_never_overlaps() -> None:
    rects = squarify([9, 7, 7, 5, 5, 4, 3, 3, 2, 1], 10, 20, 80, 90)
    for x, y, w, h in rects:
        assert x >= 10 - 1e-9 and y >= 20 - 1e-9 and x + w <= 90 + 1e-9 and y + h <= 110 + 1e-9
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            assert _overlap(a, b) < 1e-6


def test_squarify_keeps_input_order_and_blocks_are_not_slivers() -> None:
    values = [1, 8, 3, 5]
    rects = squarify(values, 0, 0, 100, 100)
    assert rects[1][2] * rects[1][3] == max(w * h for _, _, w, h in rects)  # the 8 is still second
    assert all(max(w, h) / min(w, h) < 4 for _, _, w, h in rects)


def test_squarify_edge_cases() -> None:
    assert squarify([], 0, 0, 1, 1) == []
    assert squarify([5], 0, 0, 10, 20) == [(0, 0, 10, 20)]
    with pytest.raises(ValueError):
        squarify([1, 0], 0, 0, 1, 1)


# --------------------------------------------------------------------------- the map


@pytest.fixture
def page(blueprint: Blueprint):  # type: ignore[no-untyped-def]
    return build_blueprint_map(blueprint, build_blueprint_view(blueprint))


def test_every_unit_has_a_group() -> None:
    assert set(GROUP_OF_UNIT) == set(UNIT_IDS) and set(GROUP_OF_UNIT.values()) <= set(GROUPS)


def test_tile_area_equals_blueprint_weight(page, blueprint: Blueprint) -> None:  # type: ignore[no-untyped-def]
    weights = {c.unit_id: c.weight for c in blueprint.chapters}
    by_id = {t.id: t for t in page.tiles}
    area = lambda t: t.rect.w * t.rect.h / 10000  # noqa: E731  (share of the treemap area)
    total = sum(weights.values())
    for unit_id, weight in weights.items():
        if weight >= OTHERS_BELOW_SHARE:
            assert area(by_id[unit_id]) == pytest.approx(weight / total, rel=1e-6)
    small = sum(w for w in weights.values() if w < OTHERS_BELOW_SHARE)
    assert area(by_id[OTHERS_ID]) == pytest.approx(small / total, rel=1e-6)
    assert sum(area(t) for t in page.tiles) == pytest.approx(1.0)


def test_small_chapters_merge_into_others(page, blueprint: Blueprint) -> None:  # type: ignore[no-untyped-def]
    small = [c for c in blueprint.chapters if c.weight < OTHERS_BELOW_SHARE]
    ids = {t.id for t in page.tiles}
    assert (OTHERS_ID in ids) == bool(small)
    assert not ids & {c.unit_id for c in small}
    assert len(page.tiles) == len(blueprint.chapters) - len(small) + (1 if small else 0)
    others = next(t for t in page.tiles if t.id == OTHERS_ID)
    assert others.name == "Others" and others.group == OTHERS_ID
    assert all(c.name in others.sentences[0] for c in small)


def test_tiles_do_not_overlap_and_stay_in_the_paper(page) -> None:  # type: ignore[no-untyped-def]
    rects = [(t.rect.x, t.rect.y, t.rect.w, t.rect.h) for t in page.tiles]
    assert all(x >= -1e-9 and y >= -1e-9 and x + w <= 100 + 1e-9 and y + h <= 100 + 1e-9 for x, y, w, h in rects)
    assert all(_overlap(a, b) < 1e-6 for i, a in enumerate(rects) for b in rects[i + 1 :])
    assert page.area_height_ratio == MAP_HEIGHT / MAP_WIDTH


def test_each_group_is_one_connected_region(page) -> None:  # type: ignore[no-untyped-def]
    """Chapters of one group sit together: the group's tiles fill a rectangle."""
    for group in {t.group for t in page.tiles}:
        tiles = [t for t in page.tiles if t.group == group]
        x0, y0 = min(t.rect.x for t in tiles), min(t.rect.y for t in tiles)
        x1, y1 = max(t.rect.x + t.rect.w for t in tiles), max(t.rect.y + t.rect.h for t in tiles)
        assert sum(t.rect.w * t.rect.h for t in tiles) == pytest.approx((x1 - x0) * (y1 - y0), rel=1e-6), group


def test_question_counts_sum_to_the_paper_total(page, blueprint: Blueprint) -> None:  # type: ignore[no-untyped-def]
    assert sum(t.questions for t in page.tiles) == blueprint.paper_format.total_questions == 25
    assert all(t.label == questions_label(t.questions) for t in page.tiles)


def test_blocks_appear_biggest_first(page, blueprint: Blueprint) -> None:  # type: ignore[no-untyped-def]
    assert [t.order for t in page.tiles] == list(range(len(page.tiles)))
    areas = [round(t.rect.w * t.rect.h, 6) for t in page.tiles]
    assert areas == sorted(areas, reverse=True)


def test_sentences_are_plain_two_or_three_lines_without_counts_or_ranges(page) -> None:  # type: ignore[no-untyped-def]
    for t in page.tiles:
        assert 2 <= len(t.sentences) <= 3, t.id
        text = " ".join(t.sentences)
        assert "range" not in text.lower() and "credible" not in text.lower() and "(" not in text.replace("(YDSE)", "")
    optics = next(t for t in page.tiles if t.id == "U16")
    assert optics.sentences[0].startswith("We expect about") and "chance" in optics.sentences[0]
    assert "In 2024" in optics.sentences[1] and "2025" in optics.sentences[1]
    assert optics.sentences[2].startswith("The most likely topic is ")


def test_page_text(page, blueprint: Blueprint) -> None:  # type: ignore[no-untyped-def]
    assert page.heading == "JEE Main 2026 January (fixture) · Physics · 25 questions, as we expect them"
    assert len(page.how_we_made_this) == 3 and page.footnote == "More past papers will make this sharper."
    assert "half a question" in page.how_we_made_this[2] and "naive guess" in page.how_we_made_this[2]


def test_validation_line_is_honest_when_the_model_is_not_better(blueprint: Blueprint) -> None:
    worse = blueprint.model_copy(update={"validation": blueprint.validation.model_copy(update={"avg_error_questions_per_chapter": 0.9, "baseline_error": 0.6})})
    line = build_blueprint_map(worse, build_blueprint_view(worse)).how_we_made_this[2]
    assert "naive guess" not in line and "0.9" in line


def test_questions_label() -> None:
    assert [questions_label(n) for n in (0, 1, 3)] == ["may not appear", "about 1 question", "about 3 questions"]


def _shown_count(label: str) -> int:
    """The number a reader sees in a block's label: "about 3 questions" -> 3, "may not appear" -> 0."""
    if label == "may not appear":
        return 0
    match = re.fullmatch(r"about (\d+) questions?", label)
    assert match, label
    return int(match.group(1))


def test_visible_counts_add_up_to_25_including_others(page) -> None:  # type: ignore[no-untyped-def]
    assert all(t.label for t in page.tiles)  # every block has a count to show
    assert sum(_shown_count(t.label) for t in page.tiles) == 25
    assert any(t.id == OTHERS_ID for t in page.tiles)


def test_a_block_that_rounds_to_zero_says_it_may_not_appear(blueprint: Blueprint) -> None:
    """Squeeze one big chapter's expected questions to ~0: its block must say so, and the page still sums to 25."""
    chapters = list(blueprint.chapters)
    biggest = max(chapters, key=lambda c: c.weight)
    squeezed = [c.model_copy(update={"expected_questions": 0.05}) if c is biggest else c for c in chapters]
    changed = blueprint.model_copy(update={"chapters": squeezed})
    page = build_blueprint_map(changed, build_blueprint_view(changed))
    tile = next(t for t in page.tiles if t.id == biggest.unit_id)
    assert tile.label == "may not appear" and tile.questions == 0
    assert sum(_shown_count(t.label) for t in page.tiles) == 25


def test_short_names_only_shorten_the_longest_word(page) -> None:  # type: ignore[no-untyped-def]
    assert short_name("Electromagnetic Waves") == "EM Waves" and short_name("Optics") == "Optics"
    assert all(t.short_name for t in page.tiles)
