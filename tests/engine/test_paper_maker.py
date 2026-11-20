"""Tests for the Paper Maker."""

import math
import random
from collections import Counter

import pytest

from telescore.core.errors import ConflictError, InvalidRequestError
from telescore.core.models import Blueprint, Question, QuestionType
from telescore.engine.paper_maker import allocate_slots, make_paper
from tests.conftest import make_question

TICKED = ["U2", "U5", "U11", "U12", "U13", "U16"]


def _questions(bank: list[Question], ids: list[str]) -> list[Question]:
    by_id = {q.id: q for q in bank}
    return [by_id[i] for i in ids]


def _blueprint_with_weights(blueprint: Blueprint, weights: dict[str, float]) -> Blueprint:
    """Copy of the blueprint where only the given units have weight (others 0)."""
    chapters = [c.model_copy(update={"weight": weights.get(c.unit_id, 0.0)}) for c in blueprint.chapters]
    return blueprint.model_copy(update={"chapters": chapters})


# --------------------------------------------------------------------------- slot allocation


def test_allocate_slots_sums_to_n_and_respects_floors() -> None:
    weights = {"U1": 0.5, "U2": 0.3, "U3": 0.2}
    for seed in range(50):
        alloc = allocate_slots(weights, 7, random.Random(seed))
        assert sum(alloc.values()) == 7
        for unit, w in weights.items():
            share = w / sum(weights.values()) * 7
            assert math.floor(share) <= alloc[unit] <= math.floor(share) + 1


def test_allocate_slots_renormalises_weights() -> None:
    alloc = allocate_slots({"U1": 0.2, "U2": 0.2}, 10, random.Random(0))
    assert alloc == {"U1": 5, "U2": 5}


def test_leftover_slots_drawn_by_remainder() -> None:
    # 1 slot, remainders 0.8 and 0.2: U1 should win about 80% of the time.
    wins = Counter(
        unit for seed in range(2000) for unit, c in allocate_slots({"U1": 0.8, "U2": 0.2}, 1, random.Random(seed)).items() if c
    )
    assert 0.75 < wins["U1"] / 2000 < 0.85


# --------------------------------------------------------------------------- whole papers


def test_paper_has_n_questions_from_ticked_units_only(blueprint: Blueprint, bank: list[Question]) -> None:
    paper = make_paper(blueprint, bank, TICKED, n=10, seed=1)
    questions = _questions(bank, paper.question_ids)
    assert len(questions) == 10
    assert {q.unit_id for q in questions} <= set(TICKED)
    assert sum(paper.allocation.values()) == 10
    assert Counter(q.unit_id for q in questions) == Counter({u: c for u, c in paper.allocation.items() if c})


def test_allocation_follows_renormalised_weights(blueprint: Blueprint, bank: list[Question]) -> None:
    weights = {u: blueprint.chapter(u).weight for u in TICKED}
    total = sum(weights.values())
    for seed in range(20):
        paper = make_paper(blueprint, bank, TICKED, n=10, seed=seed)
        assert not paper.notes
        for unit, w in weights.items():
            share = w / total * 10
            assert math.floor(share) <= paper.allocation[unit] <= math.floor(share) + 1


def test_about_20_percent_numerical(blueprint: Blueprint, bank: list[Question]) -> None:
    for seed in range(20):
        paper = make_paper(blueprint, bank, TICKED, n=10, seed=seed)
        types = Counter(q.type for q in _questions(bank, paper.question_ids))
        assert types[QuestionType.NUM] == 2


def test_mcq_come_before_num(blueprint: Blueprint, bank: list[Question]) -> None:
    paper = make_paper(blueprint, bank, TICKED, n=10, seed=3)
    types = [q.type for q in _questions(bank, paper.question_ids)]
    assert types == sorted(types, key=lambda t: t is QuestionType.NUM)


def test_no_pattern_repeats_in_a_paper(blueprint: Blueprint, bank: list[Question]) -> None:
    for seed in range(30):
        paper = make_paper(blueprint, bank, TICKED, n=15, seed=seed)
        keys = [q.pattern_key for q in _questions(bank, paper.question_ids)]
        assert len(keys) == len(set(keys))


def test_never_reuses_questions_the_class_has_seen(blueprint: Blueprint, bank: list[Question]) -> None:
    seen: set[str] = set()
    for seed in range(3):
        paper = make_paper(blueprint, bank, TICKED, n=10, seed=seed, seen_question_ids=seen)
        assert not seen & set(paper.question_ids)
        seen |= set(paper.question_ids)
    assert len(seen) == 30


def test_same_seed_gives_same_paper(blueprint: Blueprint, bank: list[Question]) -> None:
    a = make_paper(blueprint, bank, TICKED, n=10, seed=42)
    b = make_paper(blueprint, bank, TICKED, n=10, seed=42)
    assert a.question_ids == b.question_ids
    assert a.seed == b.seed == 42


def test_seed_is_drawn_and_stored_when_not_given(blueprint: Blueprint, bank: list[Question]) -> None:
    paper = make_paper(blueprint, bank, TICKED, n=10)
    rebuilt = make_paper(blueprint, bank, TICKED, n=10, seed=paper.seed)
    assert rebuilt.question_ids == paper.question_ids


def test_stores_class_and_units(blueprint: Blueprint, bank: list[Question]) -> None:
    paper = make_paper(blueprint, bank, ["U13", "U2", "U2"], n=4, class_id="12-A", seed=0)
    assert paper.class_id == "12-A"
    assert paper.unit_ids == ["U2", "U13"]  # de-duplicated, syllabus order
    assert paper.blueprint_id == blueprint.blueprint_id


# --------------------------------------------------------------------------- shortages


def test_short_unit_gives_slots_to_next_biggest_with_note(blueprint: Blueprint) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 0.5, "U2": 0.3, "U3": 0.2})
    bank = [make_question("A1", "U1", "p1")]  # U1 has only one usable question
    bank += [make_question(f"B{i}", "U2", f"p{i}") for i in range(10)]
    bank += [make_question(f"C{i}", "U3", f"p{i}") for i in range(10)]
    paper = make_paper(bp, bank, ["U1", "U2", "U3"], n=10, seed=0)

    assert paper.allocation["U1"] == 1
    assert paper.allocation["U2"] >= 7  # its own 3 plus U1's 4 spare
    assert sum(paper.allocation.values()) == 10
    assert len(paper.notes) == 1
    assert "Units and Measurements (U1) has only 1" in paper.notes[0]
    assert "to Kinematics (U2)" in paper.notes[0]


def test_patterns_limit_unit_capacity(blueprint: Blueprint) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 0.5, "U2": 0.5})
    bank = [make_question(f"A{i}", "U1", "same pattern") for i in range(5)]  # 5 questions, 1 pattern
    bank += [make_question(f"B{i}", "U2", f"p{i}") for i in range(10)]
    paper = make_paper(bp, bank, ["U1", "U2"], n=6, seed=0)
    assert paper.allocation == {"U1": 1, "U2": 5}
    assert paper.notes


def test_seen_questions_reduce_capacity(blueprint: Blueprint) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 0.5, "U2": 0.5})
    bank = [make_question(f"A{i}", "U1", f"p{i}") for i in range(3)]
    bank += [make_question(f"B{i}", "U2", f"p{i}") for i in range(10)]
    paper = make_paper(bp, bank, ["U1", "U2"], n=6, seed=0, seen_question_ids={"A0", "A1"})
    assert paper.allocation["U1"] == 1
    assert "A0" not in paper.question_ids and "A1" not in paper.question_ids


def test_not_enough_questions_raises(blueprint: Blueprint) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 1.0})
    bank = [make_question(f"A{i}", "U1", f"p{i}") for i in range(3)]
    with pytest.raises(ConflictError, match="not enough unused questions"):
        make_paper(bp, bank, ["U1"], n=5, seed=0)


def test_prefers_mcq_when_numerical_is_scarce(blueprint: Blueprint) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 1.0})
    bank = [make_question(f"M{i}", "U1", f"p{i}") for i in range(10)]
    bank += [make_question("N0", "U1", "p0", QuestionType.NUM)]
    paper = make_paper(bp, bank, ["U1"], n=10, seed=0)
    types = Counter(q.type for q in _questions(bank, paper.question_ids))
    assert types[QuestionType.NUM] == 1  # target is 2, only one NUM pattern exists


# --------------------------------------------------------------------------- bad input


@pytest.mark.parametrize(
    ("units", "n", "message"),
    [([], 10, "at least one unit"), (["U99"], 10, "unknown unit"), (["U2"], 0, "at least 1")],
)
def test_bad_input_raises(blueprint: Blueprint, bank: list[Question], units: list[str], n: int, message: str) -> None:
    with pytest.raises(InvalidRequestError, match=message):
        make_paper(blueprint, bank, units, n=n)


def test_zero_weight_units_raise(blueprint: Blueprint, bank: list[Question]) -> None:
    bp = _blueprint_with_weights(blueprint, {"U1": 1.0})
    with pytest.raises(InvalidRequestError, match="zero weight"):
        make_paper(bp, bank, ["U2"], n=3)
