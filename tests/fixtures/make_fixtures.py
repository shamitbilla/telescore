"""Generate synthetic test fixtures in the exact formats of the real data files.

    python tests/fixtures/make_fixtures.py

Writes tests/fixtures/question_bank_clean.json (150 questions, 6 papers) and
tests/fixtures/blueprint.json (20 chapters). Every question text starts with
"[fixture]" so it can never be mistaken for a real exam question. Seeded, so the
output is identical on every run.
"""

import json
import math
import random
import struct
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from telescore.core.syllabus import UNITS
from telescore.engine.rounding import largest_remainder

OUT = Path(__file__).parent
SEED = 2026
QUESTIONS_PER_PAPER = 25
NUM_FROM = 21  # questions 21-25 are numerical, as in JEE Main section B

PAPERS = [
    ("2024_27_Jan_Shift_1", "JM2024-27J1"),
    ("2024_27_Jan_Shift_2", "JM2024-27J2"),
    ("2024_29_Jan_Shift_1", "JM2024-29J1"),
    ("2025_22_Jan_Shift_1", "JM2025-22J1"),
    ("2025_22_Jan_Shift_2", "JM2025-22J2"),
    ("2025_23_Jan_Shift_1", "JM2025-23J1"),
]

# Expected questions per unit in the next paper; sums to 25. U15 and U20 round to 0.
EXPECTED = {
    "U1": 0.9, "U2": 1.2, "U3": 0.9, "U4": 1.2, "U5": 1.9, "U6": 1.3, "U7": 1.2,
    "U8": 1.3, "U9": 0.6, "U10": 1.6, "U11": 2.6, "U12": 1.8, "U13": 1.9, "U14": 1.4,
    "U15": 0.4, "U16": 1.9, "U17": 0.6, "U18": 1.2, "U19": 0.7, "U20": 0.4,
}
DIAGRAM_IDS = {"JM2024-27J1-Q03", "JM2025-22J1-Q22"}  # these fixture questions get a tiny PNG
PATTERNS = ["Direct formula", "Graph reading", "Limiting case", "Two-step reasoning"]
SUBTOPICS = ["Core ideas", "Applications"]


def build_bank(rng: random.Random) -> list[dict]:
    """150 questions: unit counts proportional to EXPECTED, patterns cycled within each unit."""
    units = list(EXPECTED)
    counts = largest_remainder([EXPECTED[u] for u in units], QUESTIONS_PER_PAPER * len(PAPERS))
    slots = [u for u, c in zip(units, counts) for _ in range(c)]
    rng.shuffle(slots)
    pattern_cycle: Counter[str] = Counter()
    bank = []
    for p_index, (paper, code) in enumerate(PAPERS):
        for number in range(1, QUESTIONS_PER_PAPER + 1):
            unit = slots[p_index * QUESTIONS_PER_PAPER + number - 1]
            k = pattern_cycle[unit]
            pattern_cycle[unit] += 1
            is_num = number >= NUM_FROM
            qid = f"{code}-Q{number:02d}"
            value = rng.randint(2, 90)
            bank.append(
                {
                    "id": qid,
                    "paper": paper,
                    "number": number,
                    "type": "NUM" if is_num else "MCQ",
                    "text": f"[fixture] {UNITS[unit]}: a quantity satisfies $x = {value}\\,\\mathrm{{units}}$. Find $2x$.",
                    "options": [] if is_num else [f"${value * m}$" for m in (1, 2, 3, 4)],
                    "answer": str(2 * value) if is_num else "2",
                    "unit_id": unit,
                    "chapter": UNITS[unit],
                    "subtopic": SUBTOPICS[k % len(SUBTOPICS)],
                    "pattern": PATTERNS[k % len(PATTERNS)],
                    "has_diagram": qid in DIAGRAM_IDS,
                    "diagram": f"diagrams/{qid}.png" if qid in DIAGRAM_IDS else None,
                }
            )
    return bank


def build_blueprint(bank: list[dict]) -> dict:
    """A blueprint whose topics and trends are computed from the fixture bank."""
    by_unit: dict[str, list[dict]] = defaultdict(list)
    for q in bank:
        by_unit[q["unit_id"]].append(q)
    per_year = Counter(q["paper"][:4] for q in bank)

    chapters = []
    for unit, expected in EXPECTED.items():
        qs = by_unit[unit]
        share = {y: sum(q["paper"].startswith(y) for q in qs) / per_year[y] for y in ("2024", "2025")}
        diff = share["2025"] - share["2024"]
        direction = "growing" if diff > 0.01 else "shrinking" if diff < -0.01 else "steady"
        topics = []
        for subtopic in SUBTOPICS:
            in_topic = [q for q in qs if q["subtopic"] == subtopic]
            pattern_counts = Counter(q["pattern"] for q in in_topic)
            topics.append(
                {
                    "name": subtopic,
                    "count": len(in_topic),
                    "patterns": [
                        {"pattern_id": f"{unit}-P{PATTERNS.index(name) + 1}", "name": name, "count": c, "repeated": c > 1}
                        for name, c in sorted(pattern_counts.items())
                    ],
                }
            )
        num_share = round(sum(q["type"] == "NUM" for q in qs) / max(len(qs), 1), 2)
        theory = round((1 - num_share) * 0.4, 2)
        chapters.append(
            {
                "unit_id": unit,
                "name": UNITS[unit],
                "weight": round(expected / QUESTIONS_PER_PAPER, 4),
                "range": [max(0.0, round(expected - 1, 1)), round(expected + 1.2, 1)],
                "expected_questions": expected,
                "p_appears": round(1 - math.exp(-expected), 2),
                "style": {"numerical": num_share, "calculation": round(1 - num_share - theory, 2), "theory": theory},
                "trend": {"direction": direction, "share_2024": round(share["2024"], 3), "share_2025": round(share["2025"], 3)},
                "topics": topics,
            }
        )
    return {
        "blueprint_id": "bp-fixture-v1",
        "exam": "JEE Main",
        "subject": "Physics",
        "target": "JEE Main 2026 January (fixture)",
        "model_version": "fixture-0",
        "created_at": "2026-11-20T00:00:00Z",
        "source": {"papers": len(PAPERS), "years": [2024, 2025], "questions": len(bank)},
        "paper_format": {
            "total_questions": 25,
            "sections": [
                {"name": "A", "type": "MCQ", "count": 20, "marks": {"correct": 4, "wrong": -1}},
                {"name": "B", "type": "NUM", "count": 5, "marks": {"correct": 4, "wrong": -1}},
            ],
        },
        "chapters": chapters,
        "validation": {
            "method": "fixture: train on 2024, test on 2025",
            "trained_on": ["2024"],
            "tested_on": ["2025"],
            "avg_error_questions_per_chapter": 0.5,
            "baseline_error": 0.9,
            "top5_chapters_hit": 4,
        },
    }


def tiny_png() -> bytes:
    """A valid 1x1 white PNG, built by hand so no image library is needed."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\xff\xff\xff")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def main() -> None:
    """Write both fixture files and the fixture diagrams."""
    rng = random.Random(SEED)
    bank = build_bank(rng)
    (OUT / "question_bank_clean.json").write_text(json.dumps(bank, indent=2) + "\n", encoding="utf-8")
    (OUT / "blueprint.json").write_text(json.dumps(build_blueprint(bank), indent=2) + "\n", encoding="utf-8")
    (OUT / "diagrams").mkdir(exist_ok=True)
    for qid in sorted(DIAGRAM_IDS):
        (OUT / "diagrams" / f"{qid}.png").write_bytes(tiny_png())
    print(f"wrote {len(bank)} questions and a {len(EXPECTED)}-chapter blueprint to {OUT}")


if __name__ == "__main__":
    main()
