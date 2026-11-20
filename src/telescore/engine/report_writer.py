"""Report Writer: the rule-based report first, then a Gemini rewrite that must pass the same checks.

- rule_based_student_report() / rule_based_class_report(): instant, written by code
  (engine.report_rules). This is the main report and is always available.
- gemini_rewrite(): Gemini rewrites that draft to read more naturally. It sees only named facts
  with their meanings and the rule-based draft, and must write every number as a {placeholder}.
  Code rejects any digit, unknown placeholder, field name, generic advice, vague action
  or word repeated after filling (engine.report_text), regenerates once with the reasons, and otherwise keeps the rule-based
  report. Code fills in the values.

Languages: the rule-based report exists in English and Marathi (engine.report_translations).
The Gemini rewrite is English only; a Marathi reader always gets the rule-based Marathi text,
filled with the same numbers.

Gemini never sees nicknames or ids, and never writes a number.
Report writing uses thinking level "minimal" (fast) and a 180 s limit for the whole rewrite.
"""

import json
import logging
from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

from telescore.core.errors import GeminiError, GeminiRequestError, GeminiUnavailableError
from telescore.core.models import Language, ReportContent, ReportPath
from telescore.engine.analyzer import ClassMetrics, StudentMetrics
from telescore.engine.report_facts import Facts, FactKind, class_facts, student_facts
from telescore.engine.report_rules import class_draft, student_draft
from telescore.engine.report_text import fill, filled_problems, problems

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_GEMINI_DRAFTS = 2  # first rewrite + one regeneration
THINKING_LEVEL = "minimal"
REWRITE_TIME_LIMIT_S = 180.0
NAMED_KINDS = frozenset({FactKind.CHAPTER, FactKind.TOPIC})


class JsonModel(Protocol):
    """What the Report Writer needs from GeminiClient (tests pass a fake)."""

    def generate_json(
        self,
        contents: str,
        schema: type[T],
        system_instruction: str | None = None,
        thinking_level: str | None = None,
        timeout_s: float | None = None,
    ) -> T:
        """Return the model's reply parsed into `schema`."""
        ...


@dataclass(frozen=True)
class WrittenReport:
    """A checked report: the draft with placeholders, the filled text, and who wrote it."""

    draft: ReportContent
    content: ReportContent
    facts: Facts
    path: ReportPath


class RuleCopyError(ValueError):
    """The rule-based copy failed its own checks: a bug in engine.report_rules."""


def _checked(draft: ReportContent, facts: Facts, path: ReportPath) -> WrittenReport:
    """Fill a draft that must already pass every check."""
    issues = problems(draft, facts)
    content = fill(draft, facts) if not issues else None
    if content is not None:
        issues = filled_problems(content)
    if issues or content is None:
        raise RuleCopyError("; ".join(issues))
    return WrittenReport(draft=draft, content=content, facts=facts, path=path)


def rule_based_student_report(metrics: StudentMetrics, lang: Language = Language.EN) -> WrittenReport:
    """The main student report in `lang`, written by code from the facts. Instant, no model call."""
    facts = student_facts(metrics, lang)
    draft, _ = student_draft(metrics, facts, lang)
    return _checked(draft, facts, ReportPath.RULES)


def rule_based_class_report(metrics: ClassMetrics, lang: Language = Language.EN) -> WrittenReport:
    """The main class report in `lang`, written by code from the facts. Instant, no model call."""
    facts = class_facts(metrics, lang)
    return _checked(class_draft(metrics, facts, lang), facts, ReportPath.RULES)


# --------------------------------------------------------------------------- Gemini rewrite

STUDENT_AUDIENCE = (
    "a JEE Main Physics student (about 17) and their parent. Speak to the student as \"you\". "
    "The student is anonymous: never invent or use a name."
)
CLASS_AUDIENCE = (
    "a JEE Main Physics teacher about one class test. Students are anonymous and appear only through "
    "placeholders such as {guessers}; never invent names."
)

SYSTEM = """You improve the wording of a short test report for {audience}

You get FACTS (each with a name and its meaning) and a DRAFT written by a program. Rewrite the draft
so it reads warmly and naturally: direct, kind, plain English, short sentences, no jargon.

Hard rules (a program checks every one and rejects the report otherwise):
- Never write a digit. Every number must be a placeholder in curly braces, e.g. "You scored {{score}} out of {{max_score}}."
  Placeholder names must be fact names exactly. Chapter and topic names may be written out or used as placeholders.
- Do not use fact names as words; always put them in braces.
- Exactly 3 actions, in the same order as the draft and about the same thing as each draft action
  (they are ranked by how many marks they win back).
- Every action must name a specific chapter, topic, question or behaviour from the facts.
- No generic advice such as "practice more", "keep improving", "study harder", "work hard", "stay focused".
- Do not add claims that are not in the facts.
Return JSON: {{"headline": "...", "actions": ["...", "...", "..."]}}."""


def _prompt(facts: Facts, draft: ReportContent, rejected: list[str] | None) -> str:
    """FACTS, DRAFT, and the reasons the previous rewrite was rejected, if any."""
    table: dict[str, dict[str, str]] = {}
    for name, f in facts.items():
        table[name] = {"meaning": f.meaning, "kind": f.kind.value}
        if f.kind in NAMED_KINDS:  # names help the wording; numbers stay hidden
            table[name]["value"] = str(f.value)
    text = (
        "FACTS (numbers are hidden and filled in by the program; chapter and topic names are shown):\n"
        + json.dumps(table, ensure_ascii=False, indent=1)
        + "\n\nDRAFT:\n"
        + draft.model_dump_json(indent=1)
    )
    if rejected:
        text += "\n\nYour previous rewrite was rejected because:\n- " + "\n- ".join(rejected) + "\nFix these."
    return text


def gemini_rewrite(
    gemini: JsonModel | None, rules: WrittenReport, audience: str, label: str, time_limit_s: float = REWRITE_TIME_LIMIT_S
) -> WrittenReport | None:
    """Gemini's rewrite of a rule-based report, or None to keep the rule-based one. Logs the outcome."""
    if gemini is None:
        logger.info("%s report: no Gemini client; keeping rule-based report", label)
        return None
    system = SYSTEM.format(audience=audience)
    rejected: list[str] | None = None
    for attempt in range(1, MAX_GEMINI_DRAFTS + 1):
        try:
            draft = gemini.generate_json(
                _prompt(rules.facts, rules.draft, rejected),
                ReportContent,
                system_instruction=system,
                thinking_level=THINKING_LEVEL,
                timeout_s=time_limit_s,
            )
        except (GeminiUnavailableError, GeminiRequestError) as exc:
            logger.warning("%s report: Gemini unavailable or refused (%s); keeping rule-based report", label, exc)
            return None
        except GeminiError as exc:
            logger.warning("%s report: rewrite %d unusable (%s)", label, attempt, exc)
            rejected = ["the reply was not valid JSON with a headline and exactly 3 actions"]
            continue
        rejected = problems(draft, rules.facts)
        content = fill(draft, rules.facts) if not rejected else None
        if content is not None:
            rejected = filled_problems(content)
        if content is not None and not rejected:
            path = ReportPath.GEMINI if attempt == 1 else ReportPath.GEMINI_RETRY
            logger.info("%s report: path=%s", label, path.value)
            return WrittenReport(draft=draft, content=content, facts=rules.facts, path=path)
        logger.warning("%s report: rewrite %d rejected: %s", label, attempt, "; ".join(rejected))
    logger.info("%s report: Gemini rejected twice; keeping rule-based report", label)
    return None


def rewrite_student_report(gemini: JsonModel | None, rules: WrittenReport, attempt_id: str) -> WrittenReport | None:
    """Gemini's version of a student report, or None."""
    return gemini_rewrite(gemini, rules, STUDENT_AUDIENCE, f"student {attempt_id}")


def rewrite_class_report(gemini: JsonModel | None, rules: WrittenReport, paper_id: str) -> WrittenReport | None:
    """Gemini's version of a class report, or None."""
    return gemini_rewrite(gemini, rules, CLASS_AUDIENCE, f"class {paper_id}")
