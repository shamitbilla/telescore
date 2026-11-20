"""Blueprint map: the data behind the /blueprint page, an "exam paper" treemap.

Each chapter is a block whose area equals its blueprint weight. Chapters are grouped (mechanics,
electricity and magnetism, optics, modern physics, heat and thermodynamics) and coloured by group.
Chapters under 3% of the paper merge into one "Others" block.

Layout is computed here, not in the browser, so it is unit-tested:
- squarify(): the squarified treemap algorithm (Bruls, Huizing, van Wijk).
- Two levels: groups are laid out in the paper, then each group's chapters inside its rectangle.
- Rectangles are percentages of the treemap area, which has the proportions of an A4 page body.

Question counts are rounded per block with the same largest-remainder rule as the teacher view, so
the blocks on the page add up to the paper's total (25) and match the areas. A tap on a block shows 2 or 3 plain sentences; no raw
counts and no ranges. "How we made this" is built from the blueprint's own backtest numbers.

Pure functions, no I/O.
"""

from collections.abc import Sequence

from pydantic import BaseModel

from telescore.core.models import Blueprint, ChapterForecast
from telescore.engine.blueprint_view import BlueprintView, ChapterView
from telescore.engine.rounding import largest_remainder

OTHERS_BELOW_SHARE = 0.03  # chapters under this share of the paper merge into "Others"
OTHERS_ID = "others"
MAP_WIDTH = 100.0
MAP_HEIGHT = 132.0  # the paper body is taller than wide (A4 is 1 : 1.41, minus the header and margins)

GROUPS: dict[str, str] = {
    "mechanics": "Mechanics",
    "electromagnetism": "Electricity and magnetism",
    "optics": "Optics",
    "modern": "Modern physics",
    "heat": "Heat and thermodynamics",
}
GROUP_OF_UNIT: dict[str, str] = {
    "U1": "mechanics", "U2": "mechanics", "U3": "mechanics", "U4": "mechanics", "U5": "mechanics",
    "U6": "mechanics", "U7": "mechanics", "U10": "mechanics", "U20": "mechanics",
    "U8": "heat", "U9": "heat",
    "U11": "electromagnetism", "U12": "electromagnetism", "U13": "electromagnetism",
    "U14": "electromagnetism", "U15": "electromagnetism",
    "U16": "optics",
    "U17": "modern", "U18": "modern", "U19": "modern",
}  # fmt: skip


class Rect(BaseModel):
    """A rectangle in the treemap area, as percentages of its width and height."""

    x: float
    y: float
    w: float
    h: float


def _worst_ratio(row: Sequence[float], side: float) -> float:
    """Worst aspect ratio of a row of areas laid along a side of length `side` (lower is better)."""
    total = sum(row)
    return max(max(side * side * a / (total * total), total * total / (side * side * a)) for a in row)


def squarify(values: Sequence[float], x: float, y: float, w: float, h: float) -> list[tuple[float, float, float, float]]:
    """Squarified treemap: one (x, y, w, h) per value, in the same order, filling the box exactly.

    Each rectangle's area is proportional to its value. Values must be positive; the order is
    kept for the output, but the layout works from the largest down, so sorted input looks best.
    """
    if not values:
        return []
    if any(v <= 0 for v in values):
        raise ValueError("treemap values must be positive")
    scale = w * h / sum(values)
    areas = [v * scale for v in values]
    order = sorted(range(len(values)), key=lambda i: -areas[i])
    placed: dict[int, tuple[float, float, float, float]] = {}
    i = 0
    while i < len(order):
        side = min(w, h)
        row = [order[i]]
        i += 1
        while i < len(order) and _worst_ratio([areas[j] for j in [*row, order[i]]], side) <= _worst_ratio([areas[j] for j in row], side):
            row.append(order[i])
            i += 1
        row_area = sum(areas[j] for j in row)
        if w >= h:  # a vertical strip on the left
            strip = row_area / h
            cursor = y
            for j in row:
                height = areas[j] / strip
                placed[j] = (x, cursor, strip, height)
                cursor += height
            x, w = x + strip, w - strip
        else:  # a horizontal strip on top
            strip = row_area / w
            cursor = x
            for j in row:
                width = areas[j] / strip
                placed[j] = (cursor, y, width, strip)
                cursor += width
            y, h = y + strip, h - strip
    return [placed[k] for k in range(len(values))]


class MapTile(BaseModel):
    """One block of the paper: a chapter, or the merged "Others"."""

    id: str  # unit id, or "others"
    name: str
    short_name: str  # what the block shows: long words shortened (EM) so words never need breaking
    group: str  # a key of GROUPS, or "others"
    rect: Rect
    questions: int
    label: str  # "about 3 questions"
    order: int  # 0 = biggest; blocks appear in this order
    sentences: list[str]  # shown when the block is tapped


class BlueprintMap(BaseModel):
    """Everything the /blueprint page draws."""

    heading: str  # "JEE Main 2027 · Physics · 25 questions, as we expect them"
    area_height_ratio: float  # treemap height / width
    groups: dict[str, str]
    tiles: list[MapTile]
    how_we_made_this: list[str]
    footnote: str


SHORT_WORDS = {"Electromagnetic": "EM"}  # words too long for a narrow block


def short_name(name: str) -> str:
    """The block's display name: "Electromagnetic Waves" -> "EM Waves". The full name stays in the card."""
    return " ".join(SHORT_WORDS.get(word, word) for word in name.split())


def questions_label(n: int) -> str:
    """"about 3 questions"; a block that rounds to none: "may not appear"."""
    if n <= 0:
        return "may not appear"
    return f"about {n} question" + ("" if n == 1 else "s")


def _trend_sentence(chapter: ChapterView) -> str:
    """Last year against this year (the blueprint's two training years), in plain words."""
    t = chapter.trend
    words = {"growing": "so it is growing", "shrinking": "so it is shrinking", "steady": "so it is holding steady"}
    return f"In 2024 it was {t.share_2024_percent:g}% of the paper and in 2025 {t.share_2025_percent:g}%, {words[t.direction]}."


def _chapter_sentences(chapter: ChapterView, n: int) -> list[str]:
    """2 or 3 plain sentences: expected questions and chance, trend, most likely topic."""
    if n <= 0:
        first = f"We expect fewer than one question from {chapter.name}, though there is a {chapter.chance_percent}% chance one appears."
    else:
        first = (
            f"We expect {questions_label(n)} from {chapter.name}, "
            f"and a {chapter.chance_percent}% chance that at least one appears."
        )
    sentences = [first, _trend_sentence(chapter)]
    if chapter.topics:
        sentences.append(f"The most likely topic is {chapter.topics[0].name}.")
    return sentences


def _others_sentences(members: list[ChapterView], total: int) -> list[str]:
    """Sentences for the merged "Others" block."""
    names = ", ".join(m.name for m in members[:-1]) + (" and " if len(members) > 1 else "") + members[-1].name
    return [
        f"{names} are each under {OTHERS_BELOW_SHARE:.0%} of the paper, so they share one block.",
        f"Together we expect {questions_label(total)} from them.",
    ]


def _validation_line(blueprint: Blueprint) -> str:
    """The backtest result in one plain line, from the blueprint's own numbers (never overstated)."""
    v = blueprint.validation
    error = v.avg_error_questions_per_chapter
    size = "about half a question" if 0.45 <= error < 0.55 else f"about {error:.1f} questions"
    line = f"Tested on the 2025 papers: average error {size} per chapter"
    return line + (", better than a naive guess." if error < v.baseline_error else ".")


def build_blueprint_map(blueprint: Blueprint, view: BlueprintView) -> BlueprintMap:
    """Lay out the blueprint as an exam-paper treemap, with the text for every block."""
    forecasts: dict[str, ChapterForecast] = {c.unit_id: c for c in blueprint.chapters}
    views = {c.unit_id: c for c in view.chapters}
    big = [u for u, f in forecasts.items() if f.weight >= OTHERS_BELOW_SHARE]
    small = [u for u in forecasts if u not in big]

    # (id, group, weight, members) for each block, then each group's total for the first layout.
    blocks: list[tuple[str, str, float, list[str]]] = [(u, GROUP_OF_UNIT[u], forecasts[u].weight, [u]) for u in big]
    if small:
        blocks.append((OTHERS_ID, OTHERS_ID, sum(forecasts[u].weight for u in small), small))
    group_keys = sorted({b[1] for b in blocks}, key=lambda g: -sum(b[2] for b in blocks if b[1] == g))
    group_totals = [sum(b[2] for b in blocks if b[1] == g) for g in group_keys]
    group_rects = squarify(group_totals, 0, 0, MAP_WIDTH, MAP_HEIGHT)

    placed: dict[str, Rect] = {}
    for key, (gx, gy, gw, gh) in zip(group_keys, group_rects):
        members = sorted((b for b in blocks if b[1] == key), key=lambda b: -b[2])
        for block, (x, y, w, h) in zip(members, squarify([b[2] for b in members], gx, gy, gw, gh)):
            placed[block[0]] = Rect(x=100 * x / MAP_WIDTH, y=100 * y / MAP_HEIGHT, w=100 * w / MAP_WIDTH, h=100 * h / MAP_HEIGHT)

    ranked = sorted(blocks, key=lambda b: -b[2])
    counts = largest_remainder([sum(forecasts[u].expected_questions for u in b[3]) for b in ranked], view.total_questions)
    tiles: list[MapTile] = []
    for (block_id, group, _weight, members), n in zip(ranked, counts):
        if block_id == OTHERS_ID:
            member_views = sorted((views[u] for u in members), key=lambda c: -forecasts[c.unit_id].weight)
            name, sentences = "Others", _others_sentences(member_views, n)
        else:
            name, sentences = views[block_id].name, _chapter_sentences(views[block_id], n)
        tiles.append(
            MapTile(
                id=block_id, name=name, short_name=short_name(name), group=group, rect=placed[block_id], questions=n,
                label=questions_label(n), order=len(tiles), sentences=sentences,
            )
        )  # fmt: skip
    return BlueprintMap(
        heading=f"{view.target} · {view.subject.title()} · {view.total_questions} questions, as we expect them",
        area_height_ratio=MAP_HEIGHT / MAP_WIDTH,
        groups=GROUPS,
        tiles=tiles,
        how_we_made_this=[
            "Past papers are read and tagged, question by question.",
            "The chapter mix is modelled and updated every season.",
            _validation_line(blueprint),
        ],
        footnote="More past papers will make this sharper.",
    )
