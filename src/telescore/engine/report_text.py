"""Checks and fills report text written with {placeholders}.

A draft (from the rules or from Gemini) passes only if:
- it writes no digits of its own: every number is a {placeholder};
- every placeholder is a known fact, and braces are balanced;
- it shows no internal field names (snake_case words outside braces);
- it has no exclamation marks;
- it gives no generic advice ("practice more", "study harder", ...);
- every action is specific: it names a chapter, topic, question, behaviour or student, either
  through a placeholder of that kind or by writing a chapter/topic name from the facts.

fill() then swaps each placeholder for its value. Only code ever writes a number.
filled_problems() checks the filled text once more: a word written next to a placeholder that
already contains it ("{submissions_label} students" -> "3 students students") is rejected.
"""

import re

from telescore.core.models import ReportContent
from telescore.engine.report_facts import ANCHOR_KINDS, Facts, FactKind

PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
DIGIT = re.compile(r"[0-9٠-٩۰-۹०-९]")  # ASCII, Arabic, Persian, Devanagari
FIELD_NAME = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")

GENERIC_ADVICE = re.compile(
    r"\b("
    r"practi[cs]e (more|harder|regularly|daily)|more practi[cs]e|keep practi[cs]ing|"
    r"keep improving|keep it up|keep up the good work|keep going|"
    r"study (harder|more)|work (hard|harder)|try harder|do your best|"
    r"stay (focused|positive|motivated)|believe in yourself|good luck|"
    r"revise everything|revise all|review all (the )?chapters|"
    r"improve your (score|accuracy|marks)"
    r")\b",
    re.IGNORECASE,
)

REPEATED_WORD = re.compile(r"\b([^\W\d_]+)\s+\1\b", re.IGNORECASE)

ANCHOR_LITERAL_KINDS = frozenset({FactKind.CHAPTER, FactKind.TOPIC})


def placeholders(text: str) -> list[str]:
    """Placeholder names in the text, in order."""
    return PLACEHOLDER.findall(text)


def texts(content: ReportContent) -> list[str]:
    """Headline and actions, in order."""
    return [content.headline, *content.actions]


def is_specific(action: str, facts: Facts) -> bool:
    """True if the action names a chapter, topic, question, behaviour or student from the facts."""
    if any(name in facts and facts[name].kind in ANCHOR_KINDS for name in placeholders(action)):
        return True
    lowered = action.lower()
    return any(
        fact.kind in ANCHOR_LITERAL_KINDS and isinstance(fact.value, str) and fact.value and fact.value.lower() in lowered
        for fact in facts.values()
    )


def problems(content: ReportContent, facts: Facts) -> list[str]:
    """Every reason the draft cannot be shown, as short sentences. Empty means it passes."""
    found: list[str] = []
    for label, text in [("headline", content.headline)] + [(f"action {i}", a) for i, a in enumerate(content.actions, 1)]:
        bare = PLACEHOLDER.sub("", text)
        if DIGIT.search(bare):
            found.append(f"{label} writes a number itself; use a placeholder instead")
        if "{" in bare or "}" in bare:
            found.append(f"{label} has a malformed placeholder")
        unknown = [p for p in placeholders(text) if p not in facts]
        if unknown:
            found.append(f"{label} uses unknown placeholders: {', '.join('{' + p + '}' for p in unknown)}")
        names = FIELD_NAME.findall(bare)
        if names:
            found.append(f"{label} shows field names as words: {', '.join(names)}")
        if "!" in bare:
            found.append(f"{label} uses an exclamation mark")
        generic = GENERIC_ADVICE.search(bare)
        if generic:
            found.append(f'{label} gives generic advice ("{generic.group(0)}")')
    for i, action in enumerate(content.actions, 1):
        if not is_specific(action, facts):
            found.append(f"action {i} does not name a chapter, topic, question or behaviour from the facts")
    return found


def chapters_in(text: str, facts: Facts) -> list[str]:
    """Names of the chapter facts the text mentions, in order, as placeholders or as written chapter names."""
    hits: list[tuple[int, str]] = []
    lowered = text.lower()
    for name, fact in facts.items():
        if fact.kind != FactKind.CHAPTER:
            continue
        for m in re.finditer(r"\{" + re.escape(name) + r"\}", text):
            hits.append((m.start(), fact.value if isinstance(fact.value, str) else name))
        if isinstance(fact.value, str) and fact.value:
            start = lowered.find(fact.value.lower())
            if start >= 0:
                hits.append((start, fact.value))
    return [value for _, value in sorted(hits)]


def order_problems(draft: ReportContent, rules: ReportContent, facts: Facts) -> list[str]:
    """Gemini must keep the rule draft's order: the headline and each action name the same chapters, in the same place."""
    found: list[str] = []
    pairs = [("headline", draft.headline, rules.headline)] + [
        (f"action {i}", a, r) for i, (a, r) in enumerate(zip(draft.actions, rules.actions), 1)
    ]
    for label, mine, theirs in pairs:
        if chapters_in(mine, facts) != chapters_in(theirs, facts):
            found.append(f"{label} names different chapters than the draft's {label}; keep the draft's order")
    return found


def word_count(text: str) -> int:
    """Words in a draft text; a {placeholder} counts as one word."""
    return len(text.split())


def format_value(value: str | int | float) -> str:
    """How a fact appears in text: 7.0 -> "7", 7.25 -> "7.2" (one decimal), strings as they are."""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        rounded = round(value, 1)
        return str(int(rounded)) if rounded.is_integer() else f"{rounded:.1f}"
    return str(value)


def fill(content: ReportContent, facts: Facts) -> ReportContent:
    """Replace every {placeholder} with its value. Call only on a draft that passed problems()."""

    def sub(text: str) -> str:
        return PLACEHOLDER.sub(lambda m: format_value(facts[m.group(1)].value), text)

    return ReportContent(headline=sub(content.headline), actions=[sub(a) for a in content.actions])


def filled_problems(content: ReportContent) -> list[str]:
    """Problems only visible after filling: a word repeated back to back. Empty means it passes."""
    found: list[str] = []
    for label, text in [("headline", content.headline)] + [(f"action {i}", a) for i, a in enumerate(content.actions, 1)]:
        repeated = REPEATED_WORD.search(text)
        if repeated:
            found.append(f'{label} repeats a word after filling ("{repeated.group(0)}"); the placeholder already contains it')
    return found
