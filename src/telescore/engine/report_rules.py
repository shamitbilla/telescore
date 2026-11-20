"""Rule-based reports: the main report, shown the moment a student submits.

Written by code from the named facts, in plain words a 17-year-old and a parent understand.
Every number is a {placeholder}; engine.report_text fills them in and checks the copy.

Student report
- The headline depends on the situation (see Situation): all correct, guessing, rushing,
  many blanks, wrong answers bunched in one topic, a strong score with one weak chapter, or
  a mixed result.
- The 3 actions are the 3 that would win back the most marks on this test
  (StudentMetrics.recoverable, largest first). Each lost mark counts toward one action only.
  If fewer than 3 exist, the rest point to heavy chapters not tested yet, or to keeping a
  good pace.

Class report
- Actions are ranked the same way, by the marks behind them: the chapter to re-teach, the
  students who guessed, the students who rushed, and the question most students got wrong.
"""

from collections.abc import Callable
from enum import Enum

from telescore.core.models import ReportContent
from telescore.engine.analyzer import ClassMetrics, LossCause, StudentMetrics
from telescore.engine.report_facts import MAX_ACTIONS, Facts

STRONG_SCORE_SHARE = 0.7  # a score at or above this share of the maximum counts as strong


class Situation(str, Enum):
    """The overall story of one attempt, which picks the headline."""

    ALL_CORRECT = "all_correct"
    GUESSING = "guessing"
    RUSHING = "rushing"
    MANY_SKIPS = "many_skips"
    TOPIC_CLUSTER = "topic_cluster"
    STRONG_ONE_WEAK = "strong_one_weak"
    MIXED = "mixed"


HEADLINES: dict[Situation, str] = {
    Situation.ALL_CORRECT: "All {correct} right: {score} out of {max_score}. Careful, clean work from start to finish.",
    Situation.GUESSING: (
        "You scored {score} out of {max_score}. Most of the marks you lost went on answers given in a few "
        "seconds, and those are the easiest marks to win back."
    ),
    Situation.RUSHING: (
        "You scored {score} out of {max_score}. You worked carefully at the start, then the "
        "{rushing_last_label} went by too fast."
    ),
    Situation.MANY_SKIPS: (
        "You scored {score} out of {max_score} and left {skipped} questions blank. A blank can never "
        "score, so that is where your next marks are."
    ),
    Situation.TOPIC_CLUSTER: (
        "You scored {score} out of {max_score}. Your wrong answers bunched up in one topic, "
        "{action_1_topic}, so one focused fix goes a long way."
    ),
    Situation.STRONG_ONE_WEAK: "Strong test: {score} out of {max_score}. {top_chapter} is the one chapter holding you back.",
    Situation.MIXED: (
        "You scored {score} out of {max_score}: {correct} right, {wrong} wrong and {skipped} skipped. "
        "{top_chapter} is the place to start."
    ),
}

# "{A_x}" stands for "{action_<n>_x}" of the action's rank n.
ACTION_COPY: dict[LossCause, str] = {
    LossCause.GUESSING: (
        "Stop guessing when you are stuck. Answers that took only a few seconds cost you "
        "{marks_lost_fast_wrong} marks: {fast_wrong} of {fast_answers} were wrong. If a question does not "
        "click, leave it blank, because a blank loses nothing extra."
    ),
    LossCause.RUSHING: (
        "Pace the end of the paper. Your {rushing_last_label} got about {rushing_time_after_s} seconds each, "
        "against {rushing_time_before_s} before, and that cost {A_marks} marks. Check the clock halfway "
        "through so the end gets the same care."
    ),
    LossCause.SKIPS: (
        "Have a go at {A_questions}, the ones you left blank. Write down what is given and the first "
        "equation you would use; that first step often unlocks the rest."
    ),
    LossCause.TOPIC: (
        "Go back to {A_topic} in {A_chapter}. {A_questions} were on it and cost {A_marks} marks. Redo them "
        "without the solution, then try a few more on the same idea."
    ),
    LossCause.CHAPTER: (
        "Revisit {A_chapter}, starting with {A_topic}. {A_questions} cost you {A_marks} marks, and this "
        "chapter is about {A_share_percent}% of the real paper."
    ),
}

NEXT_CHAPTER_COPY = [
    "Start on {next_1_chapter} next. It was not in this test and is about {next_1_share_percent}% of the real paper.",
    "After that, take on {next_2_chapter}: about {next_2_share_percent}% of the real paper, and not tested yet.",
    "Then {next_3_chapter}, about {next_3_share_percent}% of the real paper, to round out your preparation.",
]
KEEP_PACE = "Keep your pace of about {mean_time_s} seconds a question. It gave you time to think each one through."
REVIEW_WRONG = (
    "Go through {wrong_questions} again with the worked answers below, and say out loud why each one went wrong."
)


def _action(cause: LossCause, rank: int) -> str:
    """The copy for an action at a given rank (1-based)."""
    return ACTION_COPY[cause].replace("{A_", f"{{action_{rank}_")


def _pad(actions: list[str], extras: list[tuple[str, bool]]) -> list[str]:
    """Fill up to 3 actions from (copy, usable) pairs, in order."""
    for copy, usable in extras:
        if len(actions) >= MAX_ACTIONS:
            break
        if usable and copy not in actions:
            actions.append(copy)
    return actions[:MAX_ACTIONS]


# --------------------------------------------------------------------------- student


def student_situation(m: StudentMetrics) -> Situation:
    """Which story the headline tells. The biggest cause of lost marks decides."""
    if m.marks_lost == 0:
        return Situation.ALL_CORRECT
    top = m.recoverable[0].cause if m.recoverable else LossCause.CHAPTER
    by_cause = {
        LossCause.GUESSING: Situation.GUESSING,
        LossCause.RUSHING: Situation.RUSHING,
        LossCause.SKIPS: Situation.MANY_SKIPS,
        LossCause.TOPIC: Situation.TOPIC_CLUSTER,
    }
    if top in by_cause:
        return by_cause[top]
    weak_chapters = sum(1 for c in m.chapters if c.marks_lost > 0)
    if m.score >= STRONG_SCORE_SHARE * m.max_score and weak_chapters == 1 and m.fix_first:
        return Situation.STRONG_ONE_WEAK
    return Situation.MIXED


def student_draft(m: StudentMetrics, facts: Facts) -> tuple[ReportContent, Situation]:
    """The rule-based student report, with placeholders, and the situation it describes."""
    situation = student_situation(m)
    headline = HEADLINES[situation]
    if "{top_chapter}" in headline and "top_chapter" not in facts:  # lost marks only in zero-weight chapters
        headline = "You scored {score} out of {max_score}: {correct} right, {wrong} wrong and {skipped} skipped."
    actions = [_action(item.cause, rank) for rank, item in enumerate(m.recoverable[:MAX_ACTIONS], start=1)]
    calm = not m.guessing.flagged and not m.rushing.flagged
    extras = [(copy, f"next_{i}_chapter" in facts) for i, copy in enumerate(NEXT_CHAPTER_COPY, start=1)]
    if situation is Situation.ALL_CORRECT:
        extras.insert(2, (KEEP_PACE, calm))
    else:
        extras.insert(1, (KEEP_PACE, calm and m.correct > 0))
    extras.append((REVIEW_WRONG, "wrong_questions" in facts))
    return ReportContent(headline=headline, actions=_pad(actions, extras)), situation


# --------------------------------------------------------------------------- class


CLASS_ACTIONS: dict[str, str] = {
    "reteach": (
        "Re-teach {reteach_chapter} first. The class got {reteach_accuracy_percent}% right there and lost "
        "{reteach_marks_lost} marks, and it is about {reteach_share_percent}% of the real paper."
    ),
    "guessers": (
        "Talk to {guessers} about guessing. Fast wrong answers cost {marks_lost_guessing} marks; remind "
        "them a blank loses nothing extra."
    ),
    "rushers": (
        "Talk to {rushers} about pacing. They slowed down and then rushed the end, which cost "
        "{marks_lost_rushing} marks."
    ),
    "hardest": (
        "Solve {hardest_question} on the board. {hardest_question_wrong} got it wrong, and it tests "
        "{hardest_question_topic}."
    ),
}
CLASS_NEXT = [
    "Plan {next_1_chapter} next: about {next_1_share_percent}% of the real paper and not tested yet.",
    "Then {next_2_chapter}, about {next_2_share_percent}% of the real paper.",
    "Then {next_3_chapter}, about {next_3_share_percent}% of the real paper.",
]


def class_draft(m: ClassMetrics, facts: Facts) -> ReportContent:
    """The rule-based class report, with placeholders. Actions ranked by the marks behind them."""
    if m.submissions == 1:
        headline = "{submissions_label} submitted so far, scoring {highest_score} out of {max_score}."
    elif m.class_accuracy_percent == 100:
        headline = "{submissions_label} submitted and every answer was right. Average {mean_score} out of {max_score}."
    else:
        headline = "{submissions_label} submitted. Average {mean_score} out of {max_score}, from {lowest_score} to {highest_score}."
    if "reteach_chapter" in facts:
        headline += " {reteach_chapter} needs the most work."

    marks: dict[str, Callable[[], int]] = {
        "reteach": lambda: m.reteach.marks_lost_total if m.reteach else 0,
        "guessers": lambda: m.marks_lost_guessing_total if m.guessers else 0,
        "rushers": lambda: m.marks_lost_rushing_total if m.rushers else 0,
        "hardest": lambda: m.hardest_question.marks_lost_total if m.hardest_question else 0,
    }
    ranked = sorted((key for key in CLASS_ACTIONS if marks[key]() > 0), key=lambda k: -marks[k]())
    actions = [CLASS_ACTIONS[key] for key in ranked]
    extras = [(copy, f"next_{i}_chapter" in facts) for i, copy in enumerate(CLASS_NEXT, start=1)]
    return ReportContent(headline=headline, actions=_pad(actions, extras))
