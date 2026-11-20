"""Named facts: the only thing report writers (rules and Gemini) see.

A fact is a value from the Analyzer's metrics with a name and a plain meaning, e.g.
`marks_lost_fast_wrong = 20: "marks lost on answers given in a few seconds that were wrong"`.
Reports are written with {placeholders} such as {score}; code fills the values in.

Nothing is computed here: every number is copied from StudentMetrics or ClassMetrics.
This module only names values and turns lists into readable labels ("Questions 3 and 5").

Facts have a kind. An action is "specific" when it refers to a fact of kind chapter, topic,
question, behaviour or student (see engine.report_text.is_specific).
"""

from collections.abc import Sequence
from enum import Enum

from pydantic import BaseModel

from telescore.engine.analyzer import ClassMetrics, LossCause, StudentMetrics

MAX_ACTIONS = 3


class FactKind(str, Enum):
    """What a fact is about."""

    NUMBER = "number"  # a plain count or score
    CHAPTER = "chapter"
    TOPIC = "topic"
    QUESTION = "question"  # a question label such as "Question 3"
    BEHAVIOUR = "behaviour"  # how the student worked: speed, guessing, rushing, blanks
    STUDENT = "student"  # a student label such as "Student 2" (never a nickname)


ANCHOR_KINDS = frozenset({FactKind.CHAPTER, FactKind.TOPIC, FactKind.QUESTION, FactKind.BEHAVIOUR, FactKind.STUDENT})


class Fact(BaseModel):
    """One named value a report may use."""

    value: str | int | float
    meaning: str
    kind: FactKind = FactKind.NUMBER


Facts = dict[str, Fact]


def join_words(items: Sequence[str]) -> str:
    """["a"] -> "a"; ["a", "b"] -> "a and b"; ["a", "b", "c"] -> "a, b and c"."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def questions_label(positions: Sequence[int]) -> str:
    """[3] -> "Question 3"; [3, 5] -> "Questions 3 and 5"."""
    word = "Question" if len(positions) == 1 else "Questions"
    return f"{word} {join_words([str(p) for p in positions])}"


def count_label(n: int, singular: str, plural: str) -> str:
    """(1, "question", "questions") -> "1 question"; (2, ...) -> "2 questions"."""
    return f"{n} {singular if n == 1 else plural}"


def values(facts: Facts) -> dict[str, str | int | float]:
    """Placeholder name -> value, for filling and for storing with the report."""
    return {name: fact.value for name, fact in facts.items()}


# --------------------------------------------------------------------------- student


def student_facts(m: StudentMetrics) -> Facts:
    """Every fact a student report may use. Facts for behaviour that did not happen are left out."""
    f: Facts = {
        "score": Fact(value=m.score, meaning="marks scored on this test"),
        "max_score": Fact(value=m.max_score, meaning="highest possible marks on this test"),
        "questions": Fact(value=m.questions, meaning="questions in this test"),
        "correct": Fact(value=m.correct, meaning="questions answered right"),
        "wrong": Fact(value=m.wrong, meaning="questions answered wrong (each loses 5 marks against a right answer)"),
        "skipped": Fact(value=m.skipped, meaning="questions left blank (each loses 4 marks against a right answer)"),
        "marks_lost": Fact(value=m.marks_lost, meaning="all marks lost on this test"),
        "mean_time_s": Fact(value=m.mean_time_s, meaning="average seconds per question", kind=FactKind.BEHAVIOUR),
    }
    if m.predicted:
        f["range_low"] = Fact(value=m.predicted.low, meaning="low end of the rough full JEE Main Physics estimate")
        f["range_high"] = Fact(value=m.predicted.high, meaning="high end of the rough full JEE Main Physics estimate")
        f["range_max"] = Fact(value=m.predicted.max_score, meaning="marks in a full JEE Main Physics paper")
    if m.fix_first:
        top = m.fix_first[0]
        f["top_chapter"] = Fact(value=top.chapter, meaning="chapter to fix first (marks lost x weight in the real paper)", kind=FactKind.CHAPTER)
        f["top_chapter_marks_lost"] = Fact(value=top.marks_lost, meaning="marks lost in top_chapter")
        f["top_chapter_share_percent"] = Fact(value=top.share_of_next_paper_percent, meaning="percent of the real paper top_chapter is expected to be")
    if m.guessing.flagged:
        f["fast_answers"] = Fact(value=m.guessing.rapid_guesses, meaning="answers given in only a few seconds", kind=FactKind.BEHAVIOUR)
        f["fast_wrong"] = Fact(value=m.guessing.rapid_guesses_wrong, meaning="of those fast answers, how many were wrong", kind=FactKind.BEHAVIOUR)
        f["marks_lost_fast_wrong"] = Fact(value=m.marks_lost_fast_wrong, meaning="marks lost on fast wrong answers", kind=FactKind.BEHAVIOUR)
    if m.rushing.flagged:
        r = m.rushing
        f["rushing_last_label"] = Fact(
            value="last question" if r.last_questions == 1 else f"last {r.last_questions} questions",
            meaning="the rushed part at the end of the test", kind=FactKind.BEHAVIOUR,
        )  # fmt: skip
        f["rushing_time_before_s"] = Fact(value=r.early_mean_time_s, meaning="average seconds per question before the rushed part", kind=FactKind.BEHAVIOUR)
        f["rushing_time_after_s"] = Fact(value=r.last_mean_time_s, meaning="average seconds per question in the rushed part", kind=FactKind.BEHAVIOUR)
        f["rushing_accuracy_before_percent"] = Fact(value=r.early_accuracy_percent, meaning="percent right before the rushed part", kind=FactKind.BEHAVIOUR)
        f["rushing_accuracy_after_percent"] = Fact(value=r.last_accuracy_percent, meaning="percent right in the rushed part", kind=FactKind.BEHAVIOUR)
        f["marks_lost_rushing"] = Fact(value=m.marks_lost_rushing, meaning="marks lost in the rushed part", kind=FactKind.BEHAVIOUR)
    if m.many_skips:
        blanks = [q.position for q in m.question_results if q.outcome.value == "skipped"]
        f["skipped_questions"] = Fact(value=questions_label(blanks), meaning="the questions left blank", kind=FactKind.QUESTION)
        f["marks_lost_skips"] = Fact(value=m.marks_lost_skips, meaning="marks lost on blank questions", kind=FactKind.BEHAVIOUR)
    wrong_positions = [q.position for q in m.question_results if q.outcome.value == "wrong"]
    if wrong_positions:
        f["wrong_questions"] = Fact(value=questions_label(wrong_positions), meaning="the questions answered wrong", kind=FactKind.QUESTION)

    for i, item in enumerate(m.recoverable[:MAX_ACTIONS], start=1):
        f[f"action_{i}_marks"] = Fact(value=item.marks, meaning=f"marks action {i} would win back ({item.cause.value})")
        f[f"action_{i}_questions"] = Fact(value=questions_label(item.questions), meaning=f"questions behind action {i}", kind=FactKind.QUESTION)
        if item.cause in (LossCause.TOPIC, LossCause.CHAPTER):
            f[f"action_{i}_chapter"] = Fact(value=item.chapter or "", meaning=f"chapter of action {i}", kind=FactKind.CHAPTER)
            f[f"action_{i}_topic"] = Fact(value=item.topic or "", meaning=f"topic of action {i}", kind=FactKind.TOPIC)
            f[f"action_{i}_share_percent"] = Fact(
                value=item.share_of_next_paper_percent or 0.0, meaning=f"percent of the real paper the chapter of action {i} is expected to be",
            )  # fmt: skip
    for i, c in enumerate(m.next_chapters, start=1):
        f[f"next_{i}_chapter"] = Fact(value=c.chapter, meaning=f"heavy chapter of the real paper not in this test (number {i})", kind=FactKind.CHAPTER)
        f[f"next_{i}_share_percent"] = Fact(value=c.share_of_next_paper_percent, meaning=f"percent of the real paper next_{i}_chapter is expected to be")
    return f


# --------------------------------------------------------------------------- class


def class_facts(m: ClassMetrics) -> Facts:
    """Every fact a class report may use. Students appear only as labels ("Student 2")."""
    f: Facts = {
        "submissions": Fact(value=m.submissions, meaning="students who submitted"),
        "submissions_label": Fact(value=count_label(m.submissions, "student", "students"), meaning="students who submitted, as words"),
        "mean_score": Fact(value=m.mean_score, meaning="class average score"),
        "max_score": Fact(value=m.max_score, meaning="highest possible marks on this test"),
        "highest_score": Fact(value=m.highest_score, meaning="best score in the class"),
        "lowest_score": Fact(value=m.lowest_score, meaning="lowest score in the class"),
        "class_accuracy_percent": Fact(value=m.class_accuracy_percent, meaning="percent of all answers in the class that were right"),
    }
    if m.reteach:
        f["reteach_chapter"] = Fact(value=m.reteach.chapter, meaning="chapter to re-teach first", kind=FactKind.CHAPTER)
        f["reteach_marks_lost"] = Fact(value=m.reteach.marks_lost_total, meaning="marks the class lost in reteach_chapter")
        f["reteach_accuracy_percent"] = Fact(value=m.reteach.class_accuracy_percent, meaning="percent right in reteach_chapter")
        f["reteach_share_percent"] = Fact(value=m.reteach.share_of_next_paper_percent, meaning="percent of the real paper reteach_chapter is expected to be")
    if m.guessers:
        f["guessers"] = Fact(value=join_words(m.guessers), meaning="students flagged for fast guessing", kind=FactKind.STUDENT)
        f["marks_lost_guessing"] = Fact(value=m.marks_lost_guessing_total, meaning="marks those students lost on fast wrong answers", kind=FactKind.BEHAVIOUR)
    if m.rushers:
        f["rushers"] = Fact(value=join_words(m.rushers), meaning="students flagged for rushing the end", kind=FactKind.STUDENT)
        f["marks_lost_rushing"] = Fact(value=m.marks_lost_rushing_total, meaning="marks those students lost in their rushed last part", kind=FactKind.BEHAVIOUR)
    if m.hardest_question:
        h = m.hardest_question
        f["hardest_question"] = Fact(value=f"Question {h.position}", meaning="the question most students got wrong", kind=FactKind.QUESTION)
        f["hardest_question_wrong"] = Fact(value=count_label(h.wrong, "student", "students"), meaning="how many got hardest_question wrong, as words")
        f["hardest_question_topic"] = Fact(value=h.topic, meaning="topic of hardest_question", kind=FactKind.TOPIC)
        f["hardest_question_chapter"] = Fact(value=h.chapter, meaning="chapter of hardest_question", kind=FactKind.CHAPTER)
        f["hardest_question_marks_lost"] = Fact(value=h.marks_lost_total, meaning="marks the class lost on hardest_question")
    for i, c in enumerate(m.next_chapters, start=1):
        f[f"next_{i}_chapter"] = Fact(value=c.chapter, meaning=f"heavy chapter of the real paper not in this test (number {i})", kind=FactKind.CHAPTER)
        f[f"next_{i}_share_percent"] = Fact(value=c.share_of_next_paper_percent, meaning=f"percent of the real paper next_{i}_chapter is expected to be")
    return f
