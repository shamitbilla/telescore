"""Number check: what counts as a number from the metrics."""

import pytest

from telescore.core.models import ChapterLine, ReportContent
from telescore.engine.number_check import (
    allowed_numbers,
    is_supported,
    numbers_in_text,
    same_numbers,
    unsupported_numbers,
)

METRICS = {"score": 11, "low": -3, "time_s": 7.63, "accuracy": 44.6, "weight": 0.4, "flag": True, "nested": [{"n": 25}]}


def _report(headline: str, *lines: str) -> ReportContent:
    return ReportContent(
        headline=headline,
        actions=["one", "two", "three"],
        chapters=[ChapterLine(name="Optics", line=line) for line in lines],
    )


def test_numbers_in_text() -> None:
    assert numbers_in_text("You scored 11 out of 20, 7.6 s each, 45%.") == ["11", "20", "7.6", "45"]
    assert numbers_in_text("Q3 and U12 are labels, not numbers; 10th is.") == ["10"]
    assert numbers_in_text("तुम्हाला ११ गुण") == ["11"]  # Devanagari digits


def test_allowed_numbers_walks_nested_and_ignores_bools() -> None:
    assert allowed_numbers(METRICS) == {11.0, 3.0, 7.63, 44.6, 0.4, 25.0}


@pytest.mark.parametrize(
    ("written", "ok"),
    [
        ("11", True),
        ("3", True),  # sign ignored: "lost 3" for -3
        ("8", True),  # 7.63 rounded to a whole number
        ("7.6", True),  # rounded to the written precision
        ("7.63", True),
        ("7.7", False),
        ("45", True),  # 44.6 -> 45
        ("40", True),  # 0.4 written as a percentage
        ("12", False),
        ("26", False),
    ],
)
def test_is_supported(written: str, ok: bool) -> None:
    assert is_supported(written, allowed_numbers(METRICS)) is ok


def test_unsupported_numbers_lists_each_bad_number_once() -> None:
    report = _report("You scored 11, about 12 marks short.", "12 marks lost here.", "25 questions, 99 tries.")
    assert unsupported_numbers(report, METRICS) == ["12", "99"]


def test_clean_report_passes() -> None:
    assert unsupported_numbers(_report("You scored 11 out of 25.", "45% right."), METRICS) == []


def test_same_numbers_ignores_order_but_not_counts() -> None:
    en = _report("You scored 11 out of 25.", "7.6 s each.")
    assert same_numbers(en, _report("२५ पैकी ११ गुण.", "प्रत्येकी 7.6 s."))
    assert not same_numbers(en, _report("२५ पैकी १२ गुण.", "प्रत्येकी 7.6 s."))
    assert not same_numbers(en, _report("25 पैकी 11 गुण.", "प्रत्येकी."))
