"""Analyzer: each rule, with hand-made papers so every expected number is worked out by hand."""

import random

import pytest

from telescore.core.models import Attempt, AttemptStatus, Blueprint, Paper, QuestionType, Response
from telescore.engine.analyzer import (
    Outcome,
    QuestionResult,
    Submission,
    analyze_attempt,
    analyze_class,
    check_rushing,
    chapter_beta,
    guesser_flag_at,
    is_correct,
    percent,
    predict_score_range,
    rapid_thresholds,
    score_questions,
)
from tests.conftest import make_question

# U5 Rotational Motion has weight 0.076, U1 Units and Measurements 0.036 in the fixture blueprint.
QUESTIONS = [
    make_question("Q1", "U5", "p1"),
    make_question("Q2", "U5", "p2"),
    make_question("Q3", "U1", "p3"),
    make_question("Q4", "U1", "p4", QuestionType.NUM),
    make_question("Q5", "U12", "p5"),
]
BANK = {q.id: q for q in QUESTIONS}
QIDS = [q.id for q in QUESTIONS]
PAPER = Paper(
    paper_id="p-test", class_id="c", blueprint_id="bp", unit_ids=["U1", "U5", "U12"],
    question_ids=QIDS, seed=1, allocation={},
)  # fmt: skip

RIGHT = {"Q1": "1", "Q2": "1", "Q3": "1", "Q4": "42", "Q5": "1"}
WRONG = {"Q1": "2", "Q2": "2", "Q3": "2", "Q4": "7", "Q5": "2"}


def submission(attempt_id: str, plan: list[tuple[str, float]], changes: int = 0) -> Submission:
    """plan[i] = (outcome letter c/w/s/n, seconds) for question i; n = never opened (no response)."""
    attempt = Attempt(attempt_id=attempt_id, paper_id=PAPER.paper_id, nickname=f"nick-{attempt_id}", status=AttemptStatus.SUBMITTED)
    responses = []
    for qid, (kind, secs) in zip(QIDS, plan):
        if kind == "n":
            continue
        answer = {"c": RIGHT[qid], "w": WRONG[qid], "s": None}[kind]
        responses.append(
            Response(attempt_id=attempt_id, question_id=qid, answer=answer, time_ms=int(secs * 1000), answer_changes=changes)
        )
    return Submission.of(attempt, responses)


def analyze(sub: Submission, everyone: list[Submission] | None = None, blueprint: Blueprint | None = None, **kw):
    """analyze_attempt with the module's paper and bank."""
    return analyze_attempt(PAPER, sub, everyone or [sub], BANK, blueprint, **kw)


# --------------------------------------------------------------------------- marking


def test_percent_rounds_half_up() -> None:
    assert percent(1, 8) == 13  # 12.5
    assert percent(2, 3) == 67
    assert percent(0, 0) == 0


@pytest.mark.parametrize(
    ("qtype", "answer", "expected"),
    [
        (QuestionType.MCQ, "1", True),
        (QuestionType.MCQ, " 1 ", True),
        (QuestionType.MCQ, "2", False),
        (QuestionType.MCQ, None, False),
        (QuestionType.NUM, "42", True),
        (QuestionType.NUM, "42.0", True),
        (QuestionType.NUM, "42.1", False),
        (QuestionType.NUM, "abc", False),
    ],
)
def test_is_correct(qtype: QuestionType, answer: str | None, expected: bool) -> None:
    question = make_question("X", "U1", "p", qtype)
    assert is_correct(question, answer) is expected


def test_score_and_marks_lost(blueprint: Blueprint) -> None:
    # Q1 right (+4), Q2 wrong (-1, lost 5), Q3 skipped (0, lost 4), Q4 right, Q5 never opened (skipped)
    m = analyze(submission("a", [("c", 60), ("w", 60), ("s", 10), ("c", 60), ("n", 0)]), blueprint=blueprint)
    assert (m.score, m.max_score) == (4 - 1 + 0 + 4 + 0, 20)
    assert (m.correct, m.wrong, m.skipped, m.answered) == (2, 1, 2, 3)
    assert m.marks_lost == 5 + 4 + 4
    assert m.accuracy_percent == 40
    outcomes = [q.outcome for q in m.question_results]
    assert outcomes == [Outcome.CORRECT, Outcome.WRONG, Outcome.SKIPPED, Outcome.CORRECT, Outcome.SKIPPED]
    assert [q.marks_lost for q in m.question_results] == [0, 5, 4, 0, 4]


def test_chapter_and_topic_totals(blueprint: Blueprint) -> None:
    m = analyze(submission("a", [("c", 60), ("w", 60), ("s", 10), ("c", 60), ("w", 30)]), blueprint=blueprint)
    by_unit = {c.unit_id: c for c in m.chapters}
    assert (by_unit["U5"].correct, by_unit["U5"].wrong, by_unit["U5"].marks, by_unit["U5"].marks_lost) == (1, 1, 3, 5)
    assert (by_unit["U1"].skipped, by_unit["U1"].marks_lost, by_unit["U1"].accuracy_percent) == (1, 4, 50)
    assert by_unit["U12"].marks_lost == 5
    assert by_unit["U5"].chapter == "Rotational Motion"
    # sorted by marks lost, ties in syllabus order
    assert [c.unit_id for c in m.chapters] == ["U5", "U12", "U1"]
    assert sum(t.marks_lost for t in m.topics) == m.marks_lost


def test_fix_first_weights_marks_lost_by_blueprint(blueprint: Blueprint) -> None:
    # U1 loses 9 (wrong + skip) x 0.036 = 0.324; U5 loses 5 x 0.076 = 0.38 -> U5 first despite fewer marks
    m = analyze(submission("a", [("c", 60), ("w", 60), ("w", 60), ("s", 60), ("c", 60)]), blueprint=blueprint)
    assert [f.unit_id for f in m.fix_first] == ["U5", "U1"]
    assert m.fix_first[0].priority == pytest.approx(0.38)
    assert m.fix_first[0].share_of_next_paper_percent == 7.6
    assert all(f.marks_lost > 0 for f in m.fix_first)  # U12 lost nothing, so it is not listed


def test_answer_changes_and_skips(blueprint: Blueprint) -> None:
    m = analyze(submission("a", [("c", 60), ("s", 60), ("c", 60), ("c", 60), ("c", 60)], changes=2), blueprint=blueprint)
    assert m.answer_changes == 10 and m.questions_changed == 5
    assert m.skipped == 1


# --------------------------------------------------------------------------- rapid guessing


def test_fixed_bar_when_fewer_than_three_answered_times(blueprint: Blueprint) -> None:
    a = submission("a", [("w", 7.9), ("c", 8.0), ("s", 1), ("w", 3), ("c", 30)])
    m = analyze(a, blueprint=blueprint)
    rapid = [q.position for q in m.question_results if q.rapid_guess]
    assert rapid == [1, 4]  # 8.0 s is not below 8 s; a skip is never a guess
    assert m.guessing.rapid_guesses == 2 and m.guessing.rapid_guesses_wrong == 2
    assert m.guessing.rule == "fixed"
    assert all(q.rapid_threshold_s == 8.0 for q in m.question_results)


def test_median_bar_with_three_or_more_attempts() -> None:
    # Q1 times 100, 50, 10 -> median 50 -> bar max(5, 15) = 15
    subs = [
        submission("a", [("c", 100)] * 5),
        submission("b", [("c", 50)] * 5),
        submission("c", [("w", 10)] * 5),
    ]
    bars = rapid_thresholds(PAPER, subs)
    assert bars["Q1"] == (15.0, "median")


def test_median_bar_never_below_five_seconds() -> None:
    subs = [submission(x, [("c", 6)] * 5) for x in "abc"]  # 30% of 6 = 1.8 -> floor 5
    assert rapid_thresholds(PAPER, subs)["Q1"] == (5.0, "median")


def test_skipped_times_do_not_count_toward_median() -> None:
    subs = [submission("a", [("c", 100)] * 5), submission("b", [("c", 100)] * 5), submission("c", [("s", 1)] * 5)]
    assert rapid_thresholds(PAPER, subs)["Q1"] == (8.0, "fixed")  # only 2 answered times


def test_guesser_flag(blueprint: Blueprint) -> None:
    assert guesser_flag_at(5) == 2 and guesser_flag_at(10) == 3 and guesser_flag_at(1) == 1
    one = analyze(submission("a", [("w", 2), ("c", 60), ("c", 60), ("c", 60), ("c", 60)]), blueprint=blueprint)
    two = analyze(submission("b", [("w", 2), ("c", 3), ("c", 60), ("c", 60), ("c", 60)]), blueprint=blueprint)
    assert not one.guessing.flagged
    assert two.guessing.flagged and two.guessing.rapid_guesses_wrong == 1


# --------------------------------------------------------------------------- rushing


def _results(plan: list[tuple[str, float]], blueprint: Blueprint):
    sub = submission("a", plan)
    return score_questions(PAPER, sub, BANK, blueprint, rapid_thresholds(PAPER, [sub]))


def test_rushing_flagged_when_time_halves_and_accuracy_drops(blueprint: Blueprint) -> None:
    # last 40% of 5 = 2 questions. Early: 60 s mean, 100%. Last: 10 s, 0% -> flagged.
    r = check_rushing(_results([("c", 60), ("c", 60), ("c", 60), ("w", 10), ("s", 10)], blueprint))
    assert r.checked and r.flagged
    assert (r.last_questions, r.early_mean_time_s, r.last_mean_time_s) == (2, 60.0, 10.0)
    assert (r.early_accuracy_percent, r.last_accuracy_percent) == (100, 0)


def test_rushing_needs_both_time_and_accuracy_drop(blueprint: Blueprint) -> None:
    fast_but_right = check_rushing(_results([("c", 60)] * 3 + [("c", 10)] * 2, blueprint))
    slow_but_wrong = check_rushing(_results([("c", 60)] * 3 + [("w", 40)] * 2, blueprint))
    assert not fast_but_right.flagged and not slow_but_wrong.flagged


def _made_up(outcomes: str, times: list[float]) -> list[QuestionResult]:
    """QuestionResults for any paper length: outcomes like "cccw", one time per question."""
    kinds = {"c": Outcome.CORRECT, "w": Outcome.WRONG, "s": Outcome.SKIPPED}
    return [
        QuestionResult(
            position=i, question_id=f"Q{i}", unit_id="U1", chapter="c", topic="t", type=QuestionType.MCQ,
            answer=None, correct_answer="1", outcome=kinds[k], marks=0, marks_lost=0, time_s=t,
            answer_changes=0, rapid_guess=False, rapid_threshold_s=8.0,
        )  # fmt: skip
        for i, (k, t) in enumerate(zip(outcomes, times), start=1)
    ]


def test_rushing_boundaries() -> None:
    # 10 questions: last 4 vs first 6. Exactly half the time is not "below half".
    half = check_rushing(_made_up("cccccc" + "wwww", [60] * 6 + [30] * 4))
    assert half.last_questions == 4 and not half.flagged
    # A drop of exactly 25 points counts: 100% -> 75%.
    drop_25 = check_rushing(_made_up("cccccc" + "cccw", [60] * 6 + [20] * 4))
    assert (drop_25.early_accuracy_percent, drop_25.last_accuracy_percent) == (100, 75) and drop_25.flagged
    # A drop of 20 points does not: 100% -> 80% (13 questions: last 5 vs first 8).
    drop_20 = check_rushing(_made_up("cccccccc" + "ccccw", [60] * 8 + [20] * 5))
    assert drop_20.last_accuracy_percent == 80 and not drop_20.flagged


def test_rushing_not_checked_on_one_question() -> None:
    r = check_rushing(_made_up("c", [60]))
    assert not r.checked and not r.flagged


def test_rushing_with_no_time_recorded(blueprint: Blueprint) -> None:
    r = check_rushing(_results([("s", 0)] * 5, blueprint))
    assert r.checked and not r.flagged


# --------------------------------------------------------------------------- prediction


def test_chapter_beta_shrinks_toward_class_mean() -> None:
    assert chapter_beta(3, 1, class_mean=0.5, strength=4) == (6.0, 4.0)
    assert chapter_beta(0, 0, class_mean=0.25, strength=0) == (1.0, 1.0)


def test_prediction_is_reproducible_and_in_bounds(blueprint: Blueprint) -> None:
    sub = submission("a", [("c", 60), ("w", 60), ("c", 60), ("c", 60), ("s", 60)])
    first, second = analyze(sub, blueprint=blueprint).predicted, analyze(sub, blueprint=blueprint).predicted
    assert first == second
    assert first.max_score == 100 and first.questions_per_paper == 25 and first.simulated_papers == 2000
    assert -25 <= first.low <= first.median <= first.high <= 100


def test_stronger_student_gets_higher_range(blueprint: Blueprint) -> None:
    strong = submission("s", [("c", 60)] * 5)
    weak = submission("w", [("w", 60)] * 5)
    everyone = [strong, weak]
    s = analyze(strong, everyone, blueprint).predicted
    w = analyze(weak, everyone, blueprint).predicted
    assert s.low > w.high


def test_student_who_skips_everything_predicts_near_zero(blueprint: Blueprint) -> None:
    p = analyze(submission("a", [("s", 5)] * 5), blueprint=blueprint).predicted
    assert -10 <= p.low <= p.high <= 25


def test_untested_chapters_use_overall_accuracy(blueprint: Blueprint) -> None:
    # Only U5 tested; a perfect student should still predict well everywhere, not 50/50.
    rng = random.Random(1)
    perfect = score_questions(PAPER, submission("a", [("c", 60)] * 5), BANK, blueprint, rapid_thresholds(PAPER, []))
    p = predict_score_range(perfect, [perfect], blueprint, rng, papers=500)
    assert p.median > 50


def test_predict_can_be_skipped(blueprint: Blueprint) -> None:
    assert analyze(submission("a", [("c", 60)] * 5), blueprint=blueprint, predict=False).predicted is None


# --------------------------------------------------------------------------- class view


def test_class_view(blueprint: Blueprint) -> None:
    careful = submission("a", [("c", 90), ("c", 80), ("w", 100), ("c", 70), ("c", 85)])
    guesser = submission("b", [("w", 3), ("c", 2), ("w", 4), ("w", 3), ("w", 2)])
    rusher = submission("c", [("c", 90), ("c", 80), ("c", 95), ("w", 6), ("s", 3)])
    m = analyze_class(PAPER, [careful, guesser, rusher], BANK, blueprint)

    assert m.submissions == 3 and m.questions == 5 and m.max_score == 20
    assert [s.label for s in m.students] == ["Student 1", "Student 2", "Student 3"]
    assert [s.score for s in m.students] == [15, 0, 11]
    assert m.mean_score == round(26 / 3, 1)
    assert m.guessers == ["Student 2"] and m.rushers == ["Student 3"]

    u1 = next(c for c in m.chapters if c.unit_id == "U1")
    # U1 = Q3, Q4. careful: w,c; guesser: w,w; rusher: c,w -> 2 of 6 right; lost 5+5+5+5 = 20
    assert (u1.class_accuracy_percent, u1.marks_lost_total, u1.questions_in_paper) == (33, 20, 2)
    assert [c.accuracy_percent for c in u1.cells] == [50, 0, 50]
    # re-teach: U1 20 x 0.036 = 0.72; U12 (Q5: c, w, s) 9 x 0.072 = 0.648; U5 (guesser's Q1) 5 x 0.076 = 0.38
    assert m.reteach is not None and m.reteach.unit_id == "U1"
    assert [c.unit_id for c in m.chapters] == ["U1", "U12", "U5"]
    assert [c.priority for c in m.chapters] == [0.72, 0.648, 0.38]


def test_class_view_with_no_submissions(blueprint: Blueprint) -> None:
    m = analyze_class(PAPER, [], BANK, blueprint)
    assert m.submissions == 0 and m.mean_score == 0 and m.reteach is None
    assert all(c.cells == [] for c in m.chapters)


def test_no_reteach_when_nothing_lost(blueprint: Blueprint) -> None:
    m = analyze_class(PAPER, [submission("a", [("c", 60)] * 5)], BANK, blueprint)
    assert m.reteach is None


def test_missing_section_for_type_raises(blueprint: Blueprint) -> None:
    only_mcq = blueprint.model_copy(
        update={"paper_format": blueprint.paper_format.model_copy(update={"sections": blueprint.paper_format.sections[:1], "total_questions": 20})}
    )
    with pytest.raises(ValueError, match="NUM"):
        analyze(submission("a", [("c", 60)] * 5), blueprint=only_mcq)


def test_question_type_marks_come_from_blueprint(blueprint: Blueprint) -> None:
    sections = [s.model_copy(update={"marks": s.marks.model_copy(update={"wrong": 0})}) if s.type is QuestionType.NUM else s for s in blueprint.paper_format.sections]
    no_negative_num = blueprint.model_copy(update={"paper_format": blueprint.paper_format.model_copy(update={"sections": sections})})
    m = analyze(submission("a", [("c", 60), ("c", 60), ("c", 60), ("w", 60), ("c", 60)]), blueprint=no_negative_num)
    q4 = m.question_results[3]
    assert (q4.marks, q4.marks_lost) == (0, 4)


# --------------------------------------------------------------------------- Phase 5 fixes


def test_actions_always_include_the_top_fix_first_chapter(blueprint: Blueprint) -> None:
    """Every c/w/s plan at slow and fast speed: Fix first and the 3 actions never disagree."""
    import itertools

    options = [(k, t) for k in "cws" for t in (60, 2)]
    checked = 0
    for plan in itertools.product(options, repeat=5):
        m = analyze(submission("x", list(plan)), blueprint=blueprint, predict=False)
        if not m.fix_first:
            continue
        top = m.fix_first[0].unit_id
        assert any(i.unit_id == top for i in m.recoverable[:3]), plan
        checked += 1
    assert checked > 7000


def test_top_chapter_action_when_its_marks_were_counted_under_guessing(blueprint: Blueprint) -> None:
    # Guesser: the two fast wrong answers in U5 (Q1, Q2) go to the guessing action, yet U5 is Fix first.
    m = analyze(submission("g", [("w", 2), ("w", 2), ("c", 60), ("c", 60), ("c", 60)]), blueprint=blueprint, predict=False)
    assert m.fix_first[0].unit_id == "U5" and m.guessing.flagged
    own = next(i for i in m.recoverable[:3] if i.unit_id == "U5")
    assert own.cause.value == "topic" and own.questions == [1, 2]  # built from the chapter's own lost questions


def test_slow_answer_is_never_a_fast_guess() -> None:
    subs = [submission(x, [("c", 100)] * 5) for x in "abc"]  # median 100 s -> 30% = 30 s, capped at 15 s
    assert rapid_thresholds(PAPER, subs)["Q1"] == (15.0, "median")


def test_rushing_that_cost_no_marks_is_not_flagged_in_the_class_view(blueprint: Blueprint) -> None:
    # Last two answers are fast and wrong: rushing is detected, but those marks count as guessing.
    sub = submission("r", [("c", 60)] * 3 + [("w", 2)] * 2)
    m = analyze(sub, blueprint=blueprint, predict=False)
    assert m.rushing.flagged and m.marks_lost_rushing == 0
    c = analyze_class(PAPER, [sub], BANK, blueprint)
    assert c.rushers == [] and not c.students[0].rushing_flagged and c.students[0].guessing_flagged


def test_fast_guessing_that_cost_no_marks_is_not_flagged_in_the_class_view(blueprint: Blueprint) -> None:
    # Two very fast answers, both right: detected as fast guesses, but nothing was lost.
    sub = submission("g", [("c", 2), ("c", 2), ("c", 60), ("c", 60), ("c", 60)])
    m = analyze(sub, blueprint=blueprint, predict=False)
    assert m.guessing.flagged and m.marks_lost_fast_wrong == 0
    c = analyze_class(PAPER, [sub], BANK, blueprint)
    assert c.guessers == [] and not c.students[0].guessing_flagged
    # One fast wrong answer is enough to flag when guessing was detected.
    costly = submission("h", [("w", 2), ("c", 2), ("c", 60), ("c", 60), ("c", 60)])
    assert analyze_class(PAPER, [costly], BANK, blueprint).guessers == ["Student 1"]
