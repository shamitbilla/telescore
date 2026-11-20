"""Block 2 analytics: question style, per-question class results, score distribution, rank and
class comparison, and the plain sentences that go with them (English and Marathi)."""

import re

import pytest

from telescore.core.models import Blueprint, Language, QuestionType
from telescore.engine.analyzer import (
    QuestionStyle,
    analyze_class,
    compare_student,
    question_style,
    score_distribution,
)
from telescore.engine.insights import class_insights, option_label, ordinal, student_insights, style_sentence
from tests.conftest import make_question
from tests.engine.test_analyzer import BANK, PAPER, analyze, submission

CAREFUL = [("c", 90), ("c", 80), ("w", 100), ("c", 70), ("c", 85)]  # 15 marks
GUESSER = [("w", 3), ("c", 2), ("w", 4), ("w", 3), ("w", 2)]  # 0 marks
RUSHER = [("c", 90), ("c", 80), ("c", 95), ("w", 6), ("s", 3)]  # 11 marks


def with_answer(sub, question_id: str, answer: str):  # type: ignore[no-untyped-def]
    """The same submission with one answer replaced (to make wrong answers differ)."""
    sub.responses[question_id] = sub.responses[question_id].model_copy(update={"answer": answer})
    return sub


# --------------------------------------------------------------------------- style


def test_question_style_rules() -> None:
    mcq = make_question("A", "U1", "p")
    assert question_style(mcq) is QuestionStyle.CALCULATION
    assert question_style(make_question("B", "U1", "p", QuestionType.NUM)) is QuestionStyle.NUMERICAL
    for text in ("Given below are two statements: ...", "Assertion (A) and Reason (R)", "Which of these is FALSE?"):
        assert question_style(mcq.model_copy(update={"text": text})) is QuestionStyle.THEORY, text
    assert question_style(mcq.model_copy(update={"text": "A statementless ball of mass 2 kg"})) is QuestionStyle.CALCULATION


def test_marks_lost_by_style(blueprint: Blueprint) -> None:
    # Q1, Q2 (calculation) and Q4 (numerical) wrong: 10 and 5 marks lost.
    m = analyze(submission("a", [("w", 60), ("w", 60), ("c", 60), ("w", 60), ("c", 60)]), blueprint=blueprint, predict=False)
    assert [(s.style.value, s.questions, s.marks_lost) for s in m.style_losses] == [("calculation", 4, 10), ("numerical", 1, 5)]


def test_style_sentence_names_the_costliest_style_and_needs_two_styles(blueprint: Blueprint) -> None:
    m = analyze(submission("a", [("w", 60), ("w", 60), ("c", 60), ("w", 60), ("c", 60)]), blueprint=blueprint, predict=False)
    text = style_sentence(m.style_losses, "insight.style.student", Language.EN, marks_lost=m.marks_lost)
    assert text == "Your calculation questions lost the most marks: 10 of the 15 you lost."
    mr = style_sentence(m.style_losses, "insight.style.student", Language.MR, marks_lost=m.marks_lost)
    assert mr is not None and re.search(r"[ऀ-ॿ]", mr) and "10" in mr and "15" in mr
    assert style_sentence(m.style_losses[:1], "insight.style.student", Language.EN, marks_lost=10) is None
    nothing_lost = analyze(submission("n", [("c", 60)] * 5), blueprint=blueprint, predict=False)
    assert style_sentence(nothing_lost.style_losses, "insight.style.student", Language.EN, marks_lost=0) is None


# --------------------------------------------------------------------------- per question


def test_question_stats_and_shared_mistake(blueprint: Blueprint) -> None:
    plan = [("w", 60), ("c", 60), ("c", 60), ("c", 60), ("c", 60)]
    subs = [
        submission("a", [("c", 60)] * 5),
        submission("b", plan),  # Q1 wrong "2"
        submission("c", plan),  # Q1 wrong "2"
        with_answer(submission("d", plan), "Q1", "3"),  # Q1 wrong "3"
    ]
    stats = analyze_class(PAPER, subs, BANK, blueprint).question_stats
    q1, q3 = stats[0], stats[2]
    assert (q1.right, q1.wrong, q1.right_percent) == (1, 3, 25)
    assert (q1.common_wrong, q1.common_wrong_count, q1.shared_mistake) == ("2", 2, True)
    assert (q3.right_percent, q3.common_wrong, q3.shared_mistake) == (100, None, False)
    assert option_label(QuestionType.MCQ, "2") == "B" and option_label(QuestionType.NUM, "12") == "12"


def test_two_different_wrong_answers_are_not_a_shared_mistake(blueprint: Blueprint) -> None:
    subs = [submission("a", [("w", 60)] * 5), with_answer(submission("b", [("w", 60)] * 5), "Q1", "3")]
    q1 = analyze_class(PAPER, subs, BANK, blueprint).question_stats[0]
    assert q1.common_wrong_count == 1 and not q1.shared_mistake


def test_numerical_wrong_answers_compare_as_numbers(blueprint: Blueprint) -> None:
    subs = [with_answer(submission(x, [("c", 60)] * 3 + [("w", 60)] + [("c", 60)]), "Q4", v) for x, v in (("a", "7"), ("b", "7.0"))]
    q4 = analyze_class(PAPER, subs, BANK, blueprint).question_stats[3]
    assert q4.common_wrong == "7" and q4.common_wrong_count == 2 and q4.shared_mistake


def test_class_insights_sentence_and_not_submitted(blueprint: Blueprint) -> None:
    plan = [("w", 60), ("c", 60), ("c", 60), ("c", 60), ("c", 60)]
    subs = [submission("a", [("c", 60)] * 5), submission("b", plan), submission("c", plan)]
    view = analyze_class(PAPER, subs, BANK, blueprint)
    en = class_insights(view, not_submitted=2)
    assert en.not_submitted == 2
    assert en.questions[0].text == "Most chose B: a shared misunderstanding." and en.questions[0].common_wrong == "B"
    assert en.questions[1].text is None and en.questions[1].right_percent == 100
    assert en.style_text == "The class lost the most marks on calculation questions: 10 of 10."
    mr = class_insights(view, 0, Language.MR)
    assert mr.questions[0].text is not None and re.search(r"[ऀ-ॿ]", mr.questions[0].text)


# --------------------------------------------------------------------------- score distribution


def test_score_distribution_bands() -> None:
    bins = score_distribution([0, 4, 4, 8, 20])
    assert [(b.low, b.high, b.students) for b in bins] == [(0, 3, 1), (4, 7, 2), (8, 11, 1), (12, 15, 0), (16, 19, 0), (20, 23, 1)]
    wide = score_distribution([-5, 20])  # wider spread: bands of 8 marks, still at most 6 bars
    assert [(b.low, b.students) for b in wide] == [(-8, 1), (0, 0), (8, 0), (16, 1)]
    assert score_distribution([]) == []
    assert sum(b.students for b in score_distribution([3, 3, 3])) == 3


# --------------------------------------------------------------------------- rank and class


def test_rank_class_average_and_chapter_comparison(blueprint: Blueprint) -> None:
    subs = [submission("a", CAREFUL), submission("b", GUESSER), submission("c", RUSHER)]
    view = analyze_class(PAPER, subs, BANK, blueprint)
    ranks = {s.attempt_id: compare_student(s.attempt_id, view).rank for s in view.students}  # type: ignore[union-attr]
    assert ranks == {"a": 1, "c": 2, "b": 3}
    c = compare_student("c", view)
    assert c is not None and c.class_size == 3 and c.score == 11 and c.class_mean_score == round(26 / 3, 1)
    u1 = next(x for x in c.chapters if x.unit_id == "U1")
    assert (u1.you_percent, u1.class_percent) == (50, 33)  # same numbers as the class grid
    assert compare_student("nobody", view) is None


def test_tied_scores_share_a_rank(blueprint: Blueprint) -> None:
    view = analyze_class(PAPER, [submission("a", CAREFUL), submission("b", CAREFUL), submission("c", GUESSER)], BANK, blueprint)
    assert [compare_student(a, view).rank for a in "abc"] == [1, 1, 3]  # type: ignore[union-attr]


def test_no_comparison_for_a_single_submission(blueprint: Blueprint) -> None:
    sub = submission("a", CAREFUL)
    view = analyze_class(PAPER, [sub], BANK, blueprint)
    assert compare_student("a", view) is None
    assert student_insights(analyze(sub, blueprint=blueprint, predict=False), view) is None


@pytest.mark.parametrize(("n", "text"), [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th"), (21, "21st"), (22, "22nd")])
def test_ordinals(n: int, text: str) -> None:
    assert ordinal(n) == text and ordinal(n, Language.MR) == str(n)


def test_student_insight_sentences_in_both_languages(blueprint: Blueprint) -> None:
    subs = [submission("a", CAREFUL), submission("b", GUESSER), submission("c", RUSHER)]
    view = analyze_class(PAPER, subs, BANK, blueprint)
    me = analyze(subs[2], subs, blueprint=blueprint, predict=False)
    en = student_insights(me, view)
    assert en is not None
    assert en.rank_text == "You ranked 2nd of 3 in this test."
    assert en.average_text == "Class average: 8.7 out of 20."  # the student's own score is in the headline, once
    assert en.questions[0].text == "67% of the class got this right."
    mr = student_insights(me, view, Language.MR)
    assert mr is not None and re.search(r"[ऀ-ॿ]", mr.rank_text)
    nums = lambda t: sorted(re.findall(r"\d+(?:\.\d+)?", t))  # noqa: E731
    assert nums(mr.rank_text) == nums(en.rank_text) and nums(mr.average_text) == nums(en.average_text)


def test_score_distribution_last_band_ends_at_max_score() -> None:
    bins = score_distribution([0, 20, 20], max_score=20)
    assert bins[-1].high == 20 and bins[-1].students == 2
    assert score_distribution([20, 20], max_score=20)[-1].low <= 20
