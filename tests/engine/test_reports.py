"""Report text: placeholder filling, the checks, every rule-based situation, both languages,
and the rule-based report being stored first and then upgraded by Gemini."""

import re
from collections import Counter

import pytest

from telescore.core.models import Language, ReportContent, ReportPath, UpgradeStatus
from telescore.engine.analyzer import ClassMetrics, StudentMetrics, Submission, analyze_class
from telescore.engine.report_facts import Fact, FactKind, class_facts, student_facts
from telescore.engine.report_rules import Situation, class_draft, student_draft, student_situation
from telescore.engine.report_text import fill, format_value, placeholders, problems
from telescore.engine.report_translations import TEMPLATES, join_words, questions_label, students_label
from telescore.engine.report_writer import (
    gemini_rewrite,
    rule_based_class_report,
    rule_based_student_report,
)
from telescore.storage.data_files import load_blueprint
from tests.conftest import FIXTURES
from tests.engine.test_analyzer import BANK, PAPER, analyze, submission
from tests.fakes import FakeGemini

BLUEPRINT = load_blueprint(FIXTURES / "blueprint.json")
NUMBER = re.compile(r"\d+(?:\.\d+)?")

# One hand-made attempt per situation: (outcome c/w/s, seconds) for each of the 5 questions.
PLANS: dict[Situation, list[tuple[str, float]]] = {
    Situation.ALL_CORRECT: [("c", 60)] * 5,
    Situation.GUESSING: [("c", 60)] + [("w", 2)] * 4,
    Situation.RUSHING: [("c", 90)] * 3 + [("w", 10)] * 2,
    Situation.MANY_SKIPS: [("s", 60)] * 3 + [("c", 60)] * 2,
    Situation.TOPIC_CLUSTER: [("w", 60), ("w", 60), ("c", 60), ("c", 60), ("c", 60)],
    Situation.STRONG_ONE_WEAK: [("c", 60)] * 4 + [("w", 60)],
    Situation.MIXED: [("c", 60), ("w", 60), ("c", 60), ("w", 60), ("c", 60)],
}


def metrics_for(situation: Situation) -> StudentMetrics:
    """Analyzer metrics for the situation's hand-made attempt."""
    return analyze(submission(situation.value, PLANS[situation]), blueprint=BLUEPRINT, predict=False)


def class_for(plans: list[list[tuple[str, float]]]) -> ClassMetrics:
    """Class metrics for a list of hand-made attempts."""
    subs: list[Submission] = [submission(f"a{i}", plan) for i, plan in enumerate(plans, start=1)]
    return analyze_class(PAPER, subs, BANK, BLUEPRINT)


def numbers(text: str) -> Counter[str]:
    """Every number written in a text, as a multiset."""
    return Counter(NUMBER.findall(text))


def facts(**values: str | int | float) -> dict[str, Fact]:
    """Facts for the check tests: strings ending in "chapter" are chapters, the rest numbers."""
    return {
        k: Fact(value=v, meaning=k, kind=FactKind.CHAPTER if k.endswith("chapter") else FactKind.NUMBER)
        for k, v in values.items()
    }


# --------------------------------------------------------------------------- filling


def test_fill_replaces_every_placeholder() -> None:
    f = facts(score=12, max_score=20, top_chapter="Kinematics")
    draft = ReportContent(
        headline="You scored {score} out of {max_score}.",
        actions=["Revisit {top_chapter}.", "Then {top_chapter} again.", "{score} is a start in {top_chapter}."],
    )
    filled = fill(draft, f)
    assert filled.headline == "You scored 12 out of 20."
    assert filled.actions[0] == "Revisit Kinematics."
    assert not any("{" in t for t in [filled.headline, *filled.actions])


@pytest.mark.parametrize(("value", "shown"), [(7.0, "7"), (7.25, "7.2"), (7.26, "7.3"), (12, "12"), ("Optics", "Optics")])
def test_format_value(value: str | int | float, shown: str) -> None:
    assert format_value(value) == shown


def test_placeholders_in_order() -> None:
    assert placeholders("{a} and {b_c} then {a}") == ["a", "b_c", "a"]


# --------------------------------------------------------------------------- checks


def _one(text: str, action: str = "Revisit {top_chapter}.") -> ReportContent:
    return ReportContent(headline=text, actions=[action, "Then {top_chapter}.", "Finally {top_chapter}."])


F = facts(score=12, max_score=20, top_chapter="Kinematics")


def test_clean_draft_passes() -> None:
    assert problems(_one("You scored {score} out of {max_score}."), F) == []


@pytest.mark.parametrize("text", ["You scored 12 out of {max_score}.", "Score: {score}/20", "गुण १२", "Lost 4.5 marks"])
def test_digits_are_rejected(text: str) -> None:
    assert any("writes a number" in p for p in problems(_one(text), F))


@pytest.mark.parametrize(
    "advice",
    ["Practice more in {top_chapter}.", "Keep improving {top_chapter}!", "Study harder on {top_chapter}.",
     "Work hard on {top_chapter}.", "Stay focused in {top_chapter}.", "Revise everything, then {top_chapter}."],
)  # fmt: skip
def test_generic_advice_is_rejected(advice: str) -> None:
    assert any("generic advice" in p for p in problems(_one("Fine {score}.", advice), F))


def test_vague_action_is_rejected() -> None:
    issues = problems(_one("Fine {score}.", "Look at your mistakes carefully."), F)
    assert issues == ["action 1 does not name a chapter, topic, question or behaviour from the facts"]


def test_action_naming_a_chapter_in_words_is_specific() -> None:
    assert problems(_one("Fine {score}.", "Go back to kinematics tonight."), F) == []


def test_unknown_placeholder_field_name_and_bad_braces_are_rejected() -> None:
    issues = problems(_one("You scored {points} and top_chapter {score"), F)
    assert any("unknown placeholders: {points}" in p for p in issues)
    assert any("field names as words: top_chapter" in p for p in issues)
    assert any("malformed placeholder" in p for p in issues)


# --------------------------------------------------------------------------- situations


def test_every_situation_is_covered() -> None:
    assert set(PLANS) == set(Situation)


@pytest.mark.parametrize("situation", list(Situation))
def test_situation_is_detected(situation: Situation) -> None:
    assert student_situation(metrics_for(situation)) is situation


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("situation", list(Situation))
def test_rule_based_report_per_situation(situation: Situation, lang: Language) -> None:
    m = metrics_for(situation)
    f = student_facts(m, lang)
    draft, found = student_draft(m, f, lang)
    assert found is situation
    assert draft.headline == TEMPLATES[f"student.headline.{situation.value}"][lang]
    assert problems(draft, f) == []  # the rules pass the same checks Gemini must pass
    written = rule_based_student_report(m, lang)
    assert written.path is ReportPath.RULES and len(written.content.actions) == 3
    assert f"{m.score}" in written.content.headline and f"{m.max_score}" in written.content.headline


def test_actions_follow_the_biggest_causes() -> None:
    guessing = rule_based_student_report(metrics_for(Situation.GUESSING)).content
    assert guessing.actions[0].startswith("Stop guessing") and "20 marks: 4 of 4 were wrong" in guessing.actions[0]
    rushing = rule_based_student_report(metrics_for(Situation.RUSHING)).content
    assert rushing.actions[0].startswith("Pace the end") and "last 2 questions" in rushing.actions[0]
    skips = rule_based_student_report(metrics_for(Situation.MANY_SKIPS)).content
    assert skips.actions[0].startswith("Have a go at Questions 1, 2 and 3")


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize(
    "plans",
    [
        [[("c", 60)] * 5],  # one submission
        [[("c", 60)] * 5, [("c", 50)] * 5],  # all right
        [[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2],  # mixed class
    ],
)
def test_rule_based_class_report(plans: list[list[tuple[str, float]]], lang: Language) -> None:
    m = class_for(plans)
    f = class_facts(m, lang)
    assert problems(class_draft(m, f, lang), f) == []
    assert len(rule_based_class_report(m, lang).content.actions) == 3


def test_class_report_names_guessers_and_rushers_by_label() -> None:
    m = class_for([[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2])
    en = " ".join(rule_based_class_report(m).content.actions)
    mr = " ".join(rule_based_class_report(m, Language.MR).content.actions)
    assert "Student 2" in en and "विद्यार्थी 2" in mr
    assert "nick-" not in en + mr


# --------------------------------------------------------------------------- languages


def test_every_template_has_both_languages_with_the_same_placeholders() -> None:
    for key, text in TEMPLATES.items():
        assert set(text) == set(Language), key
        assert sorted(placeholders(text[Language.EN])) == sorted(placeholders(text[Language.MR])), key
        assert set(re.findall(r"\{(\w+)\}", text[Language.EN])) == set(re.findall(r"\{(\w+)\}", text[Language.MR])), key


def test_templates_write_no_digits_and_marathi_is_devanagari() -> None:
    for key, text in TEMPLATES.items():
        for lang in Language:
            assert not re.search(r"\d", re.sub(r"\{\w+\}", "", text[lang])), (key, lang)
        assert re.search(r"[ऀ-ॿ]", text[Language.MR]), key


@pytest.mark.parametrize("situation", list(Situation))
def test_both_languages_fill_identical_numbers(situation: Situation) -> None:
    m = metrics_for(situation)
    en = rule_based_student_report(m, Language.EN).content
    mr = rule_based_student_report(m, Language.MR).content
    for en_text, mr_text in zip([en.headline, *en.actions], [mr.headline, *mr.actions], strict=True):
        assert numbers(en_text) == numbers(mr_text), (en_text, mr_text)
    en_facts = student_facts(m, Language.EN)
    mr_facts = student_facts(m, Language.MR)
    assert en_facts.keys() == mr_facts.keys()
    for name, fact in en_facts.items():
        if fact.kind in (FactKind.NUMBER, FactKind.CHAPTER, FactKind.TOPIC) or not isinstance(fact.value, str):
            assert mr_facts[name].value == fact.value, name


def test_class_languages_fill_identical_numbers() -> None:
    m = class_for([[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2])
    en = rule_based_class_report(m, Language.EN).content
    mr = rule_based_class_report(m, Language.MR).content
    for en_text, mr_text in zip([en.headline, *en.actions], [mr.headline, *mr.actions], strict=True):
        assert numbers(en_text) == numbers(mr_text), (en_text, mr_text)


def test_labels_in_both_languages() -> None:
    assert questions_label([3]) == "Question 3"
    assert questions_label([3, 5, 7]) == "Questions 3, 5 and 7"
    assert questions_label([3, 5], Language.MR) == "प्रश्न 3 आणि 5"
    assert students_label(1) == "1 student" and students_label(2) == "2 students"
    assert students_label(2, Language.MR) == "2 विद्यार्थी"
    assert join_words(["a"]) == "a" and join_words([]) == ""


def test_marathi_doc_is_up_to_date() -> None:
    from scripts.export_marathi_templates import DOC, render

    assert DOC.read_text(encoding="utf-8") == render(), "run python scripts/export_marathi_templates.py"


# --------------------------------------------------------------------------- Gemini upgrade


def _rewrite(headline: str, actions: list[str] | None = None) -> ReportContent:
    return ReportContent(headline=headline, actions=actions or [a for a in rule_based_student_report(metrics_for(Situation.MIXED)).draft.actions])


def test_gemini_rewrite_is_checked_and_filled() -> None:
    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    gemini = FakeGemini(_rewrite("Nice work: {score} of {max_score}. Start with {top_chapter}."))
    written = gemini_rewrite(gemini, rules, "a student", "t")
    assert written is not None and written.path is ReportPath.GEMINI
    assert written.content.headline.startswith("Nice work: 10 of 20.")
    assert "{score}" in written.draft.headline  # the stored draft keeps the placeholders


def test_gemini_rewrite_with_digits_is_regenerated_then_kept() -> None:
    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    gemini = FakeGemini(_rewrite("You scored 10 of 20. Start with {top_chapter}."), _rewrite("You scored {score} of {max_score}. Start with {top_chapter}."))
    written = gemini_rewrite(gemini, rules, "a student", "t")
    assert written is not None and written.path is ReportPath.GEMINI_RETRY
    assert "writes a number itself" in gemini.calls[1][0]  # the reasons go back to Gemini


def test_gemini_generic_advice_twice_keeps_rules() -> None:
    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    gemini = FakeGemini(_rewrite("{score} points.", ["Practice more, {top_chapter}."] * 3))
    assert gemini_rewrite(gemini, rules, "a student", "t") is None
    assert len(gemini.calls) == 2


def test_rules_first_then_upgrade(store, bank, blueprint) -> None:  # type: ignore[no-untyped-def]
    """create_student_report stores the rule-based text at once; the upgrade replaces it."""
    from telescore.core.models import Attempt, AttemptStatus, Paper, Response
    from telescore.engine.report_service import (
        ReportContext,
        SubmissionLoader,
        create_student_report,
        upgrade_student_report,
    )

    questions = bank[:3]
    paper = Paper(paper_id="p1", class_id="c", blueprint_id=blueprint.blueprint_id, unit_ids=sorted({q.unit_id for q in questions}),
                  question_ids=[q.id for q in questions], seed=1, allocation={})  # fmt: skip
    store.save_paper(paper)
    store.save_attempt(Attempt(attempt_id="a1", paper_id="p1", nickname="Rocket", status=AttemptStatus.SUBMITTED))
    for q in questions:
        store.save_response(Response(attempt_id="a1", question_id=q.id, answer=q.answer, time_ms=40_000, answer_changes=0))
    gemini = FakeGemini()
    ctx = ReportContext(store=store, bank={q.id: q for q in bank}, blueprint=blueprint, gemini=gemini,
                        loader=SubmissionLoader(store))  # fmt: skip

    first = create_student_report(ctx, "a1")
    assert first.path is ReportPath.RULES and first.upgrade is UpgradeStatus.PENDING
    assert gemini.calls == []  # no model call before the report exists
    assert first.content == rule_based_student_report(StudentMetrics.model_validate(first.metrics)).content

    upgraded = upgrade_student_report(ctx, "a1")
    assert upgraded.path is ReportPath.GEMINI and upgraded.upgrade is UpgradeStatus.DONE
    assert upgraded.content.headline.startswith("Gemini: ")
    assert upgraded.metrics == first.metrics and upgraded.facts == first.facts
    assert all("Rocket" not in prompt for prompt, _ in gemini.calls)


def test_word_repeated_after_filling_is_rejected_and_regenerated() -> None:
    """The live bug: Gemini wrote "{submissions_label} students" -> "3 students students"."""
    m = class_for([[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2])
    rules = rule_based_class_report(m)
    bad = rules.draft.model_copy(update={"headline": "{submissions_label} students submitted." + (" {reteach_chapter} needs work." if "reteach_chapter" in rules.facts else "")})
    gemini = FakeGemini(bad, rules.draft)
    written = gemini_rewrite(gemini, rules, "a teacher", "t")
    assert written is not None and written.path is ReportPath.GEMINI_RETRY
    assert 'repeats a word after filling ("students students")' in gemini.calls[1][0]


def test_filled_problems() -> None:
    from telescore.engine.report_text import filled_problems

    ok = ReportContent(headline="3 students submitted.", actions=["Questions 3 and 5.", "प्रश्न 3 आणि 5.", "Re-teach Optics."])
    assert filled_problems(ok) == []
    bad = ok.model_copy(update={"actions": ["Talk to the the class.", "a", "b"]})
    assert filled_problems(bad) == ['action 1 repeats a word after filling ("the the"); the placeholder already contains it']


# --------------------------------------------------------------------------- Phase 5: prompt and past mistakes


def _class_rules():  # type: ignore[no-untyped-def]
    m = class_for([[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2])
    return rule_based_class_report(m)


def test_system_prompt_has_role_rules_limits_examples_and_self_check() -> None:
    from telescore.engine.report_writer import CLASS_AUDIENCE, STUDENT_AUDIENCE

    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    gemini = FakeGemini()
    gemini_rewrite(gemini, rules, STUDENT_AUDIENCE, "t")
    system = gemini.calls[0][1]
    assert system is not None
    for needle in (
        "experienced JEE Physics teacher", "17-year-old", "No exclamation marks", "at most once",
        "at most 30 words", "at most 35 words", "GOOD REWRITES", "BAD REWRITE", "SELF-CHECK",
    ):  # fmt: skip
        assert needle.lower() in system.lower(), needle
    assert system.count("Good:") == 2  # two good examples, one bad
    assert "{guessers}" in CLASS_AUDIENCE and "{{" not in CLASS_AUDIENCE
    assert "{audience}" not in system and "{headline_words}" not in system  # fully formatted


def test_prompt_example_placeholders_are_real_fact_names() -> None:
    """The examples must not teach Gemini placeholders that the facts never have."""
    from telescore.engine.report_writer import ACTION_MAX_WORDS, HEADLINE_MAX_WORDS, SYSTEM

    system = SYSTEM.format(audience="x", headline_words=HEADLINE_MAX_WORDS, action_words=ACTION_MAX_WORDS)
    known = set(student_facts(metrics_for(Situation.MIXED))) | {"guessers", "submissions_label", "marks_lost"}
    known |= {f"action_1_{x}" for x in ("topic", "chapter", "questions", "marks")}
    assert set(placeholders(system)) <= known | {"headline", "actions"}


def test_past_mistake_students_students_is_rejected() -> None:
    rules = _class_rules()
    bad = rules.draft.model_copy(update={"headline": "{submissions_label} students took the test."})
    gemini = FakeGemini(bad, bad)
    assert gemini_rewrite(gemini, rules, "a teacher", "t") is None  # rejected twice: the rules stay


def test_past_mistake_field_name_written_as_words_is_rejected() -> None:
    f = student_facts(metrics_for(Situation.MIXED))
    bad = ReportContent(headline="You got {score} out of max_score.", actions=["Revisit {top_chapter}."] * 3)
    assert any("max_score" in p and "field names" in p for p in problems(bad, f))


def test_past_mistake_generic_advice_is_rejected() -> None:
    f = student_facts(metrics_for(Situation.MIXED))
    bad = ReportContent(headline="{score} points.", actions=["Study harder for {top_chapter}.", "Keep improving.", "Revisit {top_chapter}."])
    found = problems(bad, f)
    assert sum("generic advice" in p for p in found) == 2


def test_exclamation_marks_are_rejected() -> None:
    f = student_facts(metrics_for(Situation.MIXED))
    bad = ReportContent(headline="Great work!", actions=["Revisit {top_chapter}."] * 3)
    assert any("exclamation" in p for p in problems(bad, f))
    assert problems(rule_based_student_report(metrics_for(Situation.MIXED)).draft, f) == []


def test_length_limits_regenerate_then_keep_rules() -> None:
    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    long_headline = " ".join(["word"] * 31) + " {score}"
    long_action = " ".join(["Revisit {top_chapter} now"] * 12)
    for field, text in (("headline", long_headline), ("actions", [long_action] * 3)):
        draft = rules.draft.model_copy(update={field: text})
        gemini = FakeGemini(draft, rules.draft)
        written = gemini_rewrite(gemini, rules, "a student", "t")
        assert written is not None and written.path is ReportPath.GEMINI_RETRY
        assert "longer than" in gemini.calls[1][0]


def test_exactly_at_the_limit_passes() -> None:
    from telescore.engine.report_writer import length_problems

    ok = ReportContent(headline=" ".join(["w"] * 30), actions=[" ".join(["w"] * 35)] * 3)
    assert length_problems(ok) == []
    assert len(length_problems(ok.model_copy(update={"headline": " ".join(["w"] * 31)}))) == 1


def test_gemini_reordering_actions_is_rejected_and_rules_kept() -> None:
    """If Gemini swaps the actions so the chapters change places, the rule-based version stays."""
    from telescore.engine.report_text import chapters_in, order_problems

    rules = rule_based_student_report(metrics_for(Situation.MIXED))
    d = rules.draft
    reordered = ReportContent(headline=d.headline, actions=list(reversed(d.actions)))
    assert [chapters_in(a, rules.facts) for a in reordered.actions] != [chapters_in(a, rules.facts) for a in d.actions]
    assert order_problems(reordered, d, rules.facts)
    assert order_problems(d, d, rules.facts) == []
    gemini = FakeGemini(reordered)
    assert gemini_rewrite(gemini, rules, "a student", "t") is None
    assert "keep the draft's order" in gemini.calls[1][0]


def test_class_headline_says_cost_marks_when_chapter_is_not_the_lowest_percent_right() -> None:
    m = class_for([[("c", 60)] * 5, [("c", 60)] + [("w", 2)] * 4, [("c", 90)] * 3 + [("w", 10)] * 2])
    assert m.reteach is not None
    for lowest, words in [(True, "needs the most work"), (False, "cost the class the most marks")]:
        changed = m.model_copy(update={"reteach": m.reteach.model_copy(update={"lowest_accuracy": lowest})})
        report = rule_based_class_report(changed)
        assert words in report.content.headline
        assert ("needs the most work" in report.content.headline) is lowest
