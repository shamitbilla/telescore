"""Insights: the plain sentences that sit next to the Block 2 numbers, in English and Marathi.

Numbers come from the Analyzer (engine.analyzer); this module only picks which sentence to
show and fills its {placeholders} with those numbers, using the same templates and filling
code as the reports (engine.report_translations, engine.report_text). No model call: Gemini
rewords only the report headline and actions.

Insights are computed live on every request, because rank and class averages change as more
students submit.
"""

from pydantic import BaseModel

from telescore.core.models import Language, QuestionType
from telescore.engine.analyzer import (
    ChapterCompare,
    ClassMetrics,
    Comparison,
    QuestionStat,
    ScoreBin,
    StudentMetrics,
    StyleLoss,
    compare_student,
)
from telescore.engine.report_text import PLACEHOLDER, format_value
from telescore.engine.report_translations import label, template

MIN_STYLES = 2  # a "most marks lost on X" sentence needs at least two styles to compare


def _say(key: str, lang: Language, **values: str | int | float) -> str:
    """The template for `key` in `lang` with each {placeholder} filled by code."""
    return PLACEHOLDER.sub(lambda m: format_value(values[m.group(1)]), template(key, lang))


def ordinal(n: int, lang: Language = Language.EN) -> str:
    """1 -> "1st", 2 -> "2nd", 11 -> "11th" in English; the plain number in Marathi."""
    if lang is not Language.EN:
        return str(n)
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def option_label(question_type: QuestionType, answer: str) -> str:
    """An MCQ option number "2" -> "B"; a numerical answer stays as it is."""
    if question_type is QuestionType.MCQ and answer.isdigit():
        return "ABCD"[int(answer) - 1]
    return answer


def style_sentence(losses: list[StyleLoss], key: str, lang: Language, **extra: int) -> str | None:
    """One sentence about the style that lost the most marks; None if there is nothing to compare.

    `extra` holds the total the sentence compares to (marks_lost).
    """
    if len(losses) < MIN_STYLES:
        return None
    top = max(losses, key=lambda item: item.marks_lost)  # ties: the first in style order
    if top.marks_lost <= 0:
        return None
    return _say(key, lang, style_label=label(f"style.{top.style.value}", lang), style_marks_lost=top.marks_lost, **extra)


def _question_text(stat: QuestionStat, lang: Language, shared_only: bool) -> str | None:
    """The shared-mistake sentence, or (when shared_only is False) the common-wrong sentence."""
    if stat.common_wrong is None or not stat.shared_mistake:
        return None
    wrong_option = option_label(stat.type, stat.common_wrong)
    return _say("insight.question.shared" if shared_only else "insight.question.common", lang, wrong_option=wrong_option)


# --------------------------------------------------------------------------- student


class QuestionInsight(BaseModel):
    """What the class did on one question, as sentences."""

    position: int
    right_percent: int
    text: str = ""  # "62% of the class got this right. Most wrong answers were B."


class StudentInsights(BaseModel):
    """Everything extra the student's report shows: rank, class average, chapters, style, per question."""

    class_size: int
    rank: int
    rank_text: str
    average_text: str
    style_text: str | None
    chapters: list[ChapterCompare]
    questions: list[QuestionInsight]


def student_insights(metrics: StudentMetrics, class_view: ClassMetrics, lang: Language = Language.EN) -> StudentInsights | None:
    """Insights for one submitted attempt against the class so far; None while it is the only submission."""
    comparison: Comparison | None = compare_student(metrics.attempt_id, class_view)
    if comparison is None:
        return None
    style_text = style_sentence(metrics.style_losses, "insight.style.student", lang, marks_lost=metrics.marks_lost)
    return StudentInsights(
        class_size=comparison.class_size,
        rank=comparison.rank,
        rank_text=_say("insight.rank", lang, rank_label=ordinal(comparison.rank, lang), class_size=comparison.class_size),
        average_text=_say(
            "insight.average", lang,
            class_mean_score=comparison.class_mean_score, max_score=comparison.max_score, score=comparison.score,
        ),  # fmt: skip
        style_text=style_text,
        chapters=comparison.chapters,
        questions=[
            QuestionInsight(
                position=q.position,
                right_percent=q.right_percent,
                text=" ".join(
                    t for t in (_say("insight.question.right", lang, right_percent=q.right_percent), _question_text(q, lang, shared_only=False)) if t
                ),
            )
            for q in comparison.questions
        ],
    )


# --------------------------------------------------------------------------- class


class ClassQuestionInsight(BaseModel):
    """One question for the teacher: percent right, the most chosen wrong answer, and the shared-mistake sentence."""

    position: int
    right_percent: int
    common_wrong: str | None  # "B" or a value
    shared_mistake: bool
    text: str | None  # "Most chose B: a shared misunderstanding."


class ClassInsights(BaseModel):
    """Everything extra the teacher's results show: style sentence, per question, score distribution."""

    style_text: str | None
    questions: list[ClassQuestionInsight]
    score_distribution: list[ScoreBin]
    not_submitted: int


def class_insights(metrics: ClassMetrics, not_submitted: int, lang: Language = Language.EN) -> ClassInsights:
    """Insights for the teacher's results. `not_submitted` = students who started but have not submitted."""
    total_lost = sum(item.marks_lost for item in metrics.style_losses)
    return ClassInsights(
        style_text=style_sentence(metrics.style_losses, "insight.style.class", lang, marks_lost=total_lost),
        questions=[
            ClassQuestionInsight(
                position=q.position,
                right_percent=q.right_percent,
                common_wrong=option_label(q.type, q.common_wrong) if q.common_wrong is not None else None,
                shared_mistake=q.shared_mistake,
                text=_question_text(q, lang, shared_only=True),
            )
            for q in metrics.question_stats
        ],
        score_distribution=metrics.score_distribution,
        not_submitted=not_submitted,
    )
