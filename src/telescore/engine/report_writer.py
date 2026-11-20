"""Report Writer: the rule-based report first, then a Gemini rewrite that must pass the same checks.

- rule_based_student_report() / rule_based_class_report(): instant, written by code
  (engine.report_rules). This is the main report and is always available.
- gemini_rewrite(): Gemini rewrites that draft to read more naturally. It sees only named facts
  with their meanings and the rule-based draft, and must write every number as a {placeholder}.
  Code rejects any digit, unknown placeholder, field name, generic advice, vague action
  , word repeated after filling (engine.report_text) or text over the length limits (30 words for the
  headline, 35 for an action), regenerates once with the reasons, and otherwise keeps the rule-based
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
from telescore.engine.report_text import fill, filled_problems, order_problems, problems, word_count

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


def length_problems(draft: ReportContent) -> list[str]:
    """Gemini's draft must keep to the length limits (a placeholder counts as one word). Rule copy is exempt."""
    found = []
    if word_count(draft.headline) > HEADLINE_MAX_WORDS:
        found.append(f"the headline is longer than {HEADLINE_MAX_WORDS} words")
    for i, action in enumerate(draft.actions, 1):
        if word_count(action) > ACTION_MAX_WORDS:
            found.append(f"action {i} is longer than {ACTION_MAX_WORDS} words")
    return found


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
    "one JEE Main Physics student, about 17 years old, who will read it with a parent. Speak to the student "
    "as \"you\". The student is anonymous: never use or invent a name."
)
CLASS_AUDIENCE = (
    "a JEE Main Physics teacher, about one class test. Speak to the teacher as \"you\". Students are anonymous "
    "and appear only through placeholders such as {guessers}: never use or invent names."
)

HEADLINE_MAX_WORDS = 30
ACTION_MAX_WORDS = 35

SYSTEM = """ROLE
You are an experienced JEE Physics teacher. You are rewriting a short test report for {audience}
Your voice is warm, direct and honest. You say what happened, you say what to do about it, and you stop.

AUDIENCE AND STYLE
- Short sentences. Plain English. No jargon, no exclamation marks, no flattery, no emojis.
- Write so a 17-year-old and a parent both understand it on the first read.

WHAT YOU GET
FACTS: each has a name, a meaning and a kind. DRAFT: a report a program wrote from those facts.
Rewrite the DRAFT so it reads naturally. Keep its meaning and its priority order.

RULES (a program checks every one and rejects the report otherwise)
1. Numbers: never write a digit. Every number is a placeholder in curly braces, for example
   "{{score}} out of {{max_score}}". Use fact names exactly. Never write a fact name outside braces.
   Chapter and topic names may be written out or used as placeholders.
2. Use each fact at most once in the whole report.
3. Never invent a cause, a chapter, a topic or a behaviour that is not in the facts. Do not guess why
   something happened.
4. No repeated words. Some placeholders already contain a word: {{submissions_label}} is "3 students",
   so never write "{{submissions_label}} students".
5. No generic advice ("practice more", "study harder", "keep improving", "stay focused").
6. Every action names a chapter, a topic, a question or a behaviour from the facts, and says what to do.
7. Every action starts with a plain verb such as "Revise", "Practise", "Start on", "Redo" or "Talk to". Never start with "Open".
   Keep the draft's priority order, and keep each chapter in the same action and the headline as in the draft. Write exactly 3 actions, in the draft's order, each about the same
   thing as the draft action in the same place.
8. Length: the headline is at most {headline_words} words and each action at most {action_words} words.
   A placeholder counts as one word.

GOOD REWRITES
Draft headline: "You scored {{score}} out of {{max_score}}: {{correct}} right, {{wrong}} wrong and {{skipped}} skipped. {{top_chapter}} is the place to start."
Good: "You scored {{score}} out of {{max_score}}. Most of the marks you lost were in {{top_chapter}}, so start there."
Why it works: same facts and meaning, shorter, no flattery, each fact used once.

Draft action: "Go back to {{action_1_topic}} in {{action_1_chapter}}. {{action_1_questions}} were on it and cost {{action_1_marks}} marks. Redo them without the solution, then try a few more on the same idea."
Good: "Spend one evening on {{action_1_topic}} in {{action_1_chapter}}. {{action_1_questions}} cost you {{action_1_marks}} marks: redo them without the solution, then try similar ones."
Why it works: names the topic and the chapter, says exactly what to do, keeps the numbers as placeholders.

BAD REWRITE (never do this)
"Great job! Practice more and keep improving. You lost {{marks_lost}} of max_score marks, and 3 {{submissions_label}} students need help."
Why it is bad: flattery and an exclamation mark; generic advice ("practice more", "keep improving");
"max_score" written outside braces; the digit 3; "{{submissions_label}} students" repeats a word;
no chapter, topic, question or behaviour is named.

SELF-CHECK (do this silently before you answer; fix anything that fails)
[ ] No digit anywhere, and every number is a placeholder that exists in FACTS.
[ ] No fact name written outside braces.
[ ] Each fact appears at most once.
[ ] Nothing in my text is missing from the facts: no invented cause, chapter, topic or behaviour.
[ ] No repeated word, including after a placeholder is filled in.
[ ] No exclamation mark, no flattery, no generic advice.
[ ] Exactly 3 actions, in the draft's order; each names a chapter, topic, question or behaviour.
[ ] Headline at most {headline_words} words; each action at most {action_words} words.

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
    system = SYSTEM.format(audience=audience, headline_words=HEADLINE_MAX_WORDS, action_words=ACTION_MAX_WORDS)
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
        rejected = problems(draft, rules.facts) + length_problems(draft) + order_problems(draft, rules.draft, rules.facts)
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
