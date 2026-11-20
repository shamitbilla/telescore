"""Paper Maker: builds a test that follows the blueprint, from the units a teacher has taught.

Algorithm (no AI, fully reproducible from the stored seed):

1. Renormalise blueprint weights over the ticked units.
2. Each unit gets floor(weight x N) slots; leftover slots are drawn at random,
   weighted by the fractional remainders (without replacement).
3. Fresh questions first: if the ticked units together still have N questions this class
   has not seen (one per problem pattern), only those are used. A unit with too few gives
   its extra slots to the biggest other ticked unit with room, and the teacher gets a note.
4. If the class has run out of fresh questions, the paper never fails: it reuses the
   questions this class saw longest ago (fresh ones still come first) and says so in a note.
   If the ticked units have fewer than N distinct patterns in total, the paper is shorter
   and the note says that too.
5. About the exam's share of numerical questions (5/25 = 20% in JEE Main) are NUM,
   spread across units in proportion to their slots.
6. A problem pattern never appears twice in one paper.
7. Order: MCQ first, then NUM (like sections A and B), shuffled within each.
"""

import random
import secrets
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import datetime

from telescore.core.errors import InvalidRequestError
from telescore.core.models import Blueprint, Paper, Question, QuestionType
from telescore.core.syllabus import is_unit_id, unit_name, unit_order

DEFAULT_QUESTION_COUNT = 5
MAX_QUESTION_COUNT = 10
DEFAULT_CLASS_ID = "demo-class"
MAX_SEED = 2**31 - 1

PatternKey = tuple[str, str]
Pools = dict[str, dict[PatternKey, list[Question]]]  # unit_id -> pattern -> questions
# Lower sorts first: (0, random) for unseen questions, (1, last-seen timestamp) for seen ones.
Freshness = Callable[[Question], tuple[int, float]]


def new_paper_id() -> str:
    """Return a short random paper id, e.g. "p-3f9a1c2e" (used in the QR link /p/{id})."""
    return f"p-{secrets.token_hex(4)}"


def _normalise_units(unit_ids: Collection[str]) -> list[str]:
    """Validate, de-duplicate and sort ticked units in syllabus order."""
    bad = sorted({u for u in unit_ids if not is_unit_id(u)})
    if bad:
        raise InvalidRequestError(f"unknown unit id(s): {', '.join(bad)}; expected U1-U20")
    if not unit_ids:
        raise InvalidRequestError("tick at least one unit")
    return sorted(set(unit_ids), key=unit_order)


def _weighted_sample(items: Sequence[str], weights: Sequence[float], k: int, rng: random.Random) -> list[str]:
    """Draw k distinct items, each draw weighted by `weights` (zero-weight items only if nothing else is left)."""
    pool = list(zip(items, weights))
    chosen: list[str] = []
    for _ in range(k):
        total = sum(w for _, w in pool)
        if total > 0:
            pick = rng.choices(range(len(pool)), weights=[w for _, w in pool])[0]
        else:
            pick = rng.randrange(len(pool))
        chosen.append(pool.pop(pick)[0])
    return chosen


def allocate_slots(weights: dict[str, float], n: int, rng: random.Random) -> dict[str, int]:
    """Split n slots over units: floor of each weighted share, leftovers drawn by remainder.

    `weights` need not sum to 1; they are renormalised. Returns a count for every unit.
    """
    total_weight = sum(weights.values())
    shares = {u: w / total_weight * n for u, w in weights.items()}
    allocation = {u: int(s) for u, s in shares.items()}
    leftover = n - sum(allocation.values())
    units = list(weights)
    for unit in _weighted_sample(units, [shares[u] - allocation[u] for u in units], leftover, rng):
        allocation[unit] += 1
    return allocation


def _group_by_pattern(questions: Iterable[Question]) -> Pools:
    """unit_id -> pattern -> questions, in bank order."""
    grouped: Pools = defaultdict(lambda: defaultdict(list))
    for q in questions:
        grouped[q.unit_id][q.pattern_key].append(q)
    return grouped


def _reassign_shortfalls(
    allocation: dict[str, int],
    capacity: dict[str, int],
    weights: dict[str, float],
    fresh_only: bool,
) -> list[str]:
    """Move slots from units without enough questions to the biggest ticked units with room.

    Requires sum(capacity) >= sum(allocation). Mutates `allocation`. Returns notes for the teacher.
    """
    by_size = sorted(allocation, key=lambda u: (-weights[u], unit_order(u)))
    kind = "unused question(s)" if fresh_only else "question(s)"
    notes: list[str] = []
    for unit in by_size:
        excess = allocation[unit] - capacity[unit]
        if excess <= 0:
            continue
        allocation[unit] = capacity[unit]
        moved: list[str] = []
        for receiver in by_size:
            room = capacity[receiver] - allocation[receiver]
            if receiver == unit or room <= 0:
                continue
            take = min(room, excess)
            allocation[receiver] += take
            excess -= take
            moved.append(f"{take} to {unit_name(receiver)} ({receiver})")
            if excess == 0:
                break
        notes.append(
            f"{unit_name(unit)} ({unit}) has only {capacity[unit]} {kind} with different patterns "
            f"for this class, so {', '.join(moved)}."
        )
    return notes


def _assign_numerical(
    allocation: dict[str, int],
    num_capacity: dict[str, int],
    target: int,
    rng: random.Random,
) -> dict[str, int]:
    """Decide how many NUM questions each unit gives, about `target` in total, weighted by slots."""
    num = {u: 0 for u in allocation}
    for _ in range(target):
        open_units = [u for u in allocation if num[u] < min(num_capacity[u], allocation[u])]
        if not open_units:
            break
        pick = _weighted_sample(open_units, [allocation[u] - num[u] for u in open_units], 1, rng)[0]
        num[pick] += 1
    return num


def _has_type(questions: list[Question], question_type: QuestionType) -> bool:
    """True if any question in the list is of the given type."""
    return any(q.type is question_type for q in questions)


def _pick_for_unit(
    patterns: dict[PatternKey, list[Question]],
    slots: int,
    num_slots: int,
    freshness: Freshness,
) -> list[Question]:
    """Pick `slots` questions with distinct patterns, `num_slots` of them NUM, freshest first.

    Non-NUM slots prefer MCQ, but a fresh question always beats a seen one.
    """

    def best_num(key: PatternKey) -> Question:
        return min((q for q in patterns[key] if q.type is QuestionType.NUM), key=freshness)

    def mcq_preferred(q: Question) -> tuple[int, int, float]:
        tier, value = freshness(q)
        return (tier, q.type is not QuestionType.MCQ, value)

    def best_other(key: PatternKey) -> Question:
        return min(patterns[key], key=mcq_preferred)

    num_keys = sorted((k for k in sorted(patterns) if _has_type(patterns[k], QuestionType.NUM)),
                      key=lambda k: freshness(best_num(k)))
    chosen_num = num_keys[:num_slots]
    rest = sorted((k for k in sorted(patterns) if k not in chosen_num), key=lambda k: mcq_preferred(best_other(k)))
    return [best_num(k) for k in chosen_num] + [best_other(k) for k in rest[: slots - num_slots]]


def make_paper(
    blueprint: Blueprint,
    bank: Sequence[Question],
    unit_ids: Iterable[str],
    n: int = DEFAULT_QUESTION_COUNT,
    class_id: str = DEFAULT_CLASS_ID,
    last_seen: Mapping[str, datetime] | None = None,
    seed: int | None = None,
    paper_id: str | None = None,
) -> Paper:
    """Build a paper of `n` questions from the ticked units, following the blueprint.

    Args:
        blueprint: chapter weights come from here.
        bank: every question available.
        unit_ids: units the teacher has taught (U1-U20).
        n: number of questions, 1 to 10.
        class_id: the class this paper is for.
        last_seen: question id -> when this class last had it (see Store.question_last_seen).
        seed: random seed; a new one is drawn and stored when None.
        paper_id: id to use; a new one is made when None.

    Raises:
        InvalidRequestError: bad unit ids, n outside 1-10, ticked units with no blueprint
            weight, or ticked units with no questions at all.
    """
    units = _normalise_units(list(unit_ids))
    if not 1 <= n <= MAX_QUESTION_COUNT:
        raise InvalidRequestError(f"n must be between 1 and {MAX_QUESTION_COUNT}")
    weights = {u: (c.weight if (c := blueprint.chapter(u)) else 0.0) for u in units}
    if sum(weights.values()) == 0:
        raise InvalidRequestError("the ticked units have zero weight in the blueprint")
    last_seen = last_seen or {}

    seed = seed if seed is not None else random.SystemRandom().randint(0, MAX_SEED)
    rng = random.Random(seed)

    in_units = [q for q in bank if q.unit_id in weights]
    all_pools = _group_by_pattern(in_units)
    fresh_pools = _group_by_pattern(q for q in in_units if q.id not in last_seen)
    fresh_capacity = {u: len(fresh_pools.get(u, {})) for u in units}

    notes: list[str] = []
    fresh_only = sum(fresh_capacity.values()) >= n
    if fresh_only:
        pools, capacity = fresh_pools, fresh_capacity
    else:
        pools = all_pools
        capacity = {u: len(all_pools.get(u, {})) for u in units}
        if sum(capacity.values()) == 0:
            raise InvalidRequestError("the ticked units have no questions in the bank")
        if sum(capacity.values()) < n:
            notes.append(
                f"The ticked units have only {sum(capacity.values())} different question patterns, "
                f"so this paper has {sum(capacity.values())} questions instead of {n}."
            )
            n = sum(capacity.values())

    tiebreak = {q.id: rng.random() for q in in_units}

    def freshness(q: Question) -> tuple[int, float]:
        seen_at = last_seen.get(q.id)
        return (0, tiebreak[q.id]) if seen_at is None else (1, seen_at.timestamp())

    allocation = allocate_slots(weights, n, rng)
    notes += _reassign_shortfalls(allocation, capacity, weights, fresh_only)
    num_capacity = {u: sum(_has_type(qs, QuestionType.NUM) for qs in pools.get(u, {}).values()) for u in units}
    num_target = round(blueprint.paper_format.share_of(QuestionType.NUM) * n)
    num_slots = _assign_numerical(allocation, num_capacity, num_target, rng)

    picked: list[Question] = []
    for unit in units:
        if allocation[unit]:
            picked.extend(_pick_for_unit(pools[unit], allocation[unit], num_slots[unit], freshness))

    reused = sum(1 for q in picked if q.id in last_seen)
    if reused:
        notes.append(
            f"This class has already seen most questions in the ticked units, so {reused} question(s) "
            "are repeats, chosen from the ones it saw longest ago."
        )

    mcq = [q for q in picked if q.type is QuestionType.MCQ]
    num = [q for q in picked if q.type is QuestionType.NUM]
    rng.shuffle(mcq)
    rng.shuffle(num)

    return Paper(
        paper_id=paper_id or new_paper_id(),
        class_id=class_id,
        blueprint_id=blueprint.blueprint_id,
        unit_ids=units,
        question_ids=[q.id for q in mcq + num],
        seed=seed,
        allocation=allocation,
        notes=notes,
    )
