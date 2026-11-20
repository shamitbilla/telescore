"""Report Writer: Gemini turns the Analyzer's numbers into a short, kind report. Code checks it.

- write_student_report(): for one attempt, addressed to the student ("you").
- write_class_report(): for the teacher, about one paper's submissions.
- translate_report(): Marathi version of an already-checked English report.

Rules enforced here:
- Gemini sees ONLY the metrics JSON (metrics.for_model()): no nicknames, no ids. Students are
  "the student" or "Student 1", "Student 2"...
- Every number in Gemini's text must appear in the metrics (engine.number_check), and no metric
  field name (e.g. "max_score") may appear. If a draft fails, Gemini gets one retry that names
  the problems; if that fails too, or Gemini is unavailable, the report is built from a plain
  template. The path taken is logged and stored.
- A translation must keep exactly the same numbers, or it is retried once and then dropped.
"""

import json
import logging
import re
from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

from telescore.core.errors import GeminiError, GeminiRequestError, GeminiUnavailableError
from telescore.core.models import ChapterLine, ReportContent, ReportPath
from telescore.engine.analyzer import ClassMetrics, StudentMetrics
from telescore.engine.number_check import report_texts, same_numbers, unsupported_numbers

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_GEMINI_DRAFTS = 2  # first draft + one regeneration

# Metric field names (e.g. "max_score") must never leak into the text a student reads.
FIELD_NAME_PATTERN = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")


class JsonModel(Protocol):
    """What the Report Writer needs from GeminiClient (tests pass a fake)."""

    def generate_json(self, contents: str, schema: type[T], system_instruction: str | None = None) -> T:
        """Return the model's reply parsed into `schema`."""
        ...


@dataclass(frozen=True)
class WrittenReport:
    """A checked report and how it was produced."""

    content: ReportContent
    path: ReportPath


# --------------------------------------------------------------------------- prompts

COMMON_RULES = """Rules:
- Use ONLY numbers that appear in the metrics JSON. Write them in digits, exactly as given or rounded to a whole number.
- Never work out a new number (no sums, differences, averages, percentages or years of your own).
- Plain, simple English a 16-year-old understands. No jargon: never say "metrics", "percentile", "Beta",
  "simulation", "threshold" or "priority", and never write a field name such as max_score; say "out of 20". Short sentences.
- Kind and specific: name the chapter, say what happened, say what to do. No empty praise, no blame.
- Return JSON with exactly these keys: headline (1-2 sentences), actions (exactly 3 short next steps,
  most useful first), chapters (one item per chapter in the metrics "chapters" list, in that order,
  with "name" = the chapter name and "line" = one sentence)."""

STUDENT_SYSTEM = f"""You write a short test report for a JEE Main Physics student, from the numbers a program measured.
Speak to the student as "you". The student is anonymous: never invent or use a name.
How to read the metrics:
- score / max_score is this test. marks_lost per chapter: wrong answers lose 5, skipped lose 4.
- fix_first: chapters to fix first, because they lost marks AND carry weight in the next paper.
- guessing.flagged: many answers came too fast to have been worked out. Explain gently that
  fast guesses cost marks (-1 each when wrong) and it is fine to skip a question you cannot solve.
- rushing.flagged: the last questions got much less time and fewer were right. Suggest pacing.
- predicted: a ROUGH estimate of a full JEE Main Physics score (low to high, out of max_score).
  Call it a rough estimate and say it gets better with more tests.
{COMMON_RULES}"""

CLASS_SYSTEM = f"""You write a short class report for a JEE Main Physics teacher, from the numbers a program measured.
Students are anonymous: refer to them only by their labels ("Student 1", "Student 2", ...).
How to read the metrics:
- reteach: the chapter to re-teach first (most class marks lost, weighted by its share of the next paper).
- chapters: class accuracy per chapter; cells are per student, in the order of "students".
- guessers: students who answered many questions too fast to have worked them out.
- rushers: students whose last questions got much less time and fewer right answers.
Actions are teaching steps for the teacher (what to re-teach, who to talk to, what to set next).
{COMMON_RULES}"""

TRANSLATE_SYSTEM = """You translate a short student test report from English into simple, natural Marathi (Devanagari script).
Rules:
- Keep the JSON shape and keys exactly: headline, actions (same 3 items, same order), chapters (same items, same order).
- Translate every value, including chapter names. Common physics terms may stay in English where Marathi
  students would say them that way.
- Keep every number exactly as written, in Western digits (0-9). Do not add, drop or change any number."""


def field_names_in(content: ReportContent) -> list[str]:
    """snake_case words in the report (leaked metric field names such as "max_score"), no repeats."""
    found: list[str] = []
    for text in report_texts(content):
        for name in FIELD_NAME_PATTERN.findall(text):
            if name not in found:
                found.append(name)
    return found


def _problems(content: ReportContent, facts: dict[str, object]) -> list[str]:
    """Everything wrong with a draft, as instructions for the retry. Empty means it passes."""
    problems = []
    bad_numbers = unsupported_numbers(content, facts)
    if bad_numbers:
        problems.append("it used numbers that are not in the metrics: " + ", ".join(bad_numbers))
    names = field_names_in(content)
    if names:
        problems.append("it used field names instead of plain words: " + ", ".join(names))
    return problems


def _prompt(metrics_json: dict[str, object], problems: list[str] | None) -> str:
    """The user message: the metrics, plus what was wrong with the previous draft, if anything."""
    text = "Metrics JSON:\n" + json.dumps(metrics_json, ensure_ascii=False, indent=1)
    if problems:
        text += (
            "\n\nYour previous draft was rejected because "
            + "; and ".join(problems)
            + ". Write it again using only numbers from the metrics, in plain words."
        )
    return text


def _draft(gemini: JsonModel | None, system: str, facts: dict[str, object], label: str) -> WrittenReport | None:
    """Ask Gemini for a report and check its numbers; retry once. None means use the template."""
    if gemini is None:
        logger.info("%s report: no Gemini client configured; using template", label)
        return None
    problems: list[str] | None = None
    for draft in range(1, MAX_GEMINI_DRAFTS + 1):
        try:
            content = gemini.generate_json(_prompt(facts, problems), ReportContent, system_instruction=system)
        except (GeminiUnavailableError, GeminiRequestError) as exc:
            logger.warning("%s report: Gemini unavailable or refused (%s); using template", label, exc)
            return None
        except GeminiError as exc:
            logger.warning("%s report: draft %d unusable (%s)", label, draft, exc)
            problems = None
            continue
        problems = _problems(content, facts)
        if not problems:
            path = ReportPath.GEMINI if draft == 1 else ReportPath.GEMINI_RETRY
            logger.info("%s report: path=%s", label, path.value)
            return WrittenReport(content=content, path=path)
        logger.warning("%s report: draft %d rejected: %s", label, draft, "; ".join(problems))
    logger.info("%s report: Gemini failed the number check twice; using template", label)
    return None


# --------------------------------------------------------------------------- templates


def _plural(n: int, word: str) -> str:
    """'1 question', '2 questions'."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def student_template(m: StudentMetrics) -> ReportContent:
    """A plain report built only from the metrics. Used when Gemini cannot be trusted or reached."""
    headline = f"You scored {m.score} out of {m.max_score}, with {m.correct} of {_plural(m.questions, 'question')} right."
    if m.predicted:
        headline += (
            f" Rough estimate for JEE Main Physics: {m.predicted.low} to {m.predicted.high} out of "
            f"{m.predicted.max_score}."
        )
    actions: list[str] = []
    for f in m.fix_first[:2]:
        actions.append(f"Revise {f.chapter} first: you lost {f.marks_lost} marks there.")
    if m.guessing.flagged:
        actions.append(
            f"Slow down: {_plural(m.guessing.rapid_guesses, 'answer')} came very fast and "
            f"{m.guessing.rapid_guesses_wrong} of them were wrong. Skipping is better than guessing."
        )
    if m.rushing.flagged:
        actions.append(
            f"Pace yourself: your last {_plural(m.rushing.last_questions, 'question')} got "
            f"{m.rushing.last_mean_time_s} seconds each on average."
        )
    if m.wrong:
        actions.append(f"Redo the {_plural(m.wrong, 'question')} you got wrong without looking at the answer.")
    actions.append("Take another test this week to make your estimate more accurate.")
    actions = list(dict.fromkeys(actions))[:3]
    chapters = [
        ChapterLine(
            name=c.chapter,
            line=f"{c.correct} of {c.questions} right"
            + (f", {c.marks_lost} marks lost." if c.marks_lost else ", no marks lost."),
        )
        for c in m.chapters
    ]
    return ReportContent(headline=headline, actions=actions, chapters=chapters)


def class_template(m: ClassMetrics) -> ReportContent:
    """A plain class report built only from the metrics."""
    headline = (
        f"{_plural(m.submissions, 'student')} submitted. Average score {m.mean_score} out of {m.max_score}, "
        f"class accuracy {m.class_accuracy_percent}%."
    )
    actions: list[str] = []
    if m.reteach:
        actions.append(
            f"Re-teach {m.reteach.chapter}: the class lost {m.reteach.marks_lost_total} marks there "
            f"({m.reteach.class_accuracy_percent}% right)."
        )
    if m.guessers:
        actions.append(f"Talk to {', '.join(m.guessers)} about guessing: many answers came too fast to be worked out.")
    if m.rushers:
        actions.append(f"Help {', '.join(m.rushers)} with pacing: they rushed the last questions.")
    actions.append("Set a short practice test on the weakest chapter next class.")
    actions.append("Go through the most-missed questions together.")
    actions = list(dict.fromkeys(actions))[:3]
    chapters = [
        ChapterLine(
            name=c.chapter,
            line=f"{c.class_accuracy_percent}% right across the class, {c.marks_lost_total} marks lost.",
        )
        for c in m.chapters
    ]
    return ReportContent(headline=headline, actions=actions, chapters=chapters)


# --------------------------------------------------------------------------- entry points


def write_student_report(gemini: JsonModel | None, metrics: StudentMetrics) -> WrittenReport:
    """English report for one attempt: Gemini with number check, else the template."""
    written = _draft(gemini, STUDENT_SYSTEM, metrics.for_model(), f"student {metrics.attempt_id}")
    return written or WrittenReport(content=student_template(metrics), path=ReportPath.TEMPLATE)


def write_class_report(gemini: JsonModel | None, metrics: ClassMetrics) -> WrittenReport:
    """English class report for one paper: Gemini with number check, else the template."""
    written = _draft(gemini, CLASS_SYSTEM, metrics.for_model(), f"class {metrics.paper_id}")
    return written or WrittenReport(content=class_template(metrics), path=ReportPath.TEMPLATE)


def translate_report(gemini: JsonModel | None, english: ReportContent) -> ReportContent | None:
    """Marathi translation with the same numbers, or None if Gemini cannot produce one."""
    if gemini is None:
        return None
    prompt = "Translate this report JSON:\n" + english.model_dump_json(indent=1)
    for attempt in range(1, MAX_GEMINI_DRAFTS + 1):
        try:
            marathi = gemini.generate_json(prompt, ReportContent, system_instruction=TRANSLATE_SYSTEM)
        except (GeminiUnavailableError, GeminiRequestError) as exc:
            logger.warning("translation: Gemini unavailable or refused (%s)", exc)
            return None
        except GeminiError as exc:
            logger.warning("translation: attempt %d unusable (%s)", attempt, exc)
            continue
        if len(marathi.chapters) == len(english.chapters) and same_numbers(english, marathi):
            logger.info("translation: path=translated (attempt %d)", attempt)
            return marathi
        logger.warning("translation: attempt %d changed the numbers or chapters", attempt)
    return None
