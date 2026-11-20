"""Report Writer with Gemini mocked: number check pass, retry, template fallback, translation."""

import pytest

from telescore.core.errors import GeminiOutputError, GeminiRequestError, GeminiUnavailableError
from telescore.core.models import Blueprint, ReportContent, ReportPath
from telescore.engine.analyzer import StudentMetrics, analyze_attempt, analyze_class
from telescore.engine.number_check import unsupported_numbers
from telescore.engine.report_writer import (
    class_template,
    field_names_in,
    student_template,
    translate_report,
    write_class_report,
    write_student_report,
)
from tests.engine.test_analyzer import BANK, PAPER, submission
from tests.fakes import FakeGemini, plain_report


@pytest.fixture
def metrics(blueprint: Blueprint) -> StudentMetrics:
    """A guessing student: 2 fast wrong answers, then 3 careful right ones. Score 10."""
    sub = submission("a-1", [("w", 2), ("w", 3), ("c", 60), ("c", 70), ("c", 80)])
    return analyze_attempt(PAPER, sub, [sub], BANK, blueprint)


def _with_numbers(headline: str) -> ReportContent:
    return plain_report(headline=headline)


def test_good_first_draft_is_used(metrics: StudentMetrics) -> None:
    gemini = FakeGemini(_with_numbers(f"You scored {metrics.score} out of {metrics.max_score}."))
    written = write_student_report(gemini, metrics)
    assert written.path is ReportPath.GEMINI
    assert written.content.headline == "You scored 10 out of 20."
    assert len(gemini.calls) == 1


def test_prompt_has_metrics_but_no_nickname_or_ids(metrics: StudentMetrics) -> None:
    gemini = FakeGemini()
    write_student_report(gemini, metrics)
    prompt, system = gemini.calls[0]
    assert '"score": 10' in prompt
    assert "nick-a-1" not in prompt and "a-1" not in prompt and PAPER.paper_id not in prompt
    assert "as \"you\"" in system


def test_bad_number_triggers_one_regeneration(metrics: StudentMetrics) -> None:
    gemini = FakeGemini(_with_numbers("You scored 13 out of 20."), _with_numbers("You scored 10 out of 20."))
    written = write_student_report(gemini, metrics)
    assert written.path is ReportPath.GEMINI_RETRY
    assert "13" in gemini.calls[1][0]  # the retry is told which number was wrong
    assert written.content.headline == "You scored 10 out of 20."


def test_leaked_field_name_triggers_regeneration(metrics: StudentMetrics) -> None:
    leaked = _with_numbers("You scored 10 out of max_score.")
    gemini = FakeGemini(leaked, _with_numbers("You scored 10 out of 20."))
    written = write_student_report(gemini, metrics)
    assert written.path is ReportPath.GEMINI_RETRY
    assert "max_score" in gemini.calls[1][0].split("rejected because")[1]
    assert field_names_in(leaked) == ["max_score"]
    assert field_names_in(_with_numbers("Re-teach well-known topics, e.g. half-life.")) == []


def test_two_bad_drafts_fall_back_to_template(metrics: StudentMetrics) -> None:
    gemini = FakeGemini(_with_numbers("You scored 13."), _with_numbers("You scored 14."))
    written = write_student_report(gemini, metrics)
    assert written.path is ReportPath.TEMPLATE
    assert written.content == student_template(metrics)
    assert len(gemini.calls) == 2


def test_unusable_output_counts_as_a_failed_draft(metrics: StudentMetrics) -> None:
    gemini = FakeGemini(GeminiOutputError("bad json"), _with_numbers("You scored 10."))
    assert write_student_report(gemini, metrics).path is ReportPath.GEMINI_RETRY


@pytest.mark.parametrize("error", [GeminiUnavailableError("503"), GeminiRequestError("400")])
def test_unavailable_gemini_goes_straight_to_template(metrics: StudentMetrics, error: Exception) -> None:
    gemini = FakeGemini(error)
    assert write_student_report(gemini, metrics).path is ReportPath.TEMPLATE
    assert len(gemini.calls) == 1  # no hammering a model that is down


def test_no_gemini_client_uses_template(metrics: StudentMetrics) -> None:
    assert write_student_report(None, metrics).path is ReportPath.TEMPLATE


def test_student_template_passes_its_own_number_check(metrics: StudentMetrics) -> None:
    content = student_template(metrics)
    assert unsupported_numbers(content, metrics.for_model()) == []
    assert field_names_in(content) == []
    assert len(content.actions) == 3
    assert [c.name for c in content.chapters] == [c.chapter for c in metrics.chapters]
    assert any("fast" in a for a in content.actions)  # guessing is mentioned


def test_class_report_and_template(blueprint: Blueprint) -> None:
    subs = [
        submission("a", [("c", 90), ("c", 80), ("w", 100), ("c", 70), ("c", 85)]),
        submission("b", [("w", 3), ("c", 2), ("w", 4), ("w", 3), ("w", 2)]),
        submission("c", [("c", 90), ("c", 80), ("c", 95), ("w", 6), ("s", 3)]),
    ]
    m = analyze_class(PAPER, subs, BANK, blueprint)
    template = class_template(m)
    assert unsupported_numbers(template, m.for_model()) == []
    assert any("Student 2" in a for a in template.actions) and any("Student 3" in a for a in template.actions)
    assert "nick-" not in template.model_dump_json()

    gemini = FakeGemini(_with_numbers("Student 2 guessed and Student 3 rushed; re-teach Units and Measurements."))
    written = write_class_report(gemini, m)
    assert written.path is ReportPath.GEMINI
    assert "nick-" not in gemini.calls[0][0] and "Student 1" in gemini.calls[0][0]


def test_translation_keeps_numbers(metrics: StudentMetrics) -> None:
    english = _with_numbers("You scored 10 out of 20.")
    good = _with_numbers("तुम्हाला २० पैकी १० गुण मिळाले.")
    assert translate_report(FakeGemini(good), english) == good


def test_translation_with_changed_number_is_retried_then_dropped(metrics: StudentMetrics) -> None:
    english = _with_numbers("You scored 10 out of 20.")
    wrong = _with_numbers("तुम्हाला २० पैकी ११ गुण मिळाले.")
    good = _with_numbers("तुम्हाला 20 पैकी 10 गुण मिळाले.")
    assert translate_report(FakeGemini(wrong, good), english) == good
    assert translate_report(FakeGemini(wrong, wrong), english) is None
    assert translate_report(FakeGemini(GeminiUnavailableError("503")), english) is None
    assert translate_report(None, english) is None
