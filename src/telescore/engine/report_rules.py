"""Rule-based reports: the main report, shown the moment a student submits.

Written by code from the named facts, in plain words a 17-year-old and a parent understand.
Every number is a {placeholder}; engine.report_text fills them in and checks the copy.
The sentences themselves, in English and Marathi, live in engine.report_translations.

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

from telescore.core.models import Language, ReportContent
from telescore.engine.analyzer import ClassMetrics, LossCause, StudentMetrics
from telescore.engine.report_facts import MAX_ACTIONS, Facts
from telescore.engine.report_translations import template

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


def _action(cause: LossCause, rank: int, lang: Language) -> str:
    """The copy for an action at a given rank (1-based)."""
    return template(f"student.action.{cause.value}", lang).replace("{A_", f"{{action_{rank}_")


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


def student_draft(m: StudentMetrics, facts: Facts, lang: Language = Language.EN) -> tuple[ReportContent, Situation]:
    """The rule-based student report in `lang`, with placeholders, and the situation it describes."""
    situation = student_situation(m)
    headline = template(f"student.headline.{situation.value}", lang)
    if "{top_chapter}" in headline and "top_chapter" not in facts:  # lost marks only in zero-weight chapters
        headline = template("student.headline.plain", lang)
    actions = [_action(item.cause, rank, lang) for rank, item in enumerate(m.recoverable[:MAX_ACTIONS], start=1)]
    calm = not m.guessing.flagged and not m.rushing.flagged
    keep_pace = template("student.keep_pace", lang)
    extras = [(template(f"student.next.{i}", lang), f"next_{i}_chapter" in facts) for i in range(1, MAX_ACTIONS + 1)]
    if situation is Situation.ALL_CORRECT:
        extras.insert(2, (keep_pace, calm))
    else:
        extras.insert(1, (keep_pace, calm and m.correct > 0))
    extras.append((template("student.review_wrong", lang), "wrong_questions" in facts))
    return ReportContent(headline=headline, actions=_pad(actions, extras)), situation


# --------------------------------------------------------------------------- class


CLASS_ACTION_KINDS = ("reteach", "guessers", "rushers", "hardest")


def class_draft(m: ClassMetrics, facts: Facts, lang: Language = Language.EN) -> ReportContent:
    """The rule-based class report in `lang`, with placeholders. Actions ranked by the marks behind them."""
    if m.submissions == 1:
        headline = template("class.headline.one", lang)
    elif m.class_accuracy_percent == 100:
        headline = template("class.headline.all_right", lang)
    else:
        headline = template("class.headline.normal", lang)
    if "reteach_chapter" in facts:
        # "Needs the most work" is only true when the chapter also has the lowest % right.
        lowest = m.reteach is not None and m.reteach.lowest_accuracy
        headline += template("class.headline.reteach_suffix" if lowest else "class.headline.reteach_suffix_marks", lang)

    marks: dict[str, Callable[[], int]] = {
        "reteach": lambda: m.reteach.marks_lost_total if m.reteach else 0,
        "guessers": lambda: m.marks_lost_guessing_total if m.guessers else 0,
        "rushers": lambda: m.marks_lost_rushing_total if m.rushers else 0,
        "hardest": lambda: m.hardest_question.marks_lost_total if m.hardest_question else 0,
    }
    ranked = sorted((key for key in CLASS_ACTION_KINDS if marks[key]() > 0), key=lambda k: -marks[k]())
    actions = [template(f"class.action.{key}", lang) for key in ranked]
    extras = [(template(f"class.next.{i}", lang), f"next_{i}_chapter" in facts) for i in range(1, MAX_ACTIONS + 1)]
    return ReportContent(headline=headline, actions=_pad(actions, extras))
