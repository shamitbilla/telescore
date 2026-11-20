"""Number check: every number Gemini writes must come from the Analyzer's metrics.

- numbers_in_text(): the numbers written in a piece of text (Devanagari digits are read too).
- allowed_numbers(): every numeric value in a metrics dict, recursively (booleans ignored).
- unsupported_numbers(): the numbers in a report that no metric supports.

A written number is supported when some metric v matches it at the precision it is written
with: "45" matches 45, 44.6 or 45.4 (whole-number rounding); "7.6" matches 7.63; and a
percentage may be written for a fraction ("40%" matches 0.4). Signs are ignored ("-3" and
"lost 3" both match -3), because reports say "lost 3 marks" for a score change of -3.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from telescore.core.models import ReportContent

NUMBER_PATTERN = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
EPSILON = 1e-9


def numbers_in_text(text: str) -> list[str]:
    """Numbers as written in the text, in order, e.g. "45", "7.6". Devanagari digits become ASCII."""
    return NUMBER_PATTERN.findall(text.translate(DEVANAGARI_DIGITS))


def report_texts(content: ReportContent) -> list[str]:
    """Every piece of text in a report: headline, actions, chapter names and lines."""
    return [content.headline, *content.actions, *(t for c in content.chapters for t in (c.name, c.line))]


def numbers_in_report(content: ReportContent) -> list[str]:
    """Every number written anywhere in a report."""
    return [n for text in report_texts(content) for n in numbers_in_text(text)]


def allowed_numbers(metrics: object) -> set[float]:
    """Every numeric value in a (nested) metrics structure, as absolute values."""
    found: set[float] = set()

    def walk(value: object) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            if math.isfinite(value):
                found.add(abs(float(value)))
        elif isinstance(value, Mapping):
            for item in value.values():
                walk(item)
        elif isinstance(value, Sequence) and not isinstance(value, str):
            for item in value:
                walk(item)

    walk(metrics)
    return found


def _decimals(written: str) -> int:
    """Decimal places a number is written with: "7" -> 0, "7.25" -> 2."""
    return len(written.split(".")[1]) if "." in written else 0


def is_supported(written: str, allowed: Iterable[float]) -> bool:
    """True if some allowed value, rounded to the written precision (or as a percentage), gives `written`."""
    value = float(written)
    half_step = 0.5 * 10 ** -_decimals(written) + EPSILON
    for v in allowed:
        if abs(v - value) <= half_step:
            return True
        if v <= 1 and abs(100 * v - value) <= half_step:
            return True
    return False


def unsupported_numbers(content: ReportContent, metrics: object) -> list[str]:
    """Numbers in the report that no metric supports, in order of appearance (no repeats)."""
    allowed = allowed_numbers(metrics)
    bad: list[str] = []
    for written in numbers_in_report(content):
        if not is_supported(written, allowed) and written not in bad:
            bad.append(written)
    return bad


def same_numbers(original: ReportContent, translation: ReportContent) -> bool:
    """True if a translation writes exactly the same numbers as the original (same counts, any order)."""
    def normal(numbers: list[str]) -> Counter[float]:
        return Counter(float(n) for n in numbers)

    return normal(numbers_in_report(original)) == normal(numbers_in_report(translation))
