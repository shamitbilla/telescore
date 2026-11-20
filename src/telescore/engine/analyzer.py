"""Analyzer: turns submitted attempts into numbers. Pure Python, no AI, no HTTP.

Per attempt (analyze_attempt -> StudentMetrics):
- Score from the paper's marking (JEE Main: +4 correct, -1 wrong, 0 skipped).
- Marks lost per question: wrong = correct marks - wrong marks (5), skipped = correct marks (4).
  Totals per chapter and per topic.
- Fix-first list: chapter marks lost x blueprint weight, highest first.
- Rapid guessing: an answer given faster than max(5 s, 30% of the median time other students
  took on that question), and always under 15 s. With fewer than 3 answered times for a
  question, the bar is 8 s.
- Rushing: the last 40% of questions (by position) against the rest. Flagged when mean time
  per question falls below half AND accuracy falls by 25 points or more.
- Skips and answer changes.
- Predicted JEE Main Physics score range: per-chapter accuracy as Beta(1 + correct, 1 + wrong),
  shrunk toward the class mean; untested chapters use the student's overall accuracy. 2,000
  simulated 25-question papers with chapter counts drawn from the blueprint; 10th-90th percentile.

Per paper (analyze_class -> ClassMetrics):
- Chapter x student accuracy grid, class average, the chapter to re-teach (highest class marks
  lost x weight), and the students flagged for guessing or rushing.

- Question style (theory / calculation / numerical) and marks lost per style.
- Per question: share of the class that got it right, the most common wrong answer, and
  whether it is a shared misunderstanding.
- Score distribution, and one student's rank and chapter accuracy against the class
  (compare_student).

Every number a report shows comes from here. Gemini never computes anything.
"""

import hashlib
import math
import random
import re
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from pydantic import BaseModel, Field

from telescore.core.models import Attempt, Blueprint, Marks, Paper, Question, QuestionType, Response
from telescore.core.syllabus import unit_name, unit_order

# Rapid guessing
RAPID_FLOOR_SECONDS = 5.0
RAPID_MEDIAN_SHARE = 0.30
RAPID_FIXED_SECONDS = 8.0
RAPID_MIN_TIMES = 3  # answered times needed on a question before the median rule is used
RAPID_CAP_SECONDS = 15.0  # an answer slower than this is never a fast guess, whatever the class did
GUESSER_SHARE = 0.25  # a student is flagged when at least this share of the paper is rapid guesses

# Rushing
RUSH_TAIL_SHARE = 0.40
RUSH_TIME_RATIO = 0.5
RUSH_ACCURACY_DROP_POINTS = 25

# Many skips: at least this many, and at least this share of the paper
MANY_SKIPS_MIN = 2
MANY_SKIPS_SHARE = 0.30

# Heaviest blueprint chapters not in the paper, suggested as next steps
NEXT_CHAPTERS = 3
MAX_ACTIONS = 3  # actions shown in a student report

# Score prediction
SIM_PAPERS = 2000
PRIOR_STRENGTH = 4.0  # how many pseudo-questions at the class mean each chapter estimate starts with
RANGE_LOW_PERCENTILE = 10
RANGE_HIGH_PERCENTILE = 90

# Question style. The bank has no per-question style tag, so it is derived: a numerical-answer
# question is "numerical"; an MCQ that asks about statements, assertions or what is true or
# false is "theory"; every other MCQ is "calculation".
THEORY_WORDS = re.compile(r"\b(statements?|assertion|true|false|incorrect|not correct|correct statements?)\b", re.IGNORECASE)

# A wrong answer chosen by at least this many students, and by more than half of the wrong
# answers, is a shared misunderstanding.
SHARED_MISTAKE_MIN_STUDENTS = 2

SCORE_BINS_MAX = 6  # at most this many bars in the score distribution
SCORE_BIN_MIN_WIDTH = 4  # one right answer is worth 4 marks

NUM_ABS_TOLERANCE = 1e-6  # "2" and "2.0" are the same numerical answer


# --------------------------------------------------------------------------- helpers


def percent(part: float, whole: float) -> int:
    """Whole-number percentage, rounding halves up. 0 when whole is 0."""
    return math.floor(100 * part / whole + 0.5) if whole else 0


def seconds(ms: int) -> float:
    """Milliseconds to seconds, 1 decimal place."""
    return round(ms / 1000, 1)


def marks_for(blueprint: Blueprint, question_type: QuestionType) -> Marks:
    """Marking for a question type, from the blueprint's paper format. Raises ValueError if absent."""
    for section in blueprint.paper_format.sections:
        if section.type is question_type:
            return section.marks
    raise ValueError(f"paper format has no section for {question_type.value}")


def chapter_name(blueprint: Blueprint, unit_id: str) -> str:
    """The chapter's display name: the blueprint's, else the syllabus name."""
    chapter = blueprint.chapter(unit_id)
    return chapter.name if chapter else unit_name(unit_id)


def is_correct(question: Question, answer: str | None) -> bool:
    """True if the answer matches the key. NUM answers compare as numbers ("2" equals "2.0")."""
    if answer is None:
        return False
    if question.type is QuestionType.MCQ:
        return answer.strip() == question.answer
    try:
        return math.isclose(float(answer), float(question.answer), abs_tol=NUM_ABS_TOLERANCE)
    except ValueError:
        return False


class QuestionStyle(str, Enum):
    """How a question is asked. Order is the order shown to users."""

    THEORY = "theory"
    CALCULATION = "calculation"
    NUMERICAL = "numerical"


def question_style(question: Question) -> QuestionStyle:
    """The style of a question (see THEORY_WORDS for the rule)."""
    if question.type is QuestionType.NUM:
        return QuestionStyle.NUMERICAL
    return QuestionStyle.THEORY if THEORY_WORDS.search(question.text) else QuestionStyle.CALCULATION


def wrong_answer_key(question_type: QuestionType, answer: str) -> str:
    """Answers that mean the same thing share a key: "2" and "2.0" for a numerical question."""
    answer = answer.strip()
    if question_type is QuestionType.NUM:
        try:
            return f"{float(answer):g}"
        except ValueError:
            return answer.lower()
    return answer


def _seed_for(text: str) -> int:
    """Stable seed from a string, so the same attempt always gives the same predicted range."""
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


# --------------------------------------------------------------------------- inputs


@dataclass(frozen=True)
class Submission:
    """One submitted attempt and its responses, keyed by question id."""

    attempt: Attempt
    responses: Mapping[str, Response]

    @classmethod
    def of(cls, attempt: Attempt, responses: Sequence[Response]) -> "Submission":
        """Build from an attempt and its stored responses."""
        return cls(attempt=attempt, responses={r.question_id: r for r in responses})

    def answer(self, question_id: str) -> str | None:
        """The student's answer, or None if skipped or never opened."""
        response = self.responses.get(question_id)
        return response.answer if response else None

    def time_ms(self, question_id: str) -> int:
        """Time spent on a question (0 if never opened)."""
        response = self.responses.get(question_id)
        return response.time_ms if response else 0


# --------------------------------------------------------------------------- output models


class Outcome(str, Enum):
    """What happened on one question."""

    CORRECT = "correct"
    WRONG = "wrong"
    SKIPPED = "skipped"


class QuestionResult(BaseModel):
    """One question in one attempt."""

    position: int
    question_id: str
    unit_id: str
    chapter: str
    topic: str
    type: QuestionType
    style: QuestionStyle = QuestionStyle.CALCULATION
    answer: str | None
    correct_answer: str
    outcome: Outcome
    marks: int
    marks_lost: int
    time_s: float
    answer_changes: int
    rapid_guess: bool
    rapid_threshold_s: float


class ChapterResult(BaseModel):
    """One chapter's totals in one attempt."""

    unit_id: str
    chapter: str
    questions: int
    correct: int
    wrong: int
    skipped: int
    marks: int
    marks_lost: int
    accuracy_percent: int = Field(description="correct / questions")


class TopicResult(BaseModel):
    """One topic's totals in one attempt."""

    unit_id: str
    chapter: str
    topic: str
    questions: int
    correct: int
    wrong: int
    skipped: int
    marks_lost: int


class FixFirst(BaseModel):
    """A chapter worth fixing: marks lost here, weighted by how much of the next paper it is."""

    unit_id: str
    chapter: str
    marks_lost: int
    share_of_next_paper_percent: float = Field(description="blueprint weight x 100, 1 decimal")
    expected_questions_next_paper: float
    priority: float = Field(description="marks_lost x blueprint weight")


class Guessing(BaseModel):
    """Answers given too fast to have been worked out."""

    rapid_guesses: int
    rapid_guesses_wrong: int
    flag_at: int = Field(description="rapid guesses needed to flag the student")
    flagged: bool
    rule: str = Field(description="median: per-question bar from class times; fixed: 8 s bar")


class Rushing(BaseModel):
    """Whether the end of the paper was rushed."""

    checked: bool = Field(description="False when the paper is too short to split")
    flagged: bool
    last_questions: int
    early_mean_time_s: float
    last_mean_time_s: float
    early_accuracy_percent: int
    last_accuracy_percent: int


class PredictedRange(BaseModel):
    """A rough JEE Main Physics score range from simulated papers."""

    low: int
    high: int
    median: int
    max_score: int
    low_percentile: int = RANGE_LOW_PERCENTILE
    high_percentile: int = RANGE_HIGH_PERCENTILE
    simulated_papers: int
    questions_per_paper: int


class LossCause(str, Enum):
    """Why marks were lost. Each lost mark is given exactly one cause, so actions never double count."""

    GUESSING = "guessing"  # fast wrong answers (only when the student is flagged for guessing)
    RUSHING = "rushing"  # marks lost in the rushed last part (only when flagged for rushing)
    SKIPS = "skips"  # blank questions (only when there were many)
    TOPIC = "topic"  # two or more lost questions in the same topic
    CHAPTER = "chapter"  # the rest, per chapter


class Recoverable(BaseModel):
    """Marks one action would win back on this test. The report's actions are the top 3 of these."""

    cause: LossCause
    marks: int = Field(description="Marks lost to this cause on this test")
    questions: list[int] = Field(description="Positions of the questions involved")
    unit_id: str | None = None
    chapter: str | None = None
    topic: str | None = None
    share_of_next_paper_percent: float | None = None


class NextChapter(BaseModel):
    """A heavy chapter of the next paper that this test did not cover."""

    unit_id: str
    chapter: str
    share_of_next_paper_percent: float


class StyleLoss(BaseModel):
    """Marks lost on one question style. For a class, marks_lost sums every student; questions counts the paper."""

    style: QuestionStyle
    questions: int
    marks_lost: int


class StudentMetrics(BaseModel):
    """Everything the Analyzer knows about one attempt."""

    attempt_id: str
    paper_id: str
    questions: int
    answered: int
    correct: int
    wrong: int
    skipped: int
    score: int
    max_score: int
    accuracy_percent: int = Field(description="correct / questions")
    marks_lost: int
    total_time_s: float
    mean_time_s: float
    answer_changes: int
    questions_changed: int
    many_skips: bool = Field(description=f"at least {MANY_SKIPS_MIN} and {int(MANY_SKIPS_SHARE * 100)}% of questions blank")
    marks_lost_fast_wrong: int = Field(description="Marks lost on fast wrong answers (5 each)")
    marks_lost_rushing: int = Field(description="Marks lost in the rushed last part, if flagged (else 0)")
    marks_lost_skips: int = Field(description="Marks lost on blank questions (4 each)")
    recoverable: list[Recoverable] = Field(description="Most marks first; each lost mark appears once")
    next_chapters: list[NextChapter]
    chapters: list[ChapterResult] = Field(description="Most marks lost first")
    topics: list[TopicResult]
    fix_first: list[FixFirst]
    guessing: Guessing
    rushing: Rushing
    predicted: PredictedRange | None
    question_results: list[QuestionResult]
    style_losses: list[StyleLoss] = Field(default_factory=list, description="Styles present in the paper, in fixed order")



class GridCell(BaseModel):
    """One student's result on one chapter. accuracy_percent is None when the chapter had no question."""

    correct: int
    questions: int
    accuracy_percent: int | None


class ClassChapter(BaseModel):
    """One chapter across the class."""

    unit_id: str
    chapter: str
    questions_in_paper: int
    class_accuracy_percent: int
    marks_lost_total: int
    share_of_next_paper_percent: float
    priority: float
    cells: list[GridCell] = Field(description="One per student, same order as ClassMetrics.students")


class ClassStudent(BaseModel):
    """One student's summary row. nickname is for the teacher's screen only, never for a model."""

    number: int = Field(description="1-based, in submission order")
    label: str = Field(description='"Student 1", used in reports instead of the nickname')
    attempt_id: str
    nickname: str
    score: int
    correct: int
    wrong: int
    skipped: int
    accuracy_percent: int
    rapid_guesses: int
    rapid_guesses_wrong: int
    marks_lost_fast_wrong: int
    marks_lost_rushing: int
    guessing_flagged: bool
    rushing_flagged: bool


class Reteach(BaseModel):
    """The chapter the class lost most marks on, weighted by its share of the next paper."""

    unit_id: str
    chapter: str
    marks_lost_total: int
    class_accuracy_percent: int
    lowest_accuracy: bool = Field(default=True, description="True if no other chapter has a lower class % right")
    share_of_next_paper_percent: float


class HardestQuestion(BaseModel):
    """The question most students got wrong (ties: most marks lost, then earliest)."""

    position: int
    question_id: str
    unit_id: str
    chapter: str
    topic: str
    wrong: int
    skipped: int
    marks_lost_total: int


class QuestionStat(BaseModel):
    """How the class did on one question."""

    position: int
    question_id: str
    chapter: str = ""
    topic: str = ""
    type: QuestionType
    right: int
    wrong: int
    skipped: int
    right_percent: int
    common_wrong: str | None = Field(description='Most chosen wrong answer: an option number "1"-"4" or a value; None if nobody was wrong')
    common_wrong_count: int
    shared_mistake: bool = Field(description="Several students made the same mistake: a shared misunderstanding")


class ScoreBin(BaseModel):
    """Students whose score is from `low` to `high` marks, both included."""

    low: int
    high: int
    students: int


class ClassMetrics(BaseModel):
    """Everything the Analyzer knows about one paper's submissions."""

    paper_id: str
    submissions: int
    questions: int
    max_score: int
    mean_score: float
    highest_score: int
    lowest_score: int
    class_accuracy_percent: int
    marks_lost_guessing_total: int = Field(description="Fast wrong answers of flagged guessers")
    marks_lost_rushing_total: int = Field(description="Rushed last parts of flagged rushers")
    hardest_question: HardestQuestion | None
    next_chapters: list[NextChapter]
    chapters: list[ClassChapter] = Field(description="Highest priority first")
    students: list[ClassStudent]
    reteach: Reteach | None
    guessers: list[str] = Field(description="Labels of students flagged for rapid guessing")
    rushers: list[str] = Field(description="Labels of students flagged for rushing")
    style_losses: list[StyleLoss] = Field(default_factory=list)
    question_stats: list[QuestionStat] = Field(default_factory=list, description="One per question, in paper order")
    score_distribution: list[ScoreBin] = Field(default_factory=list)



# --------------------------------------------------------------------------- rules


def rapid_thresholds(paper: Paper, submissions: Sequence[Submission]) -> dict[str, tuple[float, str]]:
    """Per question: (seconds below which an answer counts as a rapid guess, rule used).

    The median uses the times of every submission that answered the question.
    """
    thresholds: dict[str, tuple[float, str]] = {}
    for qid in paper.question_ids:
        times = [s.time_ms(qid) / 1000 for s in submissions if s.answer(qid) is not None]
        if len(times) < RAPID_MIN_TIMES:
            thresholds[qid] = (RAPID_FIXED_SECONDS, "fixed")
        else:
            bar = min(RAPID_CAP_SECONDS, max(RAPID_FLOOR_SECONDS, RAPID_MEDIAN_SHARE * statistics.median(times)))
            thresholds[qid] = (round(bar, 1), "median")
    return thresholds


def guesser_flag_at(questions: int) -> int:
    """Rapid guesses needed to flag a student: 25% of the paper, at least 1."""
    return max(1, math.ceil(GUESSER_SHARE * questions))


def check_rushing(results: Sequence[QuestionResult]) -> Rushing:
    """Compare the last 40% of questions (by position) with the rest."""
    ordered = sorted(results, key=lambda r: r.position)
    tail = max(1, math.floor(RUSH_TAIL_SHARE * len(ordered) + 0.5))
    early, last = ordered[:-tail], ordered[-tail:]
    if not early:
        return Rushing(
            checked=False, flagged=False, last_questions=len(last), early_mean_time_s=0.0,
            last_mean_time_s=0.0, early_accuracy_percent=0, last_accuracy_percent=0,
        )  # fmt: skip
    early_time = sum(r.time_s for r in early) / len(early)
    last_time = sum(r.time_s for r in last) / len(last)
    early_acc = percent(sum(r.outcome is Outcome.CORRECT for r in early), len(early))
    last_acc = percent(sum(r.outcome is Outcome.CORRECT for r in last), len(last))
    flagged = (
        early_time > 0
        and last_time < RUSH_TIME_RATIO * early_time
        and early_acc - last_acc >= RUSH_ACCURACY_DROP_POINTS
    )
    return Rushing(
        checked=True,
        flagged=flagged,
        last_questions=len(last),
        early_mean_time_s=round(early_time, 1),
        last_mean_time_s=round(last_time, 1),
        early_accuracy_percent=early_acc,
        last_accuracy_percent=last_acc,
    )


def score_questions(
    paper: Paper,
    submission: Submission,
    bank: Mapping[str, Question],
    blueprint: Blueprint,
    thresholds: Mapping[str, tuple[float, str]],
) -> list[QuestionResult]:
    """Mark every question in the paper for one submission. Unopened questions count as skipped."""
    results: list[QuestionResult] = []
    for position, qid in enumerate(paper.question_ids, start=1):
        question = bank[qid]
        marks = marks_for(blueprint, question.type)
        answer = submission.answer(qid)
        response = submission.responses.get(qid)
        if answer is None:
            outcome, got, lost = Outcome.SKIPPED, 0, marks.correct
        elif is_correct(question, answer):
            outcome, got, lost = Outcome.CORRECT, marks.correct, 0
        else:
            outcome, got, lost = Outcome.WRONG, marks.wrong, marks.correct - marks.wrong
        time_s = seconds(submission.time_ms(qid))
        threshold = thresholds[qid][0]
        results.append(
            QuestionResult(
                position=position,
                question_id=qid,
                unit_id=question.unit_id,
                chapter=chapter_name(blueprint, question.unit_id),
                topic=question.subtopic,
                type=question.type,
                style=question_style(question),
                answer=answer,
                correct_answer=question.answer,
                outcome=outcome,
                marks=got,
                marks_lost=lost,
                time_s=time_s,
                answer_changes=response.answer_changes if response else 0,
                rapid_guess=answer is not None and time_s < threshold,
                rapid_threshold_s=threshold,
            )
        )
    return results


def style_losses(results: Sequence[QuestionResult]) -> list[StyleLoss]:
    """Marks lost per question style, for the styles that appear, in the fixed style order."""
    return [
        StyleLoss(
            style=style,
            questions=sum(r.style is style for r in results),
            marks_lost=sum(r.marks_lost for r in results if r.style is style),
        )
        for style in QuestionStyle
        if any(r.style is style for r in results)
    ]


def chapter_results(results: Sequence[QuestionResult]) -> list[ChapterResult]:
    """Totals per chapter, most marks lost first (ties in syllabus order)."""
    by_unit: dict[str, list[QuestionResult]] = {}
    for r in results:
        by_unit.setdefault(r.unit_id, []).append(r)
    chapters = [
        ChapterResult(
            unit_id=unit_id,
            chapter=rs[0].chapter,
            questions=len(rs),
            correct=sum(r.outcome is Outcome.CORRECT for r in rs),
            wrong=sum(r.outcome is Outcome.WRONG for r in rs),
            skipped=sum(r.outcome is Outcome.SKIPPED for r in rs),
            marks=sum(r.marks for r in rs),
            marks_lost=sum(r.marks_lost for r in rs),
            accuracy_percent=percent(sum(r.outcome is Outcome.CORRECT for r in rs), len(rs)),
        )
        for unit_id, rs in by_unit.items()
    ]
    return sorted(chapters, key=lambda c: (-c.marks_lost, unit_order(c.unit_id)))


def topic_results(results: Sequence[QuestionResult]) -> list[TopicResult]:
    """Totals per (chapter, topic), most marks lost first."""
    by_topic: dict[tuple[str, str], list[QuestionResult]] = {}
    for r in results:
        by_topic.setdefault((r.unit_id, r.topic), []).append(r)
    topics = [
        TopicResult(
            unit_id=unit_id,
            chapter=rs[0].chapter,
            topic=topic,
            questions=len(rs),
            correct=sum(r.outcome is Outcome.CORRECT for r in rs),
            wrong=sum(r.outcome is Outcome.WRONG for r in rs),
            skipped=sum(r.outcome is Outcome.SKIPPED for r in rs),
            marks_lost=sum(r.marks_lost for r in rs),
        )
        for (unit_id, topic), rs in by_topic.items()
    ]
    return sorted(topics, key=lambda t: (-t.marks_lost, unit_order(t.unit_id), t.topic))


def _weight(blueprint: Blueprint, unit_id: str) -> float:
    """The chapter's blueprint weight (0 if the blueprint has no such chapter)."""
    chapter = blueprint.chapter(unit_id)
    return chapter.weight if chapter else 0.0


def fix_first(chapters: Sequence[ChapterResult], blueprint: Blueprint) -> list[FixFirst]:
    """Chapters with marks lost, ordered by marks lost x blueprint weight."""
    items = []
    for c in chapters:
        if c.marks_lost <= 0:
            continue
        forecast = blueprint.chapter(c.unit_id)
        weight = forecast.weight if forecast else 0.0
        items.append(
            FixFirst(
                unit_id=c.unit_id,
                chapter=c.chapter,
                marks_lost=c.marks_lost,
                share_of_next_paper_percent=round(100 * weight, 1),
                expected_questions_next_paper=round(forecast.expected_questions, 1) if forecast else 0.0,
                priority=round(c.marks_lost * weight, 3),
            )
        )
    return sorted(items, key=lambda f: (-f.priority, -f.marks_lost, unit_order(f.unit_id)))


def many_skips(skipped: int, questions: int) -> bool:
    """True if blanks are a pattern worth an action of their own."""
    return skipped >= MANY_SKIPS_MIN and skipped >= MANY_SKIPS_SHARE * questions


def loss_cause(r: QuestionResult, guessing: bool, rush_from: int | None, skips: bool) -> LossCause | None:
    """The single cause a lost question is counted under, or None if nothing was lost.

    Order: fast wrong answer (if flagged for guessing), then the rushed last part (if flagged),
    then blanks (if many), else the question's topic or chapter.
    """
    if r.marks_lost <= 0:
        return None
    if guessing and r.rapid_guess and r.outcome is Outcome.WRONG:
        return LossCause.GUESSING
    if rush_from is not None and r.position >= rush_from:
        return LossCause.RUSHING
    if skips and r.outcome is Outcome.SKIPPED:
        return LossCause.SKIPS
    return LossCause.CHAPTER


def recoverable_marks(
    results: Sequence[QuestionResult], guessing: bool, rushing: Rushing, skips: bool, blueprint: Blueprint
) -> list[Recoverable]:
    """Group every lost mark under one action, most marks first (ties: heavier chapter, syllabus order).

    Within a chapter, two or more lost questions in the same topic become a topic action.
    """
    rush_from = len(results) - rushing.last_questions + 1 if rushing.flagged else None
    grouped: dict[LossCause, list[QuestionResult]] = {}
    for r in results:
        cause = loss_cause(r, guessing, rush_from, skips)
        if cause is not None:
            grouped.setdefault(cause, []).append(r)

    items = [
        Recoverable(cause=cause, marks=sum(r.marks_lost for r in rs), questions=[r.position for r in rs])
        for cause, rs in grouped.items()
        if cause is not LossCause.CHAPTER
    ]
    by_unit: dict[str, list[QuestionResult]] = {}
    for r in grouped.get(LossCause.CHAPTER, []):
        by_unit.setdefault(r.unit_id, []).append(r)
    for unit_id, rs in by_unit.items():
        share = round(100 * _weight(blueprint, unit_id), 1)
        topics: dict[str, list[QuestionResult]] = {}
        for r in rs:
            topics.setdefault(r.topic, []).append(r)
        topic, in_topic = max(topics.items(), key=lambda kv: (len(kv[1]), sum(r.marks_lost for r in kv[1])))
        groups = [(LossCause.TOPIC, in_topic), (LossCause.CHAPTER, [r for r in rs if r.topic != topic])]
        if len(in_topic) < 2:
            groups = [(LossCause.CHAPTER, rs)]
        for cause, members in groups:
            if not members:
                continue
            items.append(
                Recoverable(
                    cause=cause,
                    marks=sum(r.marks_lost for r in members),
                    questions=[r.position for r in members],
                    unit_id=unit_id,
                    chapter=members[0].chapter,
                    topic=members[0].topic,
                    share_of_next_paper_percent=share,
                )
            )
    def order(i: Recoverable) -> tuple[int, float, int]:
        return (-i.marks, -(i.share_of_next_paper_percent or 0), unit_order(i.unit_id) if i.unit_id else -1)

    items.sort(key=order)
    return _with_fix_first_chapter(items, results, blueprint, order)


def _with_fix_first_chapter(
    items: list[Recoverable], results: Sequence[QuestionResult], blueprint: Blueprint, order: Callable[[Recoverable], tuple],
) -> list[Recoverable]:
    """Make sure the top 3 actions include the chapter that "Fix first" puts on top.

    The report shows Fix first and 3 actions side by side, so they must agree. If the top
    Fix-first chapter has no action in the top 3, its own action (the chapter or topic one)
    takes the last place. If all its lost marks were already counted under guessing, rushing or
    blanks, an action is built from its lost questions; those marks then count twice, which is
    the one place where the "each mark once" rule gives way to the priority.
    """
    ranked = fix_first(chapter_results(results), blueprint)
    if not ranked:
        return items
    top = ranked[0]
    head, tail = items[:MAX_ACTIONS], items[MAX_ACTIONS:]
    is_top = lambda i: i.unit_id == top.unit_id and i.cause in (LossCause.TOPIC, LossCause.CHAPTER)  # noqa: E731
    if any(is_top(i) for i in head):
        return items
    own = next((i for i in tail if is_top(i)), None)
    if own is not None:
        tail.remove(own)
    else:
        lost = [r for r in results if r.unit_id == top.unit_id and r.marks_lost > 0]
        topics: dict[str, list[QuestionResult]] = {}
        for r in lost:
            topics.setdefault(r.topic, []).append(r)
        topic, in_topic = max(topics.items(), key=lambda kv: (len(kv[1]), sum(r.marks_lost for r in kv[1])))
        members = in_topic if len(in_topic) >= 2 else lost
        own = Recoverable(
            cause=LossCause.TOPIC if len(in_topic) >= 2 else LossCause.CHAPTER,
            marks=sum(r.marks_lost for r in members),
            questions=[r.position for r in members],
            unit_id=top.unit_id,
            chapter=top.chapter,
            topic=members[0].topic,
            share_of_next_paper_percent=top.share_of_next_paper_percent,
        )
    head = sorted([*head[: MAX_ACTIONS - 1], own], key=order)
    return [*head, *tail]


def next_chapters(paper_units: set[str], blueprint: Blueprint, count: int = NEXT_CHAPTERS) -> list[NextChapter]:
    """The heaviest blueprint chapters that the paper did not test."""
    untested = [c for c in blueprint.chapters if c.unit_id not in paper_units]
    untested.sort(key=lambda c: (-c.weight, unit_order(c.unit_id)))
    return [
        NextChapter(unit_id=c.unit_id, chapter=c.name, share_of_next_paper_percent=round(100 * c.weight, 1))
        for c in untested[:count]
    ]


# --------------------------------------------------------------------------- prediction


def _rate(correct: int, wrong: int) -> float:
    """Laplace-smoothed accuracy on answered questions."""
    return (correct + 1) / (correct + wrong + 2)


def chapter_beta(
    correct: int, wrong: int, class_mean: float, strength: float = PRIOR_STRENGTH
) -> tuple[float, float]:
    """Beta(1 + correct, 1 + wrong), shrunk toward class_mean by `strength` pseudo-questions."""
    return 1 + correct + strength * class_mean, 1 + wrong + strength * (1 - class_mean)


def predict_score_range(
    student: Sequence[QuestionResult],
    class_results: Sequence[Sequence[QuestionResult]],
    blueprint: Blueprint,
    rng: random.Random,
    papers: int = SIM_PAPERS,
) -> PredictedRange:
    """Simulate full papers from the blueprint and the student's chapter accuracy.

    - Tested chapter: Beta(1 + correct, 1 + wrong) plus PRIOR_STRENGTH pseudo-questions at the
      class mean for that chapter (the class's overall mean if the class answered none there).
    - Untested chapter: the student's overall correct/wrong, shrunk toward the class overall mean.
    - Each simulated paper draws its chapter counts from the blueprint weights, one accuracy per
      chapter from its Beta, and answers each question with the student's attempt rate
      (answered / questions, smoothed), so a student who skips also skips in the simulation.
    """
    def counts(rs: Sequence[QuestionResult], unit_id: str | None = None) -> tuple[int, int]:
        picked = [r for r in rs if unit_id is None or r.unit_id == unit_id]
        return sum(r.outcome is Outcome.CORRECT for r in picked), sum(r.outcome is Outcome.WRONG for r in picked)

    everyone = [r for rs in class_results for r in rs]
    class_c, class_w = counts(everyone)
    class_overall = _rate(class_c, class_w)
    own_c, own_w = counts(student)
    answered = own_c + own_w
    attempt_rate = (answered + 1) / (len(student) + 2)

    betas: dict[str, tuple[float, float]] = {}
    for chapter in blueprint.chapters:
        c, w = counts(student, chapter.unit_id)
        if c + w > 0:
            cc, cw = counts(everyone, chapter.unit_id)
            mean = _rate(cc, cw) if cc + cw > 0 else class_overall
            betas[chapter.unit_id] = chapter_beta(c, w, mean)
        else:
            betas[chapter.unit_id] = chapter_beta(own_c, own_w, class_overall)

    slots = [s.marks for s in blueprint.paper_format.sections for _ in range(s.count)]
    unit_ids = [c.unit_id for c in blueprint.chapters]
    weights = [c.weight for c in blueprint.chapters]
    scores: list[int] = []
    for _ in range(papers):
        units = rng.choices(unit_ids, weights=weights, k=len(slots))
        accuracy = {u: rng.betavariate(*betas[u]) for u in set(units)}
        total = 0
        for unit_id, marks in zip(units, slots):
            if rng.random() < attempt_rate:
                total += marks.correct if rng.random() < accuracy[unit_id] else marks.wrong
        scores.append(total)
    scores.sort()

    def pct(p: int) -> int:
        return scores[round(p / 100 * (len(scores) - 1))]

    return PredictedRange(
        low=pct(RANGE_LOW_PERCENTILE),
        high=pct(RANGE_HIGH_PERCENTILE),
        median=pct(50),
        max_score=sum(m.correct for m in slots),
        simulated_papers=papers,
        questions_per_paper=len(slots),
    )


# --------------------------------------------------------------------------- entry points


def analyze_attempt(
    paper: Paper,
    submission: Submission,
    all_submissions: Sequence[Submission],
    bank: Mapping[str, Question],
    blueprint: Blueprint,
    predict: bool = True,
) -> StudentMetrics:
    """All metrics for one attempt.

    Args:
        paper: the paper attempted.
        submission: the attempt to analyse.
        all_submissions: every submission on the paper (used for median times and class means);
            the attempt itself is added if missing.
        bank: questions by id.
        blueprint: for marking, weights and the simulation.
        predict: run the score simulation (the class view skips it).
    """
    everyone = list(all_submissions)
    if all(s.attempt.attempt_id != submission.attempt.attempt_id for s in everyone):
        everyone.append(submission)
    thresholds = rapid_thresholds(paper, everyone)
    results = score_questions(paper, submission, bank, blueprint, thresholds)
    chapters = chapter_results(results)
    n = len(results)
    rapid = [r for r in results if r.rapid_guess]
    flag_at = guesser_flag_at(n)
    rules = {rule for _, rule in thresholds.values()}

    predicted = None
    if predict:
        class_results = [
            score_questions(paper, s, bank, blueprint, thresholds) for s in everyone
        ]
        rng = random.Random(_seed_for(submission.attempt.attempt_id))
        predicted = predict_score_range(results, class_results, blueprint, rng)

    correct = sum(r.outcome is Outcome.CORRECT for r in results)
    wrong = sum(r.outcome is Outcome.WRONG for r in results)
    skipped = n - correct - wrong
    guessing_flagged = len(rapid) >= flag_at
    rushing = check_rushing(results)
    skips = many_skips(skipped, n)
    recoverable = recoverable_marks(results, guessing_flagged, rushing, skips, blueprint)
    lost_to = {cause: sum(i.marks for i in recoverable if i.cause is cause) for cause in LossCause}
    total_time = round(sum(r.time_s for r in results), 1)
    return StudentMetrics(
        attempt_id=submission.attempt.attempt_id,
        paper_id=paper.paper_id,
        questions=n,
        answered=correct + wrong,
        correct=correct,
        wrong=wrong,
        skipped=skipped,
        score=sum(r.marks for r in results),
        max_score=sum(marks_for(blueprint, bank[q].type).correct for q in paper.question_ids),
        accuracy_percent=percent(correct, n),
        marks_lost=sum(r.marks_lost for r in results),
        total_time_s=total_time,
        mean_time_s=round(total_time / n, 1) if n else 0.0,
        answer_changes=sum(r.answer_changes for r in results),
        questions_changed=sum(r.answer_changes > 0 for r in results),
        many_skips=skips,
        marks_lost_fast_wrong=sum(r.marks_lost for r in rapid if r.outcome is Outcome.WRONG),
        marks_lost_rushing=lost_to[LossCause.RUSHING],
        marks_lost_skips=sum(r.marks_lost for r in results if r.outcome is Outcome.SKIPPED),
        recoverable=recoverable,
        next_chapters=next_chapters({r.unit_id for r in results}, blueprint),
        chapters=chapters,
        topics=topic_results(results),
        fix_first=fix_first(chapters, blueprint),
        guessing=Guessing(
            rapid_guesses=len(rapid),
            rapid_guesses_wrong=sum(r.outcome is Outcome.WRONG for r in rapid),
            flag_at=flag_at,
            flagged=guessing_flagged,
            rule="median" if rules == {"median"} else "fixed" if rules == {"fixed"} else "mixed",
        ),
        rushing=rushing,
        predicted=predicted,
        question_results=results,
        style_losses=style_losses(results),
    )


def hardest_question(metrics: Sequence[StudentMetrics]) -> HardestQuestion | None:
    """The question most students got wrong; None if nobody got anything wrong."""
    if not metrics:
        return None
    best: HardestQuestion | None = None
    for i, first in enumerate(metrics[0].question_results):
        per_student = [m.question_results[i] for m in metrics]
        candidate = HardestQuestion(
            position=first.position,
            question_id=first.question_id,
            unit_id=first.unit_id,
            chapter=first.chapter,
            topic=first.topic,
            wrong=sum(r.outcome is Outcome.WRONG for r in per_student),
            skipped=sum(r.outcome is Outcome.SKIPPED for r in per_student),
            marks_lost_total=sum(r.marks_lost for r in per_student),
        )
        if best is None or (candidate.wrong, candidate.marks_lost_total) > (best.wrong, best.marks_lost_total):
            best = candidate
    return best if best is not None and best.wrong > 0 else None


def question_stats(metrics: Sequence[StudentMetrics]) -> list[QuestionStat]:
    """Per question: right/wrong/skipped counts, percent right, and the most common wrong answer."""
    if not metrics:
        return []
    stats: list[QuestionStat] = []
    for i, first in enumerate(metrics[0].question_results):
        rs = [m.question_results[i] for m in metrics]
        right = sum(r.outcome is Outcome.CORRECT for r in rs)
        wrong_answers = [wrong_answer_key(r.type, r.answer) for r in rs if r.outcome is Outcome.WRONG and r.answer is not None]
        common, count = (None, 0)
        if wrong_answers:
            tally = {a: wrong_answers.count(a) for a in dict.fromkeys(wrong_answers)}
            common, count = max(tally.items(), key=lambda kv: kv[1])  # ties: the one chosen first
        stats.append(
            QuestionStat(
                position=first.position,
                question_id=first.question_id,
                chapter=first.chapter,
                topic=first.topic,
                type=first.type,
                right=right,
                wrong=len(wrong_answers),
                skipped=sum(r.outcome is Outcome.SKIPPED for r in rs),
                right_percent=percent(right, len(rs)),
                common_wrong=common,
                common_wrong_count=count,
                shared_mistake=count >= SHARED_MISTAKE_MIN_STUDENTS and 2 * count > len(wrong_answers),
            )
        )
    return stats


def score_distribution(scores: Sequence[int], max_score: int | None = None) -> list[ScoreBin]:
    """Students per score band. Bands are equal width (a multiple of 4 marks), at most 6 of them.

    With `max_score`, the last band ends there, because no one can score more ("20 to 20", not "20 to 23").
    """
    if not scores:
        return []
    low, high = min(scores), max(scores)
    width = SCORE_BIN_MIN_WIDTH * math.ceil(math.ceil((high - low + 1) / SCORE_BINS_MAX) / SCORE_BIN_MIN_WIDTH)
    start = (low // width) * width
    bins = []
    for b in range(start, high + 1, width):
        bins.append(ScoreBin(low=b, high=min(b + width - 1, max_score) if max_score is not None else b + width - 1, students=sum(b <= x < b + width for x in scores)))
    return bins


def _class_style_losses(metrics: Sequence[StudentMetrics]) -> list[StyleLoss]:
    """Per style: questions in the paper and the marks every student lost on them."""
    if not metrics:
        return []
    return [
        StyleLoss(style=item.style, questions=item.questions, marks_lost=sum(m.style_losses[i].marks_lost for m in metrics))
        for i, item in enumerate(metrics[0].style_losses)
    ]


def analyze_class(
    paper: Paper,
    submissions: Sequence[Submission],
    bank: Mapping[str, Question],
    blueprint: Blueprint,
) -> ClassMetrics:
    """Class view of a paper: grid, averages, re-teach chapter, guessers and rushers.

    `submissions` should be in submission order; students are numbered in that order.
    """
    metrics = [analyze_attempt(paper, s, submissions, bank, blueprint, predict=False) for s in submissions]
    students = [
        ClassStudent(
            number=i,
            label=f"Student {i}",
            attempt_id=m.attempt_id,
            nickname=s.attempt.nickname,
            score=m.score,
            correct=m.correct,
            wrong=m.wrong,
            skipped=m.skipped,
            accuracy_percent=m.accuracy_percent,
            rapid_guesses=m.guessing.rapid_guesses,
            rapid_guesses_wrong=m.guessing.rapid_guesses_wrong,
            marks_lost_fast_wrong=m.marks_lost_fast_wrong,
            marks_lost_rushing=m.marks_lost_rushing,
            guessing_flagged=m.guessing.flagged and m.marks_lost_fast_wrong > 0,  # a flag that cost nothing is not worth a talk
            rushing_flagged=m.rushing.flagged and m.marks_lost_rushing > 0,  # a flag that cost nothing is not worth a talk
        )
        for i, (s, m) in enumerate(zip(submissions, metrics), start=1)
    ]

    unit_ids = sorted({bank[q].unit_id for q in paper.question_ids}, key=unit_order)
    chapters: list[ClassChapter] = []
    for unit_id in unit_ids:
        per_student = [next((c for c in m.chapters if c.unit_id == unit_id), None) for m in metrics]
        in_paper = sum(1 for q in paper.question_ids if bank[q].unit_id == unit_id)
        correct = sum(c.correct for c in per_student if c)
        asked = sum(c.questions for c in per_student if c)
        lost = sum(c.marks_lost for c in per_student if c)
        weight = _weight(blueprint, unit_id)
        chapters.append(
            ClassChapter(
                unit_id=unit_id,
                chapter=chapter_name(blueprint, unit_id),
                questions_in_paper=in_paper,
                class_accuracy_percent=percent(correct, asked),
                marks_lost_total=lost,
                share_of_next_paper_percent=round(100 * weight, 1),
                priority=round(lost * weight, 3),
                cells=[
                    GridCell(correct=c.correct, questions=c.questions, accuracy_percent=c.accuracy_percent)
                    if c
                    else GridCell(correct=0, questions=0, accuracy_percent=None)
                    for c in per_student
                ],
            )
        )
    chapters.sort(key=lambda c: (-c.priority, -c.marks_lost_total, unit_order(c.unit_id)))
    top = chapters[0] if chapters and metrics and chapters[0].marks_lost_total > 0 else None
    reteach = (
        Reteach(
            unit_id=top.unit_id,
            chapter=top.chapter,
            marks_lost_total=top.marks_lost_total,
            class_accuracy_percent=top.class_accuracy_percent,
            lowest_accuracy=top.class_accuracy_percent <= min(c.class_accuracy_percent for c in chapters),
            share_of_next_paper_percent=top.share_of_next_paper_percent,
        )
        if top
        else None
    )
    total_correct = sum(m.correct for m in metrics)
    total_asked = sum(m.questions for m in metrics)
    scores = [m.score for m in metrics]
    max_score = sum(marks_for(blueprint, bank[q].type).correct for q in paper.question_ids)
    return ClassMetrics(
        paper_id=paper.paper_id,
        submissions=len(metrics),
        questions=len(paper.question_ids),
        max_score=max_score,
        mean_score=round(sum(scores) / len(scores), 1) if scores else 0.0,
        highest_score=max(scores, default=0),
        lowest_score=min(scores, default=0),
        class_accuracy_percent=percent(total_correct, total_asked),
        marks_lost_guessing_total=sum(s.marks_lost_fast_wrong for s in students if s.guessing_flagged),
        marks_lost_rushing_total=sum(s.marks_lost_rushing for s in students),
        hardest_question=hardest_question(metrics),
        next_chapters=next_chapters({bank[q].unit_id for q in paper.question_ids}, blueprint),
        chapters=chapters,
        students=students,
        reteach=reteach,
        guessers=[s.label for s in students if s.guessing_flagged],
        rushers=[s.label for s in students if s.rushing_flagged],
        style_losses=_class_style_losses(metrics),
        question_stats=question_stats(metrics),
        score_distribution=score_distribution(scores, max_score),
    )


# --------------------------------------------------------------------------- one student against the class


class ChapterCompare(BaseModel):
    """One chapter: this student's accuracy and the class's, in percent."""

    unit_id: str
    chapter: str
    you_percent: int
    class_percent: int


class Comparison(BaseModel):
    """One student against the class that has submitted so far. Changes as more students submit."""

    class_size: int
    rank: int = Field(description="1 + the number of students with a higher score; ties share a rank")
    score: int
    class_mean_score: float
    max_score: int
    chapters: list[ChapterCompare]
    questions: list[QuestionStat] = Field(description="Class result per question, in paper order")


def compare_student(attempt_id: str, class_view: ClassMetrics) -> Comparison | None:
    """The student's rank, the class average and chapter accuracy against the class.

    Returns None when the student is not in the class view or is the only submission (nothing to
    compare against yet).
    """
    index = next((i for i, s in enumerate(class_view.students) if s.attempt_id == attempt_id), None)
    if index is None or class_view.submissions < 2:
        return None
    me = class_view.students[index]
    chapters = []
    for c in class_view.chapters:
        cell = c.cells[index]
        if cell.accuracy_percent is not None:
            chapters.append(
                ChapterCompare(unit_id=c.unit_id, chapter=c.chapter, you_percent=cell.accuracy_percent, class_percent=c.class_accuracy_percent)
            )
    chapters.sort(key=lambda c: unit_order(c.unit_id))
    return Comparison(
        class_size=class_view.submissions,
        rank=1 + sum(s.score > me.score for s in class_view.students),
        score=me.score,
        class_mean_score=class_view.mean_score,
        max_score=class_view.max_score,
        chapters=chapters,
        questions=class_view.question_stats,
    )
